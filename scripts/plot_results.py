"""
Summarize and plot the ablation produced by scripts/run_ablation.sh.

Outputs (in <root>/):
  ablation_summary.csv   one row per scenario x configuration (means/std)
  frontier_<S>.png       duplicate coverage vs. mean memory, per scenario
  timeseries_<S>.png     W and interval coverage over time (repetition 1)

Usage: python -m scripts.plot_results --root results/ablation
"""

import argparse
import csv
import json

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


METRICS = (
    "duplicate_coverage",
    "false_positive_rate",
    "mean_memory_bytes",
    "peak_memory_bytes",
    "mean_window_seconds",
    "cpu_us_per_event",
    "server_cpu_seconds",
    "p99_latency_ns",
)


def load_summary(directory: Path):
    path = directory / "summary.json"
    if not path.is_file():
        return None
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def metric(summary, name, field="mean"):
    values = summary.get("metrics", summary).get(name)
    if isinstance(values, dict):
        return values.get(field)
    return None


def read_timeseries(path: Path):
    with path.open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="results/ablation")
    args = parser.parse_args()

    root = Path(args.root)
    rows = []

    for scenario_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        scenario = scenario_dir.name
        points = []

        for config_dir in sorted(p for p in scenario_dir.iterdir() if p.is_dir()):
            summary = load_summary(config_dir)
            if summary is None:
                continue

            row = {"scenario": scenario, "configuration": config_dir.name}
            for name in METRICS:
                row[f"{name}_mean"] = metric(summary, name, "mean")
                row[f"{name}_std"] = metric(summary, name, "sample_std_dev")
            rows.append(row)

            coverage = row["duplicate_coverage_mean"]
            memory = row["mean_memory_bytes_mean"]
            if coverage is not None and memory is not None:
                points.append((config_dir.name, memory, coverage))

        if points:
            figure, axis = plt.subplots(figsize=(4.5, 3.2))
            for name, memory, coverage in points:
                marker = "*" if "adaptive" in name else "o"
                size = 120 if "adaptive" in name else 40
                axis.scatter(memory / 1024, coverage, marker=marker, s=size)
                axis.annotate(name, (memory / 1024, coverage),
                              fontsize=7, xytext=(4, 3),
                              textcoords="offset points")
            axis.set_xlabel("Mean memory (KiB)")
            axis.set_ylabel("Duplicate coverage")
            axis.set_title(f"{scenario}: coverage vs. memory")
            axis.grid(alpha=0.3)
            figure.tight_layout()
            figure.savefig(root / f"frontier_{scenario}.png", dpi=200)
            plt.close(figure)

        series = {}
        for config_dir in sorted(p for p in scenario_dir.iterdir() if p.is_dir()):
            path = config_dir / "runs" / "repetition_001_timeseries.csv"
            if path.is_file() and config_dir.name.startswith("tlbf"):
                series[config_dir.name] = read_timeseries(path)

        if series:
            figure, (top, bottom) = plt.subplots(
                2, 1, figsize=(5, 4.2), sharex=True
            )
            for name, samples in series.items():
                t = [to_float(s["t_s"]) for s in samples]
                window = [to_float(s["window_s"]) for s in samples]
                coverage = [to_float(s["interval_coverage"]) for s in samples]
                top.plot(t, window, label=name, linewidth=1.2)
                bottom.plot(t, coverage, label=name, linewidth=1.0)
            top.set_ylabel("W (s)")
            bottom.set_ylabel("Interval coverage")
            bottom.set_xlabel("Arrival time (s)")
            top.set_title(f"{scenario}: retention interval and coverage")
            top.legend(fontsize=7)
            top.grid(alpha=0.3)
            bottom.grid(alpha=0.3)
            figure.tight_layout()
            figure.savefig(root / f"timeseries_{scenario}.png", dpi=200)
            plt.close(figure)

    if rows:
        with (root / "ablation_summary.csv").open(
            "w", newline="", encoding="utf-8"
        ) as file:
            writer = csv.DictWriter(file, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)

    print(f"Summarized {len(rows)} configurations in {root}")


if __name__ == "__main__":
    main()
