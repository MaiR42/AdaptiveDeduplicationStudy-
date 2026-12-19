
from abc import ABC, abstractmethod
from typing import Optional


class DeduplicationAlgorithm(ABC):
    
    """
    Common interface for streaming deduplication algorithms.

    Contract:
        process() returns True if the event is classified
        as a duplicate, False otherwise.

        arrival_time is the simulated arrival timestamp,
        expressed in seconds.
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
