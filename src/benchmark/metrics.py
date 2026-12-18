
def calculate_metrics(tp, fp, tn, fn):
    """
    Calculate classification metrics for duplicate detection.

    Positive prediction: the algorithm identifies an event
    as a duplicate.

    Positive ground truth: the event is a real duplicate.
    """

    total = tp + fp + tn + fn
    real_duplicates = tp + fn
    real_originals = fp + tn

    def safe_divide(numerator, denominator):
        return (
            numerator / denominator
            if denominator > 0
            else 0.0
        )

    return {
        "total_events": total,

        "true_positives": tp,
        "false_positives": fp,
        "true_negatives": tn,
        "false_negatives": fn,

        "duplicate_coverage": safe_divide(
            tp, real_duplicates
        ),

        "false_positive_rate": safe_divide(
            fp, real_originals
        ),

        "false_negative_rate": safe_divide(
            fn, real_duplicates
        ),

        "precision": safe_divide(
            tp, tp + fp
        ),

        "accuracy": safe_divide(
            tp + tn, total
        ),
    }


def percentile(values, percentage):
    """
    Calculate a percentile using linear interpolation.
    """

    if not values:
        return 0.0

    ordered = sorted(values)

    position = (len(ordered) - 1) * percentage / 100

    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)

    fraction = position - lower

    return (
        ordered[lower] * (1 - fraction)
        + ordered[upper] * fraction
    )


def calculate_latency_metrics(latencies_ns):
    """
    Calculate latency statistics in nanoseconds.
    """

    if not latencies_ns:
        return {
            "average_latency_ns": 0.0,
            "p50_latency_ns": 0.0,
            "p95_latency_ns": 0.0,
            "p99_latency_ns": 0.0,
        }

    return {
        "average_latency_ns": (
            sum(latencies_ns) / len(latencies_ns)
        ),

        "p50_latency_ns": percentile(latencies_ns, 50),
        "p95_latency_ns": percentile(latencies_ns, 95),
        "p99_latency_ns": percentile(latencies_ns, 99),
    }
