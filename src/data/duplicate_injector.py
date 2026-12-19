"""
Duplicate injector for LinearRoad traces.

Two modes are supported:

* Legacy mode (``--delay-seconds``): every selected original receives one
  copy exactly ``delay_seconds`` after it. Arrival times are the LinearRoad
  ``Time`` field. This reproduces the behaviour of the first version of the
  injector (same selection, same ordering).

* Scenario mode (``--scenario file.json``): arrival times are simulated
  ingestion times, independent from the LinearRoad ``Time`` field, with an
  optional rate profile; duplicate delays follow a configurable
  distribution (constant, exponential, mixture with late arrivals, a drift
  of the mean delay, or a transient episode of higher delays) and duplicates can be scattered or injected in bursts.

In both modes the ``arrival_time`` column is written in MICROSECONDS and the
manifest records ``"arrival_time_unit": "us"``.
"""

import argparse
import csv
import json
import math
import random

from pathlib import Path

from src.data.parser import FIELD_NAMES, read_events


OUTPUT_FIELDS = (
    "arrival_id",
    "arrival_time",
    "source_event_id",
    "is_duplicate",
    "duplicate_of",
    "source_line",
    *FIELD_NAMES,
)

US_PER_SECOND = 1_000_000

DELAY_TYPES = ("constant", "exponential", "mixture", "drift", "episode")
PATTERN_TYPES = ("scattered", "burst")


# ---------------------------------------------------------------------------
# Scenario handling
# ---------------------------------------------------------------------------

def load_scenario(path: str) -> dict:
    """Load and validate a scenario JSON file."""

    with Path(path).open("r", encoding="utf-8") as file:
        scenario = json.load(file)

    validate_scenario(scenario)

    return scenario


def validate_scenario(scenario: dict) -> None:
    fraction = scenario.get("duplicate_fraction", 0.10)

    if not 0.0 <= fraction <= 1.0:
        raise ValueError("duplicate_fraction must be between 0 and 1.")

    rate = scenario.get("rate", {})

    if rate.get("factor", 1.0) <= 0:
        raise ValueError("rate.factor must be positive.")

    step = rate.get("step")

    if step is not None:
        if not 0.0 < step.get("at_fraction", 0.5) < 1.0:
            raise ValueError("rate.step.at_fraction must be in (0, 1).")
        if step.get("multiplier", 1.0) <= 0:
            raise ValueError("rate.step.multiplier must be positive.")

    delay = scenario.get("delay")

    if not delay or delay.get("type") not in DELAY_TYPES:
        raise ValueError(f"delay.type must be one of {DELAY_TYPES}.")

    pattern = scenario.get("pattern", {"type": "scattered"})

    if pattern.get("type") not in PATTERN_TYPES:
        raise ValueError(f"pattern.type must be one of {PATTERN_TYPES}.")

    if pattern["type"] == "burst" and pattern.get("size", 0) < 1:
        raise ValueError("pattern.size must be at least 1 for bursts.")


def legacy_scenario(delay_seconds: int, duplicate_fraction: float) -> dict:
    """Scenario equivalent to the original fixed-delay injector."""

    return {
        "name": "legacy-fixed-delay",
        "duplicate_fraction": duplicate_fraction,
        "rate": {"factor": 1.0},
        "jitter": False,
        "delay": {"type": "constant", "value_s": delay_seconds},
        "pattern": {"type": "scattered"},
    }


# ---------------------------------------------------------------------------
# Arrival-time model
# ---------------------------------------------------------------------------

def make_arrival_mapper(rate: dict, total_span_s: float):
    """
    Return a function base_time_s -> arrival_time_s.

    factor > 1 compresses LinearRoad time (higher arrival rate).
    An optional step multiplies the rate by ``multiplier`` after
    ``at_fraction`` of the trace's base time span.
    """

    factor = float(rate.get("factor", 1.0))
    step = rate.get("step")

    if step is None:
        return lambda tau: tau / factor

    switch = float(step.get("at_fraction", 0.5)) * total_span_s
    multiplier = float(step.get("multiplier", 1.0))

    def mapper(tau):
        if tau < switch:
            return tau / factor
        return switch / factor + (tau - switch) / (factor * multiplier)

    return mapper


def make_delay_sampler(delay: dict, total_span_s: float):
    """
    Return a function (rng, base_time_s) -> delay in seconds.

    base_time_s is the original's position in the LinearRoad trace,
    used by the drift model to decide which regime applies.
    """

    kind = delay["type"]

    if kind == "constant":
        value = float(delay["value_s"])
        return lambda rng, tau: value

    if kind == "exponential":
        mean = float(delay["mean_s"])
        return lambda rng, tau: rng.expovariate(1.0 / mean)

    if kind == "mixture":
        short_mean = float(delay["short_mean_s"])
        late_fraction = float(delay["late_fraction"])
        late_min = float(delay["late_min_s"])
        late_max = float(delay["late_max_s"])

        def sample(rng, tau):
            if rng.random() < late_fraction:
                return rng.uniform(late_min, late_max)
            return rng.expovariate(1.0 / short_mean)

        return sample

    if kind == "drift":
        before = float(delay["mean_before_s"])
        after = float(delay["mean_after_s"])
        switch = float(delay.get("at_fraction", 0.5)) * total_span_s

        def sample(rng, tau):
            mean = before if tau < switch else after
            return rng.expovariate(1.0 / mean)

        return sample

    if kind == "episode":
        # Transient congestion: the mean delay rises during
        # [start_fraction, end_fraction) of the trace and then returns.
        base = float(delay["mean_base_s"])
        episode = float(delay["mean_episode_s"])
        start = float(delay["start_fraction"]) * total_span_s
        end = float(delay["end_fraction"]) * total_span_s

        def sample(rng, tau):
            mean = episode if start <= tau < end else base
            return rng.expovariate(1.0 / mean)

        return sample

    raise ValueError(f"Unknown delay type: {kind}")


# ---------------------------------------------------------------------------
# Selection of originals to duplicate
# ---------------------------------------------------------------------------

def select_originals(rng, total, fraction, pattern):
    """
    Return (selected_indices, burst_of) where burst_of maps an index to its
    burst number (bursts only). Indices refer to original file order.
    """

    target = int(total * fraction)

    if pattern.get("type", "scattered") == "scattered":
        return set(rng.sample(range(total), target)), {}

    size = int(pattern["size"])
    blocks = total // size
    burst_count = min(blocks, round(target / size))

    chosen_blocks = sorted(rng.sample(range(blocks), burst_count))

    selected = set()
    burst_of = {}

    for burst_number, block in enumerate(chosen_blocks):
        for index in range(block * size, (block + 1) * size):
            selected.add(index)
            burst_of[index] = burst_number

    return selected, burst_of


def percentile(sorted_values, q):
    if not sorted_values:
        return None
    position = (len(sorted_values) - 1) * q
    low = math.floor(position)
    high = math.ceil(position)
    if low == high:
        return sorted_values[low]
    weight = position - low
    return sorted_values[low] * (1 - weight) + sorted_values[high] * weight


# ---------------------------------------------------------------------------
# Main injection routine
# ---------------------------------------------------------------------------

def inject_duplicates(
    input_path: str,
    output_path: str,
    duplicate_fraction: float = 0.10,
    delay_seconds: int = 10,
    seed: int = 42,
    scenario: dict | None = None,
) -> dict:
    """
    Create a trace with controlled, labelled duplicate deliveries.

    If ``scenario`` is None the legacy fixed-delay model is used with
    ``duplicate_fraction`` and ``delay_seconds``. Otherwise the scenario
    defines the fraction, rate profile, delay model and pattern.
    """

    if scenario is None:
        if not 0.0 <= duplicate_fraction <= 1.0:
            raise ValueError("duplicate_fraction must be between 0 and 1.")
        if delay_seconds < 0:
            raise ValueError("delay_seconds cannot be negative.")
        scenario = legacy_scenario(delay_seconds, duplicate_fraction)
        legacy = True
    else:
        validate_scenario(scenario)
        legacy = False

    input_file = Path(input_path)
    output_file = Path(output_path)

    if not input_file.is_file():
        raise FileNotFoundError(f"Input file not found: {input_file}")

    if input_file.resolve() == output_file.resolve():
        raise ValueError("Input and output files must be different.")

    events = list(read_events(str(input_file)))
    total_originals = len(events)

    if total_originals == 0:
        raise ValueError("The input file contains no events.")

    previous = None
    for event in events:
        if previous is not None and event.event_time < previous:
            raise ValueError(
                "Input events are not ordered by event_time. "
                f"Found {event.event_time} after {previous}."
            )
        previous = event.event_time

    fraction = float(scenario.get("duplicate_fraction", duplicate_fraction))
    pattern = scenario.get("pattern", {"type": "scattered"})
    jitter = bool(scenario.get("jitter", True))

    # Independent random streams so that changing one aspect of a
    # scenario does not alter the others for the same seed.
    selection_rng = random.Random(seed)
    jitter_rng = random.Random(seed * 1_000_003 + 1)
    delay_rng = random.Random(seed * 1_000_003 + 2)

    selected, burst_of = select_originals(
        selection_rng, total_originals, fraction, pattern
    )

    total_span_s = float(events[-1].event_time + 1)

    arrival_of = make_arrival_mapper(scenario.get("rate", {}), total_span_s)
    sample_delay = make_delay_sampler(scenario["delay"], total_span_s)

    rows = []          # (arrival_us, kind, order, row_without_arrival_id)
    delays_s = []
    burst_delay = {}   # burst number -> base delay (seconds)

    for source_id, event in enumerate(events):

        tau = float(event.event_time)
        if jitter:
            tau += jitter_rng.random()

        arrival_us = int(round(arrival_of(tau) * US_PER_SECOND))

        rows.append((
            arrival_us, 0, source_id,
            [arrival_us, source_id, 0, "", event.line_number, *event.values],
        ))

        if source_id not in selected:
            continue

        if source_id in burst_of:
            number = burst_of[source_id]
            if number not in burst_delay:
                burst_delay[number] = sample_delay(delay_rng, tau)
            # Copies of one burst share a delay up to 1 ms of jitter.
            delay_s = burst_delay[number] + delay_rng.uniform(0.0, 0.001)
        else:
            delay_s = sample_delay(delay_rng, tau)

        delay_us = max(1, int(round(delay_s * US_PER_SECOND))) if not legacy \
            else int(round(delay_s * US_PER_SECOND))

        due_us = arrival_us + delay_us
        delays_s.append(delay_us / US_PER_SECOND)

        rows.append((
            due_us, 1, source_id,
            [due_us, source_id, 1, source_id, event.line_number, *event.values],
        ))

    # Originals before copies at the same instant; then file order.
    rows.sort(key=lambda item: (item[0], item[1], item[2]))

    output_file.parent.mkdir(parents=True, exist_ok=True)

    with output_file.open("w", encoding="utf-8", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(OUTPUT_FIELDS)
        for arrival_id, (_, _, _, row) in enumerate(rows):
            writer.writerow([arrival_id, *row])

    duplicate_count = len(delays_s)
    total_output = total_originals + duplicate_count
    delays_sorted = sorted(delays_s)

    first_arrival_us = rows[0][0]
    last_arrival_us = rows[-1][0]
    span_s = max(1e-9, (last_arrival_us - first_arrival_us) / US_PER_SECOND)

    manifest = {
        "input_file": str(input_file),
        "output_file": str(output_file),
        "mode": "legacy" if legacy else "scenario",
        "scenario": scenario,
        "arrival_time_unit": "us",
        "total_original_events": total_originals,
        "injected_duplicates": duplicate_count,
        "total_output_events": total_output,
        "duplicate_fraction_of_originals": duplicate_count / total_originals,
        "duplicate_fraction_of_output": duplicate_count / total_output,
        "delay_seconds": delay_seconds if legacy else None,
        "delay_stats_seconds": {
            "mean": (sum(delays_s) / duplicate_count) if duplicate_count else None,
            "p50": percentile(delays_sorted, 0.50),
            "p90": percentile(delays_sorted, 0.90),
            "p99": percentile(delays_sorted, 0.99),
            "p999": percentile(delays_sorted, 0.999),
            "max": delays_sorted[-1] if delays_sorted else None,
        },
        "arrival_span_seconds": span_s,
        "mean_arrival_rate_events_per_second": total_output / span_s,
        "seed": seed,
        "identity_fields": list(FIELD_NAMES),
    }

    manifest_path = output_file.with_suffix(".json")

    with manifest_path.open("w", encoding="utf-8") as file:
        json.dump(manifest, file, indent=4)

    return manifest


def main():
    parser = argparse.ArgumentParser(
        description="Inject controlled duplicates into LinearRoad traces."
    )

    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)

    parser.add_argument(
        "--scenario",
        default=None,
        help="Scenario JSON file (see scenarios/). Overrides "
             "--duplicate-fraction and --delay-seconds.",
    )

    parser.add_argument(
        "--duplicate-fraction",
        type=float,
        default=0.10,
        help="Legacy mode: fraction of originals to duplicate (default: 0.10)",
    )

    parser.add_argument(
        "--delay-seconds",
        type=int,
        default=10,
        help="Legacy mode: fixed delay for each duplicate (default: 10)",
    )

    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for reproducibility (default: 42)",
    )

    args = parser.parse_args()

    scenario = load_scenario(args.scenario) if args.scenario else None

    manifest = inject_duplicates(
        input_path=args.input,
        output_path=args.output,
        duplicate_fraction=args.duplicate_fraction,
        delay_seconds=args.delay_seconds,
        seed=args.seed,
        scenario=scenario,
    )

    print("\n===== DUPLICATE INJECTION SUMMARY =====")

    for key, value in manifest.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
