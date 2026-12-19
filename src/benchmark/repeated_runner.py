
import argparse
import csv
import hashlib
import json
import statistics
import tempfile

from pathlib import Path

from src.data.duplicate_injector import inject_duplicates, load_scenario
from src.benchmark.cli_options import (
    add_algorithm_arguments,
    algorithm_options,
)
from src.benchmark.runner import run_benchmark

from src.adapters.registry import (
    create_algorithm,
    available_algorithms,
)


# Metrics summarized across repetitions.
AGGREGATED_METRICS = [
    "events_processed",
    "true_positives",
    "false_positives",
    "true_negatives",
    "false_negatives",
    "duplicate_coverage",
    "false_positive_rate",
    "false_negative_rate",
    "precision",
    "accuracy",
    "elapsed_seconds",
    "algorithm_processing_seconds",
    "throughput_events_per_second",
    "algorithm_throughput_events_per_second",
    "average_latency_ns",
    "p50_latency_ns",
    "p95_latency_ns",
    "p99_latency_ns",
    "estimated_structure_memory_bytes",
    "peak_memory_bytes",
    "mean_memory_bytes",
    "mean_window_seconds",
    "distinct_events_stored",
    "client_cpu_seconds",
    "server_cpu_seconds",
    "total_cpu_seconds",
    "cpu_us_per_event",
    "final_window_seconds",
]


def sha256_file(file_path: Path) -> str:
    """Calculate the SHA-256 hash of a file."""

    digest = hashlib.sha256()

    with file_path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)

    return digest.hexdigest()


def write_json(file_path: Path, content: dict):
    """Write a JSON file with readable formatting."""

    with file_path.open("w", encoding="utf-8") as file:
        json.dump(content, file, indent=4)


def csv_safe(value):
    """Serialize nested values before writing CSV."""

    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True)

    return value


def write_result_csv(file_path: Path, result: dict):
    """Write one benchmark result as a CSV row."""

    with file_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=list(result.keys()),
        )

        writer.writeheader()
        writer.writerow({
            key: csv_safe(value)
            for key, value in result.items()
        })


def execute_repetition(
    repetition: int,
    trace_seed: int,
    input_path: Path,
    trace_path: Path,
    output_dir: Path,
    duplicate_fraction: float,
    delay_seconds: int,
    input_hash: str,
    algorithm_name: str,
    algorithm_seed: int,
    scenario: dict | None = None,
    options: dict | None = None,
    timeseries_interval_s: float = 5.0,
):
    """Generate one trace and benchmark the selected algorithm."""

    repetition_name = f"repetition_{repetition:03d}"

    run_dir = output_dir / "runs"
    manifest_dir = output_dir / "manifests"

    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_dir.mkdir(parents=True, exist_ok=True)

    # Generate a new duplicate-injection realization.
    injection_manifest = inject_duplicates(
        input_path=str(input_path),
        output_path=str(trace_path),
        duplicate_fraction=duplicate_fraction,
        delay_seconds=delay_seconds,
        seed=trace_seed,
        scenario=scenario,
    )

    trace_hash = sha256_file(trace_path)

    # Run the selected algorithm with its configuration options.
    algorithm = create_algorithm(
        algorithm_name,
        seed=algorithm_seed,
        **(options or {}),
    )

    result = run_benchmark(
        input_path=str(trace_path),
        output_json=str(run_dir / f"{repetition_name}.json"),
        output_csv=str(run_dir / f"{repetition_name}.csv"),
        algorithm=algorithm,
        output_timeseries=str(
            run_dir / f"{repetition_name}_timeseries.csv"
        ),
        timeseries_interval_s=timeseries_interval_s,
    )

    # Add experimental metadata to the benchmark result.
    result.update({
        "repetition": repetition,
        "trace_seed": trace_seed,
        "trace_sha256": trace_hash,
        "original_trace_sha256": input_hash,
        "duplicate_fraction_requested": duplicate_fraction,
        "delay_seconds": delay_seconds,
        "injected_duplicates": injection_manifest[
            "injected_duplicates"
        ],
        "scenario_name": (scenario or {}).get("name", "legacy"),
        "delay_stats_seconds": injection_manifest["delay_stats_seconds"],
        "algorithm_options": {
            key: value
            for key, value in (options or {}).items()
            if value is not None
        },
    })
    result["algorithm_seed"] = algorithm_seed # AGREGADO NEW

    result["input_file"] = (
        f"generated_trace_{repetition:03d}"
    )

    result_json = run_dir / f"{repetition_name}.json"
    result_csv = run_dir / f"{repetition_name}.csv"

    # Rewrite outputs with the additional metadata.
    write_json(result_json, result)
    write_result_csv(result_csv, result)

    # Save the information needed to reproduce this trace.
    manifest = {
        "repetition": repetition,
        "trace_seed": trace_seed,
        "input_file": str(input_path),
        "original_trace_sha256": input_hash,
        "generated_trace_sha256": trace_hash,
        "duplicate_fraction": duplicate_fraction,
        "delay_seconds": delay_seconds,
        "total_original_events": injection_manifest[
            "total_original_events"
        ],
        "injected_duplicates": injection_manifest[
            "injected_duplicates"
        ],
        "total_output_events": injection_manifest[
            "total_output_events"
        ],
        "duplicate_fraction_of_output": injection_manifest[
            "duplicate_fraction_of_output"
        ],
        "identity_fields": injection_manifest["identity_fields"],
        "scenario": injection_manifest["scenario"],
        "arrival_time_unit": injection_manifest["arrival_time_unit"],
        "delay_stats_seconds": injection_manifest["delay_stats_seconds"],
        "mean_arrival_rate_events_per_second": injection_manifest[
            "mean_arrival_rate_events_per_second"
        ],
    }

    write_json(
        manifest_dir / f"{repetition_name}.json",
        manifest,
    )

    return result, manifest


def aggregate_results(results: list) -> dict:
    """Calculate descriptive statistics across valid repetitions."""

    summary = {}

    for metric in AGGREGATED_METRICS:
        values = [
            float(result[metric])
            for result in results
            if result.get(metric) is not None
        ]

        valid_count = len(values)

        if valid_count == 0:
            summary[metric] = {
                "mean": None,
                "sample_std_dev": None,
                "median": None,
                "min": None,
                "max": None,
                "valid_repetitions": 0,
            }
            continue

        summary[metric] = {
            "mean": statistics.fmean(values),
            "sample_std_dev": (
                statistics.stdev(values)
                if valid_count >= 2
                else None
            ),
            "median": statistics.median(values),
            "min": min(values),
            "max": max(values),
            "valid_repetitions": valid_count,
        }

    return summary

def write_all_runs_csv(file_path: Path, results: list):
    """Write all individual repetitions into one CSV."""

    if not results:
        return

    with file_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=list(results[0].keys()),
        )

        writer.writeheader()

        for result in results:
            writer.writerow({
                key: csv_safe(value)
                for key, value in result.items()
            })


def write_summary_csv(file_path: Path, summary: dict):
    """Write mean and variability statistics into a CSV."""

    columns = [
        "metric",
        "mean",
        "sample_std_dev",
        "median",
        "min",
        "max",
        "valid_repetitions",
    ]

    with file_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for metric, values in summary.items():
            writer.writerow({
                "metric": metric,
                **values,
            })


def run_experiment(args):
    input_path = Path(args.input)
    output_dir = (
        Path(args.output_dir)
        if args.output_dir
        else Path("results/experiments") / args.algorithm
    )

    if not input_path.is_file():
        raise FileNotFoundError(
            f"Original trace not found: {input_path}"
        )

    if args.repetitions < 1:
        raise ValueError("--repetitions must be at least 1.")

    if not 0.0 <= args.duplicate_fraction <= 1.0:
        raise ValueError(
            "--duplicate-fraction must be between 0 and 1."
        )

    if args.delay_seconds < 0:
        raise ValueError("--delay-seconds cannot be negative.")

    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(
            f"Output directory is not empty: {output_dir}\n"
            "Choose a different --output-dir to preserve previous results."
        )

    output_dir.mkdir(parents=True, exist_ok=True)

    if args.keep_traces:
        (output_dir / "traces").mkdir(
            parents=True,
            exist_ok=True,
        )

    input_hash = sha256_file(input_path)
    scenario = load_scenario(args.scenario) if args.scenario else None
    options = algorithm_options(args)

    all_results = []
    all_manifests = []

    print("===== REPEATED BENCHMARK =====")
    print(f"Algorithm: {args.algorithm}")
    print(f"Algorithm base seed: {args.algorithm_seed}")
    print(f"Original trace: {input_path}")
    print(f"Repetitions: {args.repetitions}")
    print(f"Base seed: {args.seed}")
    print(f"Duplicate fraction: {args.duplicate_fraction}")
    if scenario:
        print(f"Scenario: {args.scenario} ({scenario.get('name')})")
    else:
        print(f"Delay: {args.delay_seconds} seconds (legacy mode)")
    print(f"Algorithm options: "
          f"{ {k: v for k, v in options.items() if v is not None} }")
    print(f"Keep generated traces: {args.keep_traces}")
    print()

    for repetition in range(1, args.repetitions + 1):
        # Seed used to generate the duplicate injection.
        trace_seed = args.seed + repetition - 1

        # Independent seed used internally by the algorithm.
        algorithm_seed = args.algorithm_seed + repetition - 1

        print(
            f"[{repetition}/{args.repetitions}] "
            f"Running with trace seed {trace_seed} "
            f"and algorithm seed {algorithm_seed}..."
        )

        if args.keep_traces:

            trace_path = (
                output_dir
                / "traces"
                / f"trace_{repetition:03d}.csv"
            )

            result, manifest = execute_repetition(
                repetition=repetition,
                trace_seed=trace_seed,
                input_path=input_path,
                trace_path=trace_path,
                output_dir=output_dir,
                duplicate_fraction=args.duplicate_fraction,
                delay_seconds=args.delay_seconds,
                input_hash=input_hash,
                algorithm_name=args.algorithm,
                algorithm_seed=algorithm_seed,
                scenario=scenario,
                options=options,
                timeseries_interval_s=args.timeseries_interval,
            )

        else:

            with tempfile.TemporaryDirectory(
                prefix="dedup_trace_"
            ) as temporary_dir:

                trace_path = (
                    Path(temporary_dir)
                    / f"trace_{repetition:03d}.csv"
                )

                result, manifest = execute_repetition(
                    repetition=repetition,
                    trace_seed=trace_seed,
                    input_path=input_path,
                    trace_path=trace_path,
                    output_dir=output_dir,
                    duplicate_fraction=args.duplicate_fraction,
                    delay_seconds=args.delay_seconds,
                    input_hash=input_hash,
                    algorithm_name=args.algorithm,
                    algorithm_seed=algorithm_seed,
                    scenario=scenario,
                    options=options,
                    timeseries_interval_s=args.timeseries_interval,
                )

        all_results.append(result)
        all_manifests.append(manifest)

        print(
            f"    Coverage: "
            f"{result['duplicate_coverage']:.4f} | "
            f"FPR: {result['false_positive_rate']:.4f} | "
            f"Throughput: "
            f"{result['throughput_events_per_second']:.2f} events/s"
        )

    summary_metrics = aggregate_results(all_results)

    summary = {
        "algorithm": args.algorithm,
        "algorithm_base_seed": args.algorithm_seed,
        "algorithm_seed_policy": "base_seed + repetition_index - 1",
        "repetitions": args.repetitions,
        "base_seed": args.seed,
        "seed_policy": "base_seed + repetition_index - 1",
        "input_file": str(input_path),
        "original_trace_sha256": input_hash,
        "duplicate_fraction": args.duplicate_fraction,
        "delay_seconds": None if scenario else args.delay_seconds,
        "scenario_file": args.scenario,
        "scenario": scenario,
        "algorithm_options": {
            k: v for k, v in options.items() if v is not None
        },
        "same_original_trace_for_all_repetitions": True,
        "generated_traces_kept": args.keep_traces,
        "standard_deviation": "Sample standard deviation (n-1)",
        "metrics": summary_metrics,
    }

    write_json(output_dir / "summary.json", summary)

    write_all_runs_csv(
        output_dir / "repetitions.csv",
        all_results,
    )

    write_summary_csv(
        output_dir / "summary.csv",
        summary_metrics,
    )


    print("\n===== AGGREGATED RESULTS =====")

    for metric, values in summary_metrics.items():
        mean = values["mean"]
        std = values["sample_std_dev"]
        valid_count = values["valid_repetitions"]

        if mean is None:
            mean_text = "N/A"
            std_text = "N/A"
        else:
            mean_text = f"{mean:.6f}"
            std_text = (
                f"{std:.6f}"
                if std is not None
                else "N/A (insufficient valid repetitions)"
            )

        print(
            f"{metric}: "
            f"mean={mean_text}, "
            f"sample_std_dev={std_text}, "
            f"valid_repetitions={valid_count}"
        )

    print("\n===== OUTPUT FILES =====")
    print(f"Individual runs: {output_dir / 'runs'}")
    print(f"Manifests: {output_dir / 'manifests'}")
    print(f"All repetitions: {output_dir / 'repetitions.csv'}")
    print(f"Summary CSV: {output_dir / 'summary.csv'}")
    print(f"Summary JSON: {output_dir / 'summary.json'}")


def main():
    parser = argparse.ArgumentParser(
        description="Run repeated deduplication benchmark experiments."
    )

    parser.add_argument(
        "--input",
        default="data/raw/linearroad-small.dat",
        help="Original LinearRoad trace",
    )

    parser.add_argument(
        "--repetitions",
        type=int,
        required=True,
        help="Number of experimental repetitions",
    )

    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Base random seed",
    )

    parser.add_argument(
        "--duplicate-fraction",
        type=float,
        default=0.10,
    )

    parser.add_argument(
        "--delay-seconds",
        type=int,
        default=10,
    )

    parser.add_argument(
        "--output-dir",
        default=None,
        help="Directory for this experiment's results",
    )

    parser.add_argument(
        "--keep-traces",
        action="store_true",
        help="Keep generated CSV traces instead of deleting them",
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
        help="Base random seed for the algorithm",
    )

    parser.add_argument(
        "--scenario",
        default=None,
        help="Scenario JSON (scenarios/S1.json ...). Overrides "
             "--duplicate-fraction and --delay-seconds.",
    )

    parser.add_argument(
        "--timeseries-interval",
        type=float,
        default=5.0,
        help="Sampling interval in seconds of arrival time (default 5)",
    )

    add_algorithm_arguments(parser)

    args = parser.parse_args()

    run_experiment(args)


if __name__ == "__main__":
    main()
