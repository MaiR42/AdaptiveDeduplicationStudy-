
from typing import Callable

from src.adapters.base import DeduplicationAlgorithm
from src.baselines.exact_dedup import ExactDeduplicator
from src.baselines.exact_ttl_dedup import ExactTTLDeduplicator
from src.algorithms.tlbf_adapter import TLBFAdapter
from src.algorithms.tlbf_adaptive_adapter import AdaptiveTLBFAdapter
from src.algorithms.pdd_adapter import PDDAdapter
from src.algorithms.boomfilters_adapter import BoomFiltersAdapter

# Option names accepted by each configurable algorithm. Options that an
# algorithm does not use are ignored, so one CLI can drive all of them.
TLBF_OPTIONS = ("time_span_seconds", "capacity", "error_level", "port")
ADAPTIVE_OPTIONS = (
    "capacity", "error_level", "port",
    "w_init_s", "w_min_s", "w_max_s", "quantile_q", "margin",
    "control_period_s", "observation_window_s", "hysteresis_s",
    "min_observations", "sample_modulus", "memory_budget_bytes",
    "ewma_alpha", "monitor_horizon_factor",
)


def _pick(options, names):
    return {
        name: value
        for name, value in options.items()
        if name in names and value is not None
    }


# Each factory creates a fresh algorithm instance.
ALGORITHM_REGISTRY = {
    "exact": lambda seed=None, **o: ExactDeduplicator(),
    "exact_ttl": lambda seed=None, **o: ExactTTLDeduplicator(
        **_pick(o, ("time_span_seconds",))
    ),
    "tlbf": lambda seed=None, **o: TLBFAdapter(
        seed=seed, **_pick(o, TLBF_OPTIONS)
    ),
    "tlbf_adaptive": lambda seed=None, **o: AdaptiveTLBFAdapter(
        seed=seed, **_pick(o, ADAPTIVE_OPTIONS)
    ),

    "bsbf": lambda seed=None, **o: PDDAdapter(
        algorithm="bsbf",
        seed=seed,
    ),

    "bsbfsd": lambda seed=None, **o: PDDAdapter(
        algorithm="bsbfsd",
        seed=seed,
    ),

    "rlbsbf": lambda seed=None, **o: PDDAdapter(
        algorithm="rlbsbf",
        seed=seed,
    ),
    
    "boom_scalable": lambda seed=None, **o: BoomFiltersAdapter(
        algorithm="scalable", seed=seed
    ),

    "boom_stable": lambda seed=None, **o: BoomFiltersAdapter(
        algorithm="stable", seed=seed
    ),

    "boom_inverse": lambda seed=None, **o: BoomFiltersAdapter(
        algorithm="inverse", seed=seed
    ),

    "boom_counting": lambda seed=None, **o: BoomFiltersAdapter(
        algorithm="counting", seed=seed
    ),

    "boom_classic": lambda seed=None, **o: BoomFiltersAdapter(
        algorithm="classic", seed=seed
    ),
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
    **options,
) -> DeduplicationAlgorithm:
    """Create a fresh instance of a registered algorithm."""

    if name not in ALGORITHM_REGISTRY:
        available = ", ".join(available_algorithms())

        raise ValueError(
            f"Unknown algorithm '{name}'. "
            f"Available algorithms: {available}"
        )

    return ALGORITHM_REGISTRY[name](seed, **options)
