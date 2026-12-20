
import argparse
import csv
import json
import time

from pathlib import Path
from time import perf_counter_ns, process_time_ns

from src.data.parser import FIELD_NAMES
from src.adapters.registry import (
    create_algorithm,
    available_algorithms,
)
from src.benchmark.cli_options import (
    add_algorithm_arguments,
    algorithm_options,
)
from src.benchmark.metrics import (
    calculate_metrics,
    calculate_latency_metrics,
)


METADATA_FIELDS = (
    "arrival_id",
    "arrival_time",
    "source_event_id",
    "is_duplicate",
    "duplicate_of",
    "source_line",
)

EXPECTED_HEADER = list(METADATA_FIELDS) + list(FIELD_NAMES)

TIMESERIES_FIELDS = (
    "t_s",
    "events",
    "interval_duplicates",
    "interval_detected",
    "interval_false_negatives",
    "interval_false_positives",
    "interval_coverage",
    "cumulative_coverage",
    "memory_bytes",
    "window_s",
)


def trace_time_multiplier(input_file: Path) -> int:
    """
    Return the factor that converts the trace's arrival_time column to
    microseconds. Traces produced by the current injector declare
    "arrival_time_unit": "us" in their manifest; older traces (no
    manifest field) used seconds.
    """

    manifest = input_file.with_suffix(".json")

    if manifest.is_file():
        try:
            with manifest.open("r", encoding="utf-8") as file:
                unit = json.load(file).get("arrival_time_unit", "s")
        except (OSError, ValueError):
            unit = "s"
    else:
        unit = "s"

    if unit == "us":
        return 1
    if unit == "ms":
        return 1_000
    return 1_000_000


def run_benchmark(
    input_path,
    output_json,
    output_csv,
    algorithm=None,
    output_timeseries=None,
    timeseries_interval_s=5.0,
):
    """
    Execute the exact deduplication baseline against
    a trace containing controlled duplicate events.

    Ground-truth metadata is used only by the evaluator.
    The deduplication algorithm receives only original
    event fields.
    """

    input_file = Path(input_path)
    json_file = Path(output_json)
    csv_file = Path(output_csv)

    if not input_file.is_file():
        raise FileNotFoundError(
            f"Input file not found: {input_file}"
        )

    json_file.parent.mkdir(parents=True, exist_ok=True)
    csv_file.parent.mkdir(parents=True, exist_ok=True)

    if algorithm is None:
        algorithm = create_algorithm("exact")

    algorithm.reset()

    time_multiplier = trace_time_multiplier(input_file)
    interval_us = int(timeseries_interval_s * 1_000_000)

    timeseries = []
    next_sample_us = None
    interval_counts = {"dup": 0, "tp": 0, "fn": 0, "fp": 0}
    peak_memory = None

    def take_sample(now_us, final=False):
        nonlocal peak_memory
        memory = (
            algorithm.memory_usage_bytes()
            if final or algorithm.supports_periodic_memory
            else None
        )
        if memory is not None and (peak_memory is None or memory > peak_memory):
            peak_memory = memory
        duplicates = interval_counts["dup"]
        total_duplicates = tp + fn
        timeseries.append({
            "t_s": now_us / 1_000_000,
            "events": event_count,
            "interval_duplicates": duplicates,
            "interval_detected": interval_counts["tp"],
            "interval_false_negatives": interval_counts["fn"],
            "interval_false_positives": interval_counts["fp"],
            "interval_coverage": (
                interval_counts["tp"] / duplicates if duplicates else None
            ),
            "cumulative_coverage": (
                tp / total_duplicates if total_duplicates else None
            ),
            "memory_bytes": memory,
            "window_s": algorithm.current_window_seconds(),
        })
        for key in interval_counts:
            interval_counts[key] = 0

    last_original_us = None

    server_cpu_start = algorithm.server_cpu_seconds()
    client_cpu_ns = 0

    tp = 0
    fp = 0
    tn = 0
    fn = 0

    event_count = 0
    processing_time_ns = 0
    latencies_ns = []

    last_arrival_time = None

    start_time = perf_counter_ns()

    with input_file.open(
        "r",
        encoding="utf-8",
        newline="",
    ) as file:

        reader = csv.reader(file)

        header = next(reader, None)

        if header != EXPECTED_HEADER:
            raise ValueError(
                "Unexpected CSV header.\n"
                f"Expected: {EXPECTED_HEADER}\n"
                f"Received: {header}"
            )

        for row in reader:

            if not row:
                continue

            if len(row) != len(EXPECTED_HEADER):
                raise ValueError(
                    f"Line {reader.line_num}: "
                    f"expected {len(EXPECTED_HEADER)} fields, "
                    f"found {len(row)}"
                )

            try:
                arrival_time = int(row[1]) * time_multiplier
                ground_truth = int(row[3])

                event_key = tuple(
                    int(value) for value in row[6:]
                )

            except ValueError as error:
                raise ValueError(
                    f"Line {reader.line_num}: invalid numeric field"
                ) from error

            if ground_truth not in (0, 1):
                raise ValueError(
                    f"Line {reader.line_num}: "
                    "is_duplicate must be 0 or 1"
                )

            duplicate_of = row[4]

            if ground_truth == 1 and not duplicate_of:
                raise ValueError(
                    f"Line {reader.line_num}: "
                    "duplicate has no duplicate_of reference"
                )

            if ground_truth == 0 and duplicate_of:
                raise ValueError(
                    f"Line {reader.line_num}: "
                    "original event has duplicate_of metadata"
                )

            if (
                last_arrival_time is not None
                and arrival_time < last_arrival_time
            ):
                raise ValueError(
                    "Input trace is not ordered by arrival_time "
                    f"at line {reader.line_num}"
                )

            last_arrival_time = arrival_time

            # Periodic samples (memory, window, interval coverage) are
            # taken outside the timed section.
            if next_sample_us is None:
                next_sample_us = arrival_time + interval_us
            while arrival_time >= next_sample_us:
                take_sample(next_sample_us)
                next_sample_us += interval_us

            # The algorithm receives only the original event fields.
            # Ground-truth labels are not passed to it.
            cpu_start = process_time_ns()
            operation_start = perf_counter_ns()

            predicted_duplicate = algorithm.process(
                event_key,
                arrival_time,
            )

            operation_end = perf_counter_ns()
            client_cpu_ns += process_time_ns() - cpu_start

            latency = operation_end - operation_start

            latencies_ns.append(latency)
            processing_time_ns += latency

            if ground_truth == 0:
                last_original_us = arrival_time

            if ground_truth == 1:
                interval_counts["dup"] += 1
                if predicted_duplicate:
                    interval_counts["tp"] += 1
                else:
                    interval_counts["fn"] += 1
            elif predicted_duplicate:
                interval_counts["fp"] += 1

            # Compare the prediction against ground truth.
            if ground_truth == 1 and predicted_duplicate:
                tp += 1

            elif ground_truth == 1 and not predicted_duplicate:
                fn += 1

            elif ground_truth == 0 and predicted_duplicate:
                fp += 1

            else:
                tn += 1

            event_count += 1

    end_time = perf_counter_ns()

    server_cpu_end = algorithm.server_cpu_seconds()

    if last_arrival_time is not None:
        take_sample(
            last_arrival_time,
            final=algorithm.supports_periodic_memory,
        )

    elapsed_time_ns = end_time - start_time
    elapsed_seconds = elapsed_time_ns / 1_000_000_000

    algorithm_seconds = (
        processing_time_ns / 1_000_000_000
    )

    throughput = (
        event_count / elapsed_seconds
        if elapsed_seconds > 0
        else 0.0
    )

    algorithm_throughput = (
        event_count / algorithm_seconds
        if algorithm_seconds > 0
        else 0.0
    )

    confusion_metrics = calculate_metrics(
        tp=tp,
        fp=fp,
        tn=tn,
        fn=fn,
    )

    latency_metrics = calculate_latency_metrics(
        latencies_ns
    )

    # Memory measurement is performed after timing the run.
    structure_memory = algorithm.memory_usage_bytes()
    algorithm_stats = algorithm.get_stats()

    if structure_memory is not None and (
        peak_memory is None or structure_memory > peak_memory
    ):
        peak_memory = structure_memory

    # Mean memory while original events are still arriving: excludes the
    # trace tail in which only late copies arrive and state drains.
    steady = [
        sample["memory_bytes"]
        for sample in timeseries
        if sample["memory_bytes"] is not None
        and last_original_us is not None
        and sample["t_s"] * 1_000_000 <= last_original_us
    ]
    mean_memory = sum(steady) / len(steady) if steady else None

    if mean_memory is None and not algorithm.supports_periodic_memory:
        # Only an end-of-run measurement exists (BoomFilters bridge).
        mean_memory = structure_memory

    windows = [
        sample["window_s"] for sample in timeseries
        if sample["window_s"] is not None
    ]
    mean_window = sum(windows) / len(windows) if windows else None

    client_cpu_seconds = client_cpu_ns / 1_000_000_000
    server_cpu_seconds = (
        server_cpu_end - server_cpu_start
        if server_cpu_start is not None and server_cpu_end is not None
        else None
    )
    total_cpu_seconds = client_cpu_seconds + (server_cpu_seconds or 0.0)

    if output_timeseries:
        timeseries_file = Path(output_timeseries)
        timeseries_file.parent.mkdir(parents=True, exist_ok=True)
        with timeseries_file.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(TIMESERIES_FIELDS))
            writer.writeheader()
            writer.writerows(timeseries)

    results = {
        "algorithm": algorithm.name,
        "algorithm_stats": algorithm_stats,
        "input_file": str(input_file),
        "events_processed": event_count,

        **confusion_metrics,
        **latency_metrics,

        "elapsed_seconds": elapsed_seconds,
        "algorithm_processing_seconds": algorithm_seconds,

        "throughput_events_per_second": throughput,
        "algorithm_throughput_events_per_second": (
            algorithm_throughput
        ),

        "client_cpu_seconds": client_cpu_seconds,
        "server_cpu_seconds": server_cpu_seconds,
        "total_cpu_seconds": total_cpu_seconds,
        "cpu_us_per_event": (
            total_cpu_seconds * 1_000_000 / event_count
            if event_count else None
        ),

        "estimated_structure_memory_bytes": structure_memory,
        "peak_memory_bytes": peak_memory,
        "mean_memory_bytes": mean_memory,
        "mean_window_seconds": mean_window,
        "final_window_seconds": algorithm.current_window_seconds(),
        "arrival_time_multiplier_to_us": time_multiplier,
        "distinct_events_stored": algorithm_stats.get(
            "distinct_events_stored"
        ),

        "measurement_notes": {
            "latency": (
                "Membership lookup and insertion only; "
                "excludes CSV parsing and file I/O."
            ),
            "throughput": (
                "End-to-end events per second, including "
                "CSV reading and parsing."
            ),
            "algorithm_throughput": (
                "Events per second based on accumulated "
                "algorithm operation time only."
            ),
            "memory": (
                "Algorithm-reported memory. TLBF: APBF.INFO Size "
                "(+ nominal monitor state for tlbf_adaptive); "
                "exact_ttl: entries x 16 B nominal; exact: Python "
                "object sizes (see nominal_compact_memory_bytes); "
                "PDD: bit buffers; BoomFilters: Go heap delta."
            ),
            "mean_memory": (
                "Mean of periodic samples taken while original events "
                "are still arriving (excludes the drain at the end of "
                "the trace). Preferred memory figure for comparisons."
            ),
            "peak_memory": (
                "Maximum of periodic samples (every timeseries "
                "interval of arrival time) and the final value."
            ),
            "cpu": (
                "client_cpu_seconds: process CPU time spent inside "
                "algorithm.process() calls. server_cpu_seconds: "
                "Redis user+sys CPU delta (TLBF only; None for "
                "algorithms without an external server). CPU of the "
                "Go and Java bridge processes is not included."
            ),
        },
    }

    with json_file.open("w", encoding="utf-8") as file:
        json.dump(results, file, indent=4)

    with csv_file.open(
        "w",
        encoding="utf-8",
        newline="",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=list(results.keys()),
        )

        writer.writeheader()
        writer.writerow(results)
        algorithm.close()
    

    return results


def main():
    parser = argparse.ArgumentParser(
        description="Run the exact deduplication baseline."
    )

    parser.add_argument(
        "--input",
        required=True,
        help="Input trace with injected duplicates",
    )

    parser.add_argument(
        "--output-json",
        default=None,
    )

    parser.add_argument(
        "--output-csv",
        default=None,
    )
    
    
    parser.add_argument(
    "--algorithm",
    choices=available_algorithms(),
    default="exact",
    help="Deduplication algorithm to execute",
)
    parser.add_argument(
        "--algorithm-seed",
        type=int,
        default=1000,
        help="Random seed used internally by the algorithm",
    )

    parser.add_argument(
        "--output-timeseries",
        default=None,
        help="Optional CSV with periodic samples (memory, W, coverage)",
    )

    parser.add_argument(
        "--timeseries-interval",
        type=float,
        default=5.0,
        help="Sampling interval in seconds of arrival time (default 5)",
    )

    add_algorithm_arguments(parser)

    args = parser.parse_args()

    if args.output_json is None:
        args.output_json = (
            f"results/raw/{args.algorithm}-baseline.json"
        )

    if args.output_csv is None:
        args.output_csv = (
            f"results/summary/{args.algorithm}-baseline.csv"
        )

    algorithm = create_algorithm(
        args.algorithm,
        seed=args.algorithm_seed,
        **algorithm_options(args),
    )

    results = run_benchmark(
        input_path=args.input,
        output_json=args.output_json,
        output_csv=args.output_csv,
        algorithm=algorithm,
        output_timeseries=args.output_timeseries,
        timeseries_interval_s=args.timeseries_interval,
    )

    print("\n===== DEDUPLICATION BENCHMARK =====")

    print(f"Events processed: {results['events_processed']}")

    print("\n--- Classification ---")
    print(f"TP: {results['true_positives']}")
    print(f"FP: {results['false_positives']}")
    print(f"TN: {results['true_negatives']}")
    print(f"FN: {results['false_negatives']}")

    print("\n--- Detection metrics ---")
    print(
        "Duplicate coverage: "
        f"{results['duplicate_coverage']:.6f}"
    )
    print(
        "FPR: "
        f"{results['false_positive_rate']:.6f}"
    )
    print(
        "FNR: "
        f"{results['false_negative_rate']:.6f}"
    )
    print(
        "Precision: "
        f"{results['precision']:.6f}"
    )

    print("\n--- Performance ---")
    print(
        "Throughput: "
        f"{results['throughput_events_per_second']:.2f} events/s"
    )
    print(
        "Average latency: "
        f"{results['average_latency_ns']:.2f} ns"
    )
    print(
        "P50 latency: "
        f"{results['p50_latency_ns']:.2f} ns"
    )
    print(
        "P95 latency: "
        f"{results['p95_latency_ns']:.2f} ns"
    )
    print(
        "P99 latency: "
        f"{results['p99_latency_ns']:.2f} ns"
    )

    print("\n--- CPU ---")
    print(f"Client CPU: {results['client_cpu_seconds']:.3f} s")
    print(f"Server CPU: {results['server_cpu_seconds']}")
    print(f"CPU per event: {results['cpu_us_per_event']:.2f} us")

    print("\n--- Memory ---")
    print(f"Peak memory: {results['peak_memory_bytes']}")
    print(
        "Estimated structure memory: "
        f"{results['estimated_structure_memory_bytes']} bytes"
    )

    print("\n--- Output ---")
    print(f"JSON: {args.output_json}")
    print(f"CSV: {args.output_csv}")


if __name__ == "__main__":
    main()
