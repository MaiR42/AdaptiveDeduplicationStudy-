
from typing import Callable

from src.adapters.base import DeduplicationAlgorithm
from src.baselines.exact_dedup import ExactDeduplicator
from src.algorithms.tlbf_adapter import TLBFAdapter


# Each factory creates a fresh algorithm instance.
ALGORITHM_REGISTRY: dict[
    str,
    Callable[[int | None], DeduplicationAlgorithm]
] = {
    "exact": lambda seed=None: ExactDeduplicator(),
    "tlbf": lambda seed=None: TLBFAdapter(seed=seed),
}


def register_algorithm(
    name: str,
    factory: Callable[[int | None], DeduplicationAlgorithm],
) -> None:
    """Register a new algorithm factory."""

    if name in ALGORITHM_REGISTRY:
        raise ValueError(
            f"Algorithm '{name}' is already registered."
        )

    ALGORITHM_REGISTRY[name] = factory


def available_algorithms() -> list[str]:
    """Return registered algorithm names."""

    return sorted(ALGORITHM_REGISTRY.keys())


def create_algorithm(
    name: str,
    seed: int | None = None,
) -> DeduplicationAlgorithm:
    """Create a fresh instance of a registered algorithm."""

    if name not in ALGORITHM_REGISTRY:
        available = ", ".join(available_algorithms())

        raise ValueError(
            f"Unknown algorithm '{name}'. "
            f"Available algorithms: {available}"
        )

    return ALGORITHM_REGISTRY[name](seed)
