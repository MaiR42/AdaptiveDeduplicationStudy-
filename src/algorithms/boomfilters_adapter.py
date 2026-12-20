
import json
import os
import subprocess
from pathlib import Path

from src.adapters.base import DeduplicationAlgorithm


class BoomFiltersAdapter(DeduplicationAlgorithm):
    """
    Python adapter for Tyler Treat's BoomFilters library.

    Supported algorithms:
        - scalable
        - stable
        - inverse
        - counting
        - classic

    Policy:
        Test first; insert only when the element is not recognized
        as a member.

    A persistent Go process handles the events sequentially.
    """

    DEFAULT_SEED = 42

    SUPPORTED_ALGORITHMS = {
        "scalable",
        "stable",
        "inverse",
        "counting",
        "classic",
    }

    # The Go bridge returns its statistics once and then exits.
    supports_periodic_memory = False

    def __init__(self, algorithm="classic", seed=None):
        self.algorithm = algorithm.lower()

        if self.algorithm not in self.SUPPORTED_ALGORITHMS:
            raise ValueError(
                f"Unsupported BoomFilters algorithm: {algorithm}"
            )

        self.seed = self.DEFAULT_SEED if seed is None else int(seed)

        if not -(2**63) <= self.seed < 2**63:
            raise ValueError("seed must fit in a signed 64-bit integer.")

        self.project_root = Path(__file__).resolve().parents[2]

        self.bridge_dir = self.project_root / "go_bridge"
        self.build_dir = self.bridge_dir / "build"
        self.bridge_binary = self.build_dir / "boom_bridge"

        self.go_process = None
        self._stats_cache = None

    @property
    def name(self):
        return f"BOOM_{self.algorithm.upper()}"

    def _ensure_bridge(self):
        """Compile the Go bridge if it is missing or outdated."""

        if not self.bridge_dir.joinpath("main.go").exists():
            raise FileNotFoundError(
                f"Go bridge source not found: {self.bridge_dir / 'main.go'}"
            )

        sources = [
            self.bridge_dir / "main.go",
            self.bridge_dir / "go.mod",
            self.bridge_dir / "go.sum",
        ]

        if not self.bridge_binary.exists():
            needs_build = True
        else:
            binary_time = self.bridge_binary.stat().st_mtime_ns

            needs_build = any(
                source.exists() and source.stat().st_mtime_ns > binary_time
                for source in sources
            )

        if not needs_build:
            return

        if not self.bridge_dir.joinpath("go.mod").exists():
            raise FileNotFoundError(
                "go.mod not found. Initialize the Go module first."
            )

        self.build_dir.mkdir(parents=True, exist_ok=True)

        command = [
            "go",
            "build",
            "-o",
            str(self.bridge_binary),
            ".",
        ]

        try:
            result = subprocess.run(
                command,
                cwd=self.bridge_dir,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
        except FileNotFoundError as error:
            raise RuntimeError(
                "Go was not found. Install Go before using BoomFilters."
            ) from error

        if result.returncode != 0:
            raise RuntimeError(
                "Could not compile the BoomFilters Go bridge:\n"
                f"{result.stderr}"
            )

    def reset(self):
        """Start a fresh Go process with an empty filter."""

        self.close()
        self._ensure_bridge()

        env = os.environ.copy()

        # Ensure rand.Seed() remains effective in recent Go versions.
        debug_options = [
            option
            for option in env.get("GODEBUG", "").split(",")
            if option and not option.startswith("randseednop=")
        ]
        debug_options.append("randseednop=0")
        env["GODEBUG"] = ",".join(debug_options)

        command = [
            str(self.bridge_binary),
            self.algorithm,
            str(self.seed),
        ]

        try:
            self.go_process = subprocess.Popen(
                command,
                cwd=self.project_root,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                bufsize=1,
                env=env,
            )
        except OSError as error:
            raise RuntimeError(
                f"Could not start BoomFilters Go bridge: {error}"
            ) from error

        self._stats_cache = None

    def _process_error(self, message):
        """Build an informative error using the Go process stderr."""

        process = self.go_process

        if process is None:
            return RuntimeError(message)

        if process.poll() is not None:
            stderr = process.stderr.read() if process.stderr else ""
            return RuntimeError(
                f"{message}\nGo bridge stderr: {stderr}"
            )

        return RuntimeError(message)

    def process(self, event_key: tuple, arrival_time: int) -> bool:
        """
        Process one LinearRoad event.

        arrival_time is accepted for interface compatibility but is not
        used by these five BoomFilters implementations.

        Returns:
            True: duplicate detected.
            False: classified as distinct.
        """

        process = self.go_process

        if process is None:
            raise RuntimeError("BoomFilters Go process is not running.")

        if self._stats_cache is not None:
            raise RuntimeError(
                "The BoomFilters process has already returned its statistics."
            )

        if process.poll() is not None:
            raise self._process_error(
                "BoomFilters Go process terminated unexpectedly."
            )

        if len(event_key) != 15:
            raise ValueError(
                f"Expected 15 event fields, got {len(event_key)}."
            )

        item = ",".join(str(value) for value in event_key)

        try:
            process.stdin.write(item + "\n")
            process.stdin.flush()

            response = process.stdout.readline()

        except (BrokenPipeError, OSError) as error:
            raise RuntimeError(
                f"Communication with BoomFilters failed: {error}"
            ) from error

        if response == "":
            raise self._process_error(
                "BoomFilters Go bridge returned no response."
            )

        response = response.strip()

        if response not in ("0", "1"):
            raise RuntimeError(
                f"Unexpected BoomFilters response: {response!r}"
            )

        return response == "1"

    def _request_stats(self):
        """Request statistics once and cache the returned JSON."""

        if self._stats_cache is not None:
            return self._stats_cache

        process = self.go_process

        if process is None:
            raise RuntimeError("BoomFilters Go process is not running.")

        if process.poll() is not None:
            raise self._process_error(
                "BoomFilters process terminated before returning statistics."
            )

        try:
            process.stdin.write("__STATS__\n")
            process.stdin.flush()

            response = process.stdout.readline()

        except (BrokenPipeError, OSError) as error:
            raise RuntimeError(
                f"Could not request BoomFilters statistics: {error}"
            ) from error

        if response == "":
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

            stderr = process.stderr.read() if process.stderr else ""

            raise RuntimeError(
                "BoomFilters bridge returned no statistics.\n"
                f"Go bridge stderr: {stderr}"
            )

        try:
            stats = json.loads(response)
        except json.JSONDecodeError as error:
            raise RuntimeError(
                f"Invalid JSON returned by BoomFilters: {response!r}"
            ) from error

        try:
            return_code = process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            raise RuntimeError(
                "BoomFilters bridge did not terminate after STATS."
            )

        stderr = process.stderr.read() if process.stderr else ""

        if return_code != 0:
            raise RuntimeError(
                f"BoomFilters bridge exited with code {return_code}.\n"
                f"{stderr}"
            )

        self._stats_cache = stats

        return self._stats_cache

    def memory_usage_bytes(self):
        """
        Return additional live Go heap memory.

        This is measured by Go as HeapAlloc after GC minus the
        pre-filter baseline. It is not exact physical filter memory.
        """

        stats = self._request_stats()

        value = stats.get("go_heap_delta_bytes")

        return None if value is None else int(value)

    def get_stats(self):
        """Return Go bridge statistics and adapter metadata."""

        stats = dict(self._request_stats())

        stats["uses_arrival_time"] = False
        stats["uses_internal_random_seed"] = (
            self.algorithm == "stable"
        )
        stats["insertion_policy"] = "test_then_add_if_not_member"

        return stats

    def close(self):
        """Close the persistent Go process."""

        process = self.go_process
        self.go_process = None

        if process is None:
            return

        try:
            if process.poll() is None:
                if process.stdin and not process.stdin.closed:
                    process.stdin.close()

                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.terminate()

                    try:
                        process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()

        finally:
            for stream in (
                process.stdin,
                process.stdout,
                process.stderr,
            ):
                if stream and not stream.closed:
                    stream.close()
