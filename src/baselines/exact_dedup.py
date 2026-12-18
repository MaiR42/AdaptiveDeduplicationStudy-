
import sys


class ExactDeduplicator:
    """
    Exact, full-history deduplication baseline.

    Stores every distinct event identity received.
    Does not use time-based expiration or probabilistic
    membership queries.
    """

    def __init__(self):
        self.seen = set()

        self.duplicates_detected = 0
        self.new_events = 0

    def process(self, event_key: tuple) -> bool:
        """
        Process one event.

        Returns:
            True  -> event was already seen (duplicate).
            False -> event is new and has been stored.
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

    @property
    def memory_bytes(self) -> int:
        """
        Estimate memory retained by the set and its keys.

        Counts the set, tuples and unique referenced objects.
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
