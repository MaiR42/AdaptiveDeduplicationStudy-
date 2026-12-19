from collections import deque

from src.adapters.base import DeduplicationAlgorithm


# Nominal cost of one retained entry in a compact implementation:
# a 64-bit identifier hash plus a 64-bit first-arrival timestamp.
NOMINAL_BYTES_PER_ENTRY = 16


class ExactTTLDeduplicator(DeduplicationAlgorithm):
    """
    Exact deduplication with a fixed time-to-live.

    An identifier is retained for ``time_span_seconds`` after its FIRST
    observed delivery (the reference policy of the study): recognized
    duplicates do not extend its expiration. After expiration, a later
    copy is accepted as new.

    This is the exact counterpart of a fixed-window TLBF, without
    false positives.
    """

    def __init__(self, time_span_seconds=60.0):
        if time_span_seconds <= 0:
            raise ValueError("time_span_seconds must be positive.")

        self.time_span_us = int(round(float(time_span_seconds) * 1_000_000))
        self.time_span_seconds = float(time_span_seconds)
        self.reset()

    @property
    def name(self):
        return "ExactTTL"

    def reset(self) -> None:
        self.first_seen = {}
        self.order = deque()   # (first_arrival_us, key) in arrival order
        self.peak_entries = 0
        self.new_events = 0
        self.duplicates_detected = 0
        self.expired = 0

    def _expire(self, now_us: int) -> None:
        limit = now_us - self.time_span_us

        while self.order and self.order[0][0] < limit:
            first_arrival, key = self.order.popleft()

            # Only delete if the stored entry is the same one.
            if self.first_seen.get(key) == first_arrival:
                del self.first_seen[key]
                self.expired += 1

    def process(self, event_key: tuple, arrival_time: int) -> bool:
        now_us = int(arrival_time)
        self._expire(now_us)

        if event_key in self.first_seen:
            self.duplicates_detected += 1
            return True

        self.first_seen[event_key] = now_us
        self.order.append((now_us, event_key))
        self.new_events += 1

        if len(self.first_seen) > self.peak_entries:
            self.peak_entries = len(self.first_seen)

        return False

    def memory_usage_bytes(self) -> int:
        """
        Nominal memory of a compact exact implementation
        (entries x 16 B). Python object overhead is excluded on
        purpose so that the value is comparable with bit-level
        structures; see measurement notes.
        """
        return len(self.first_seen) * NOMINAL_BYTES_PER_ENTRY

    def current_window_seconds(self):
        return self.time_span_seconds

    def get_stats(self) -> dict:
        return {
            "time_span_seconds": self.time_span_seconds,
            "entries_retained": len(self.first_seen),
            "peak_entries": self.peak_entries,
            "peak_nominal_memory_bytes": (
                self.peak_entries * NOMINAL_BYTES_PER_ENTRY
            ),
            "nominal_bytes_per_entry": NOMINAL_BYTES_PER_ENTRY,
            "new_events": self.new_events,
            "duplicates_detected": self.duplicates_detected,
            "expired_entries": self.expired,
        }

    def close(self) -> None:
        self.first_seen = {}
        self.order = deque()
