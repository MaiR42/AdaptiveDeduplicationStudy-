import sys

from src.adapters.base import DeduplicationAlgorithm


class ExactDeduplicator(DeduplicationAlgorithm):
    """
    Exact, full-history deduplication baseline.

    Stores every distinct event identity received.
    Does not use time-based expiration or probabilistic
    membership queries.
    """

    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self.seen = set()

        self.duplicates_detected = 0
        self.new_events = 0

    def process(
        self,
        event_key: tuple,
        arrival_time: int,
    ) -> bool:
        """
        Process an event.

        arrival_time is ignored because this baseline
        retains the complete history.
        """

        if event_key in self.seen:
            self.duplicates_detected += 1
            return True

        self.seen.add(event_key)
        self.new_events += 1

        return False

    @property
    def distinct_events(self) -> int:
        return len(self.seen)

    def memory_usage_bytes(self) -> int:
        """
        Estimate memory retained by the set and its keys.

        Excludes Python interpreter and general process overhead.
        """

        seen_objects = set()

        def deep_size(obj):
            object_id = id(obj)

            if object_id in seen_objects:
                return 0

            seen_objects.add(object_id)

            size = sys.getsizeof(obj)

            if isinstance(obj, (tuple, list, set, frozenset)):
                size += sum(deep_size(item) for item in obj)

            return size

        return deep_size(self.seen)

    def close(self) -> None:
        pass

    def get_stats(self) -> dict:
        return {
            "distinct_events_stored": self.distinct_events,
            # Comparable figure for a compact implementation that
            # stores one 64-bit hash per distinct identifier.
            "nominal_compact_memory_bytes": self.distinct_events * 8,
            "new_events": self.new_events,
            "duplicates_detected": self.duplicates_detected,
        }
