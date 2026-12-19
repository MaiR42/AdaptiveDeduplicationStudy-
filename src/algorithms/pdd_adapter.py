
import math
import subprocess
from pathlib import Path

from src.adapters.base import DeduplicationAlgorithm


class PDDAdapter(DeduplicationAlgorithm):
    """
    Python adapter for the PDD Java implementation.

    Supported algorithms:
        - bsbf
        - bsbfsd
        - rlbsbf

    The Java process remains alive while events are processed.
    """

    DEFAULT_SEED = 42

    def __init__(
        self,
        algorithm="bsbf",
        seed=None,
        num_bits=100_000,
        num_hash_functions=9,
    ):
        self.algorithm = algorithm.lower()

        if self.algorithm not in ("bsbf", "bsbfsd", "rlbsbf"):
            raise ValueError(f"Unsupported PDD algorithm: {algorithm}")

        if num_bits <= 0:
            raise ValueError("num_bits must be positive.")

        if num_hash_functions <= 0:
            raise ValueError("num_hash_functions must be positive.")

        self.num_bits = num_bits
        self.num_hash_functions = num_hash_functions
        self.seed = self.DEFAULT_SEED if seed is None else int(seed)

        if not -(2**63) <= self.seed < 2**63:
            raise ValueError("seed must fit in a signed Java long.")

        # Project paths.
        self.project_root = Path(__file__).resolve().parents[2]

        self.bridge_dir = self.project_root / "java_bridge" / "build"
        self.bridge_class = self.bridge_dir / "PddBridge.class"

        self.pdd_jar = (
            self.project_root
            / "external"
            / "PDD"
            / "build"
            / "libs"
            / "PDD.jar"
        )

        self.java_process = None

        self.queries = 0
        self.new_events = 0
        self.duplicates_detected = 0

        self.reset()

    @property
    def name(self):
        return self.algorithm.upper()

    def _validate_build(self):
        if not self.bridge_class.exists():
            raise FileNotFoundError(
                f"Java Bridge not found: {self.bridge_class}. "
                "Compile PddBridge.java first."
            )

        if not self.pdd_jar.exists():
            raise FileNotFoundError(
                f"PDD JAR not found: {self.pdd_jar}. "
                "Build the PDD project first."
            )

    def reset(self):
        """Start a fresh Java process and a new filter instance."""

        self.close()
        self._validate_build()

        classpath = f"{self.bridge_dir}:{self.pdd_jar}"

        command = [
            "java",
            "-cp",
            classpath,
            "PddBridge",
            self.algorithm,
            str(self.num_bits),
            str(self.num_hash_functions),
            str(self.seed),
        ]

        self.java_process = subprocess.Popen(
            command,
            cwd=self.project_root,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )

        self.queries = 0
        self.new_events = 0
        self.duplicates_detected = 0

    def process(self, event_key: tuple, arrival_time: int) -> bool:
        """
        Process an event.

        arrival_time is accepted for interface compatibility but
        is not used by BSBF, BSBFSD or RLBSBF.

        Returns:
            True: detected duplicate.
            False: classified as distinct.
        """

        if self.java_process is None:
            raise RuntimeError("PDD Java process is not running.")

        if self.java_process.poll() is not None:
            stderr = self.java_process.stderr.read()

            raise RuntimeError(
                f"PDD Java process terminated unexpectedly: {stderr}"
            )

        if len(event_key) != 15:
            raise ValueError(
                f"Expected 15 event fields, got {len(event_key)}."
            )

        # Deterministic representation of the original LinearRoad fields.
        item = ",".join(str(value) for value in event_key)

        try:
            self.java_process.stdin.write(item + "\n")
            self.java_process.stdin.flush()

            response = self.java_process.stdout.readline()

        except (BrokenPipeError, OSError) as error:
            raise RuntimeError(
                f"Communication with PDD failed: {error}"
            ) from error

        if response == "":
            stderr = self.java_process.stderr.read()

            raise RuntimeError(
                f"PDD Java Bridge returned no response: {stderr}"
            )

        response = response.strip()

        if response not in ("0", "1"):
            raise RuntimeError(
                f"Unexpected PDD response: {response!r}"
            )

        self.queries += 1

        is_duplicate = response == "1"

        if is_duplicate:
            self.duplicates_detected += 1
        else:
            self.new_events += 1

        return is_duplicate

    def _physical_memory(self):
        """
        Calculate memory allocated by the BitArray long[] buffers.

        Excludes Java object headers, references and JVM overhead.
        """

        bits_per_filter = self.num_bits // self.num_hash_functions
        words_per_filter = math.ceil(bits_per_filter / 64)

        physical_bits = (
            self.num_hash_functions * words_per_filter * 64
        )

        memory_bytes = (
            self.num_hash_functions * words_per_filter * 8
        )

        return physical_bits, memory_bytes

    def memory_usage_bytes(self):
        """Return physical memory occupied by the BitArray buffers."""

        _, memory_bytes = self._physical_memory()

        return memory_bytes

    def get_stats(self):
        """Return configuration and runtime statistics."""

        physical_bits, memory_bytes = self._physical_memory()

        return {
            "algorithm": self.algorithm.upper(),

            "num_bits_requested": self.num_bits,
            "num_hash_functions": self.num_hash_functions,

            "physical_bits_allocated": physical_bits,
            "physical_memory_bytes": memory_bytes,

            "queries": self.queries,
            "new_events": self.new_events,
            "duplicates_detected": self.duplicates_detected,

            "algorithm_seed": self.seed,
            "uses_internal_random_seed": True,

            "uses_arrival_time": False,
        }

    def close(self):
        """Close the persistent Java process."""

        process = self.java_process

        if process is None:
            return

        self.java_process = None

        try:
            if process.stdin and not process.stdin.closed:
                process.stdin.close()

            process.wait(timeout=5)

        except subprocess.TimeoutExpired:
            process.terminate()

            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

        finally:
            if process.stdout:
                process.stdout.close()

            if process.stderr:
                process.stderr.close()
