
import argparse
import csv
import json
import time

from pathlib import Path
from time import perf_counter_ns

from src.data.parser import FIELD_NAMES
from src.adapters.registry import (
    create_algorithm,
    available_algorithms,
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


def run_benchmark(
    input_path,
    output_json,
    output_csv,
    algorithm=None,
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
                arrival_time = int(row[1])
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

            # The algorithm receives only the original event fields.
            # Ground-truth labels are not passed to it.
            operation_start = perf_counter_ns()

            predicted_duplicate = algorithm.process(
                event_key,
                arrival_time,
            )

            operation_end = perf_counter_ns()

            latency = operation_end - operation_start

            latencies_ns.append(latency)
            processing_time_ns += latency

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

        "estimated_structure_memory_bytes": structure_memory,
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
                "Estimated retained memory of the set, "
                "event tuples and their unique referenced objects; "
                "excludes Python interpreter overhead."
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
    )

    results = run_benchmark(
        input_path=args.input,
        output_json=args.output_json,
        output_csv=args.output_csv,
        algorithm=algorithm,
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

    print("\n--- Memory ---")
    print(
        "Estimated structure memory: "
        f"{results['estimated_structure_memory_bytes']:,} bytes"
    )

    print("\n--- Output ---")
    print(f"JSON: {args.output_json}")
    print(f"CSV: {args.output_csv}")


if __name__ == "__main__":
    main()
