
import argparse
import csv
import heapq
import json
import random

from itertools import groupby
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


def count_events(input_path: str) -> int:
    """Count source events without keeping them in memory."""
    return sum(1 for _ in read_events(input_path))


def inject_duplicates(
    input_path: str,
    output_path: str,
    duplicate_fraction: float = 0.10,
    delay_seconds: int = 10,
    seed: int = 42,
) -> dict:
    """
    Create a trace with controlled duplicate events.

    duplicate_fraction:
        Fraction of ORIGINAL events selected to receive
        exactly one duplicate copy.

    delay_seconds:
        Logical delay between the original event time
        and the duplicate's arrival time.

    The input must be ordered by event_time.
    Original event fields are never modified.
    """

    if not 0.0 <= duplicate_fraction <= 1.0:
        raise ValueError("duplicate_fraction must be between 0 and 1.")

    if delay_seconds < 0:
        raise ValueError("delay_seconds cannot be negative.")

    input_file = Path(input_path)
    output_file = Path(output_path)

    if not input_file.is_file():
        raise FileNotFoundError(f"Input file not found: {input_file}")

    if input_file.resolve() == output_file.resolve():
        raise ValueError("Input and output files must be different.")

    total_originals = count_events(str(input_file))

    if total_originals == 0:
        raise ValueError("The input file contains no events.")

    # Select an exact number of original events reproducibly.
    duplicate_count = int(total_originals * duplicate_fraction)

    rng = random.Random(seed)

    selected_indices = set(
        rng.sample(range(total_originals), duplicate_count)
    )

    output_file.parent.mkdir(parents=True, exist_ok=True)

    # Pending duplicates:
    # (arrival_time, source_event_id, source_line, event_values)
    pending = []

    arrival_id = 0
    source_event_id = 0
    previous_event_time = None

    def write_original(writer, event, source_id):
        nonlocal arrival_id

        writer.writerow([
            arrival_id,
            event.event_time,
            source_id,
            0,
            "",
            event.line_number,
            *event.values,
        ])

        arrival_id += 1

    def write_duplicate(writer, duplicate):
        nonlocal arrival_id

        due_time, source_id, source_line, values = duplicate

        writer.writerow([
            arrival_id,
            due_time,
            source_id,
            1,
            source_id,
            source_line,
            *values,
        ])

        arrival_id += 1

    with input_file.open("r", encoding="ascii", newline="") as source:
        with output_file.open("w", encoding="utf-8", newline="") as target:

            writer = csv.writer(target)
            writer.writerow(OUTPUT_FIELDS)

            events = read_events(str(input_file))

            # Process all original events sharing the same event_time.
            for event_time, group in groupby(
                events,
                key=lambda event: event.event_time,
            ):

                if (
                    previous_event_time is not None
                    and event_time < previous_event_time
                ):
                    raise ValueError(
                        "Input events are not ordered by event_time. "
                        f"Found {event_time} after {previous_event_time}."
                    )

                previous_event_time = event_time

                # Emit copies whose arrival time is earlier than this
                # original event-time group.
                while pending and pending[0][0] < event_time:
                    write_duplicate(writer, heapq.heappop(pending))

                # Emit originals and schedule their possible copies.
                for event in group:

                    current_source_id = source_event_id

                    write_original(
                        writer,
                        event,
                        current_source_id,
                    )

                    if current_source_id in selected_indices:
                        duplicate = (
                            event_time + delay_seconds,
                            current_source_id,
                            event.line_number,
                            event.values,
                        )

                        heapq.heappush(pending, duplicate)

                    source_event_id += 1

                # Copies arriving at this exact time are emitted
                # after all originals with the same event_time.
                while pending and pending[0][0] <= event_time:
                    write_duplicate(writer, heapq.heappop(pending))

            # Emit remaining copies after the last original event.
            while pending:
                write_duplicate(writer, heapq.heappop(pending))

    total_output = total_originals + duplicate_count

    manifest = {
        "input_file": str(input_file),
        "output_file": str(output_file),
        "total_original_events": total_originals,
        "injected_duplicates": duplicate_count,
        "total_output_events": total_output,
        "duplicate_fraction_of_originals": (
            duplicate_count / total_originals
        ),
        "duplicate_fraction_of_output": (
            duplicate_count / total_output
        ),
        "delay_seconds": delay_seconds,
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
        "--duplicate-fraction",
        type=float,
        default=0.10,
        help="Fraction of original events to duplicate (default: 0.10)",
    )

    parser.add_argument(
        "--delay-seconds",
        type=int,
        default=10,
        help="Logical delay for each duplicate (default: 10)",
    )

    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for reproducibility (default: 42)",
    )

    args = parser.parse_args()

    manifest = inject_duplicates(
        input_path=args.input,
        output_path=args.output,
        duplicate_fraction=args.duplicate_fraction,
        delay_seconds=args.delay_seconds,
        seed=args.seed,
    )

    print("\n===== DUPLICATE INJECTION SUMMARY =====")

    for key, value in manifest.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
