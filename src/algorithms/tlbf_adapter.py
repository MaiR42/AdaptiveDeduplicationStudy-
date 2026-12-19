
import uuid

import redis
from redis.exceptions import RedisError

from src.adapters.base import DeduplicationAlgorithm


class TLBFAdapter(DeduplicationAlgorithm):
    """
    Adapter for the Time-based Age-Partitioned Bloom Filter
    implemented in the RedisBloom AgePartitionedBF branch.

    Uses the experimental APBF.CHECKADD command to process
    events with externally supplied logical timestamps.
    """

    def __init__(
        self,
        seed=None,
        host="127.0.0.1",
        port=6380,
        db=0,
        capacity=14516,
        error_level=3,
        time_span_seconds=60,
        key_prefix="study:tlbf",
    ):
        self.seed = seed

        self.capacity = capacity
        self.error_level = error_level
        self.time_span_seconds = float(time_span_seconds)

        if capacity < 64:
            raise ValueError("TLBF capacity must be at least 64.")

        if error_level not in range(1, 6):
            raise ValueError("error_level must be between 1 and 5.")

        if time_span_seconds <= 0:
            raise ValueError("time_span_seconds must be positive.")

        # Every instance gets an independent Redis key.
        self.key = f"{key_prefix}:{uuid.uuid4().hex}"

        self.client = redis.Redis(
            host=host,
            port=port,
            db=db,
            decode_responses=True,
            socket_connect_timeout=5,
            socket_timeout=10,
        )

        try:
            self.client.ping()
        except RedisError as error:
            self.client.close()
            raise ConnectionError(
                f"Cannot connect to Redis at {host}:{port}. "
                "Check that the Redis server is running."
            ) from error

        self.initialized = False
        self.last_arrival_time_ms = None

        self.queries = 0
        self.new_events = 0
        self.duplicates_detected = 0

    @property
    def name(self):
        return "TLBF"

    def reset(self):
        """
        Delete the previous filter state and create a new TIME filter.
        """

        self.client.delete(self.key)

        try:
            response = self.client.execute_command(
                "APBF.RESERVE",
                self.key,
                "TIME",
                self.error_level,
                self.capacity,
                max(1, int(round(self.time_span_seconds))),
            )
        except RedisError as error:
            raise RuntimeError(
                f"Could not create TLBF filter: {error}"
            ) from error

        if response != "OK":
            raise RuntimeError(
                f"Unexpected APBF.RESERVE response: {response}"
            )

        # APBF.RESERVE only accepts whole seconds; set the exact
        # span (milliseconds) with the study's APBF.SETSPAN command.
        self._set_span_ms(int(round(self.time_span_seconds * 1000)))

        self.initialized = True
        self.last_arrival_time_ms = None

        self.queries = 0
        self.new_events = 0
        self.duplicates_detected = 0

    def _set_span_ms(self, span_ms: int) -> None:
        try:
            response = self.client.execute_command(
                "APBF.SETSPAN",
                self.key,
                max(1, int(span_ms)),
            )
        except RedisError as error:
            raise RuntimeError(
                "APBF.SETSPAN failed. Rebuild RedisBloom from the "
                f"study's fork (make build-tlbf): {error}"
            ) from error

        if response not in ("OK", b"OK", True):
            raise RuntimeError(
                f"Unexpected APBF.SETSPAN response: {response}"
            )

    def process(
        self,
        event_key: tuple,
        arrival_time: int,
    ) -> bool:
        """
        Process one event using its logical arrival timestamp.

        Returns:
            True: the filter considers the event present.
            False: the event was not found and was inserted.
        """

        if not self.initialized:
            raise RuntimeError(
                "TLBF must be initialized by calling reset()."
            )

        # arrival_time is expressed in microseconds.
        # The logical clock of the C implementation uses milliseconds.
        arrival_time_ms = int(arrival_time) // 1000

        if arrival_time_ms < 0:
            raise ValueError("Arrival time cannot be negative.")

        if (
            self.last_arrival_time_ms is not None
            and arrival_time_ms < self.last_arrival_time_ms
        ):
            raise ValueError(
                "Arrival timestamps must be monotonically increasing."
            )

        # A deterministic representation of the 15 original fields.
        item = ",".join(str(value) for value in event_key)

        try:
            response = self.client.execute_command(
                "APBF.CHECKADD",
                self.key,
                arrival_time_ms,
                item,
            )
        except RedisError as error:
            raise RuntimeError(
                f"TLBF processing failed: {error}"
            ) from error

        if response not in (0, 1):
            raise RuntimeError(
                f"Unexpected APBF.CHECKADD response: {response}"
            )

        self.last_arrival_time_ms = arrival_time_ms
        self.queries += 1

        is_duplicate = bool(response)

        if is_duplicate:
            self.duplicates_detected += 1
        else:
            self.new_events += 1

        return is_duplicate

    def _get_filter_info(self) -> dict:
        """Retrieve and parse APBF.INFO."""

        if not self.initialized:
            raise RuntimeError("TLBF has not been initialized.")

        try:
            response = self.client.execute_command(
                "APBF.INFO",
                self.key,
            )
        except RedisError as error:
            raise RuntimeError(
                f"Could not retrieve TLBF information: {error}"
            ) from error

        if not isinstance(response, (list, tuple)):
            raise RuntimeError("Unexpected APBF.INFO response.")

        if len(response) % 2 != 0:
            raise RuntimeError("Malformed APBF.INFO response.")

        return dict(zip(response[::2], response[1::2]))

    def memory_usage_bytes(self):
        """
        Return the memory reported by APBF.INFO.

        The module's APBFMemUsage function reports bytes
        allocated by the filter structure.
        """

        info = self._get_filter_info()

        return int(info["Size"])

    def server_cpu_seconds(self):
        """Cumulative user+system CPU of the Redis server process."""

        try:
            info = self.client.info("cpu")
        except RedisError:
            return None

        return float(info["used_cpu_user"]) + float(info["used_cpu_sys"])

    def current_window_seconds(self):
        return float(self.time_span_seconds)

    def get_stats(self) -> dict:
        """Return filter configuration and runtime statistics."""

        info = self._get_filter_info()

        actual_error_level = int(info["Error rate"])

        return {
            "redis_key": self.key,
            "filter_type": info["Type"],

            "capacity": int(info["Capacity"]),

            "error_exponent": actual_error_level,
            "target_false_positive_probability": (
                10 ** (-actual_error_level)
            ),

            "reported_size_bytes": int(info["Size"]),

            "inserts_count": int(info["Inserts count"]),
            "hash_functions_count": int(
                info["Hash functions count"]
            ),
            "periods_count": int(info["Periods count"]),
            "slices_count": int(info["Slices count"]),

            "time_span_ms": int(info["Time Span"]),
            "time_span_seconds": (
                int(info["Time Span"]) / 1000
            ),

            "queries": self.queries,
            "new_events": self.new_events,
            "duplicates_detected": self.duplicates_detected,

            "algorithm_seed": self.seed,
            "uses_internal_random_seed": False,
        }

    def close(self):
        """Delete the Redis filter and close the client connection."""

        try:
            if self.initialized:
                self.client.delete(self.key)
                self.initialized = False
        finally:
            self.client.close()
