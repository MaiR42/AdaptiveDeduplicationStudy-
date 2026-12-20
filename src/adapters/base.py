
from abc import ABC, abstractmethod
from typing import Optional


class DeduplicationAlgorithm(ABC):
    
    """
    Common interface for streaming deduplication algorithms.

    Contract:
        process() returns True if the event is classified
        as a duplicate, False otherwise.

        arrival_time is the simulated arrival (ingestion)
        timestamp, expressed in MICROSECONDS.
    """

    @abstractmethod
    def close(self) -> None:
        """
        Release resources after a benchmark execution.

        Algorithms without external resources need no cleanup.
        """
        pass

    def process(
        self,
        event_key: tuple,
        arrival_time: int,
    ) -> bool:
        """
        Process one incoming event.

        The implementation must perform the appropriate
        membership check and state update.

        Returns:
            True: duplicate detected.
            False: event classified as new.
        """
        raise NotImplementedError

    @abstractmethod
    def reset(self) -> None:
        """Reset the algorithm to its initial state."""
        raise NotImplementedError

    def memory_usage_bytes(self) -> Optional[int]:
        """
        Return estimated memory retained by the algorithm.

        Return None when memory cannot be measured reliably.
        """
        return None

    # False when memory can only be measured once, at the end of a run
    # (e.g. an external process that reports its statistics and exits).
    supports_periodic_memory = True

    def server_cpu_seconds(self) -> Optional[float]:
        """
        Return cumulative CPU seconds consumed by an external
        server process (e.g. Redis), or None when not applicable.

        The runner reports the difference before/after a run.
        """
        return None

    def current_window_seconds(self) -> Optional[float]:
        """
        Return the retention interval currently in use, for
        time-based algorithms; None otherwise.
        """
        return None

    def get_stats(self) -> dict:
        """
        Return optional algorithm-specific statistics.

        Examples:
            - Number of insertions
            - Number of evictions
            - Number of allocated filters
            - Adaptation events
        """
        return {}

    @property
    def name(self) -> str:
        return self.__class__.__name__
