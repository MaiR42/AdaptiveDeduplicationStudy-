"""
Adaptive TLBF: a control layer on top of the Time-limited Bloom Filter.

The underlying structure is the same TLBF used by ``TLBFAdapter``
(RedisBloom AgePartitionedBF with logical clock). The false-positive
target is never changed; only the retention interval W is adapted, via the
study's ``APBF.SETSPAN`` command.

Controller (every ``control_period_s`` of simulated arrival time):

    W_del = quantile_q(observed delays) * (1 + margin)
    W_mem = memory_budget / (c * lambda_hat)          (only with a budget)
    W_new = clamp(min(W_del, W_mem), W_min, W_max)

W is changed only if |W_new - W| > hysteresis and at least
``min_observations`` delays were observed in the observation window.

Delay monitor: an exact map, restricted to a deterministic hash sample of
identifiers (``crc32(id) % sample_modulus == 0``), stores the first arrival
of each sampled identifier for min(W_max, kappa * W). A later delivery of a sampled
identifier yields its exact delay, even if it exceeds the current W, which
avoids the partial-observability bias of only looking at detected
duplicates. Ground-truth labels are never used.
"""

import math
import zlib

from collections import deque

from src.algorithms.tlbf_adapter import TLBFAdapter


US = 1_000_000

# Nominal cost of a monitor entry: 64-bit id hash + 64-bit timestamp.
MONITOR_BYTES_PER_ENTRY = 16
# Nominal cost of a stored delay observation: timestamp + delay.
OBSERVATION_BYTES = 16


def quantile(values, q):
    ordered = sorted(values)
    if not ordered:
        return None
    position = (len(ordered) - 1) * q
    low, high = math.floor(position), math.ceil(position)
    if low == high:
        return ordered[low]
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


class AdaptiveTLBFAdapter(TLBFAdapter):

    def __init__(
        self,
        seed=None,
        w_init_s=30.0,
        w_min_s=1.0,
        w_max_s=120.0,
        quantile_q=0.99,
        margin=0.20,
        control_period_s=10.0,
        observation_window_s=30.0,
        hysteresis_s=1.0,
        min_observations=10,
        sample_modulus=20,
        memory_budget_bytes=None,
        ewma_alpha=0.3,
        monitor_horizon_factor=3.0,
        **tlbf_kwargs,
    ):
        if not 0 < w_min_s <= w_init_s <= w_max_s:
            raise ValueError("Require 0 < w_min <= w_init <= w_max.")
        if not 0 < quantile_q < 1:
            raise ValueError("quantile_q must be in (0, 1).")
        if sample_modulus < 1:
            raise ValueError("sample_modulus must be >= 1.")

        super().__init__(
            seed=seed,
            time_span_seconds=w_init_s,
            key_prefix="study:tlbf-adaptive",
            **tlbf_kwargs,
        )

        self.w_init_s = float(w_init_s)
        self.w_min_s = float(w_min_s)
        self.w_max_s = float(w_max_s)
        self.quantile_q = float(quantile_q)
        self.margin = float(margin)
        self.control_period_us = int(control_period_s * US)
        self.observation_window_us = int(observation_window_s * US)
        self.hysteresis_s = float(hysteresis_s)
        self.min_observations = int(min_observations)
        self.sample_modulus = int(sample_modulus)
        self.memory_budget_bytes = (
            int(memory_budget_bytes) if memory_budget_bytes else None
        )
        self.ewma_alpha = float(ewma_alpha)
        if monitor_horizon_factor < 1:
            raise ValueError("monitor_horizon_factor must be >= 1.")
        self.monitor_horizon_factor = float(monitor_horizon_factor)

    @property
    def name(self):
        return "TLBF-Adaptive"

    # ------------------------------------------------------------------
    # State
    # ------------------------------------------------------------------

    def reset(self):
        self.time_span_seconds = self.w_init_s
        super().reset()

        self.monitor_first = {}         # sampled id -> first arrival (us)
        self.monitor_order = deque()    # (first arrival us, id)
        self.observations = deque()     # (arrival us, delay s)
        self.peak_monitor_entries = 0

        self.last_control_us = None
        self.new_in_period = 0
        self.rate_ewma = None

        self.history = []
        self.window_changes = 0
        self.memory_limited_periods = 0

    # ------------------------------------------------------------------
    # Monitor
    # ------------------------------------------------------------------

    def _monitor(self, item: str, now_us: int) -> None:
        if zlib.crc32(item.encode()) % self.sample_modulus != 0:
            return

        horizon = now_us - int(self.monitor_horizon_s() * US)

        while self.monitor_order and self.monitor_order[0][0] < horizon:
            first, key = self.monitor_order.popleft()
            if self.monitor_first.get(key) == first:
                del self.monitor_first[key]

        first = self.monitor_first.get(item)

        if first is None:
            self.monitor_first[item] = now_us
            self.monitor_order.append((now_us, item))
            if len(self.monitor_first) > self.peak_monitor_entries:
                self.peak_monitor_entries = len(self.monitor_first)
        else:
            self.observations.append((now_us, (now_us - first) / US))

    def monitor_horizon_s(self) -> float:
        """
        The monitor keeps sampled first arrivals for kappa * W (capped at
        W_max). Delays up to kappa times the current window remain
        observable, which is enough to detect that W is too short; W then
        grows on the next decision, so the horizon grows with it.
        """
        return min(self.w_max_s, self.monitor_horizon_factor * self.time_span_seconds)

    # ------------------------------------------------------------------
    # Controller
    # ------------------------------------------------------------------

    def _control(self, now_us: int) -> None:
        if self.last_control_us is None:
            self.last_control_us = now_us
            return

        elapsed_us = now_us - self.last_control_us
        if elapsed_us < self.control_period_us:
            return

        # Rate of distinct identifiers admitted to the filter.
        period_rate = self.new_in_period / (elapsed_us / US)
        self.rate_ewma = (
            period_rate if self.rate_ewma is None
            else self.ewma_alpha * period_rate
            + (1 - self.ewma_alpha) * self.rate_ewma
        )
        self.new_in_period = 0
        self.last_control_us = now_us

        limit = now_us - self.observation_window_us
        while self.observations and self.observations[0][0] < limit:
            self.observations.popleft()

        delays = [delay for _, delay in self.observations]
        current = self.time_span_seconds

        entry = {
            "t_s": now_us / US,
            "w_before_s": current,
            "observations": len(delays),
            "rate_ewma": self.rate_ewma,
            "w_del_s": None,
            "w_mem_s": None,
            "memory_limited": False,
            "changed": False,
        }

        if len(delays) < self.min_observations:
            entry["w_after_s"] = current
            self.history.append(entry)
            return

        w_del = quantile(delays, self.quantile_q) * (1 + self.margin)
        target = w_del
        entry["w_del_s"] = w_del

        if self.memory_budget_bytes and self.rate_ewma:
            # Bytes per retained identifier, calibrated online from the
            # structure itself (size / (rate * current window)).
            structure = super().memory_usage_bytes()
            retained = max(1.0, self.rate_ewma * current)
            cost = structure / retained
            w_mem = self.memory_budget_bytes / (cost * self.rate_ewma)
            entry["w_mem_s"] = w_mem
            if w_mem < w_del:
                target = w_mem
                entry["memory_limited"] = True
                self.memory_limited_periods += 1

        target = min(max(target, self.w_min_s), self.w_max_s)

        if abs(target - current) > self.hysteresis_s:
            self._set_span_ms(int(round(target * 1000)))
            self.time_span_seconds = target
            self.window_changes += 1
            entry["changed"] = True

        entry["w_after_s"] = self.time_span_seconds
        self.history.append(entry)

    # ------------------------------------------------------------------
    # Interface
    # ------------------------------------------------------------------

    def process(self, event_key: tuple, arrival_time: int) -> bool:
        now_us = int(arrival_time)

        self._control(now_us)

        is_duplicate = super().process(event_key, arrival_time)

        if not is_duplicate:
            self.new_in_period += 1

        item = ",".join(str(value) for value in event_key)
        self._monitor(item, now_us)

        return is_duplicate

    def current_window_seconds(self):
        return float(self.time_span_seconds)

    def monitor_memory_bytes(self) -> int:
        return (
            len(self.monitor_first) * MONITOR_BYTES_PER_ENTRY
            + len(self.observations) * OBSERVATION_BYTES
        )

    def memory_usage_bytes(self):
        """TLBF structure (APBF.INFO) + nominal monitor state."""
        return super().memory_usage_bytes() + self.monitor_memory_bytes()

    def get_stats(self) -> dict:
        stats = super().get_stats()

        windows = [entry["w_after_s"] for entry in self.history]

        stats.update({
            "controller": {
                "w_init_s": self.w_init_s,
                "w_min_s": self.w_min_s,
                "w_max_s": self.w_max_s,
                "quantile_q": self.quantile_q,
                "margin": self.margin,
                "control_period_s": self.control_period_us / US,
                "observation_window_s": self.observation_window_us / US,
                "hysteresis_s": self.hysteresis_s,
                "min_observations": self.min_observations,
                "sample_modulus": self.sample_modulus,
                "memory_budget_bytes": self.memory_budget_bytes,
                "ewma_alpha": self.ewma_alpha,
                "monitor_horizon_factor": self.monitor_horizon_factor,
            },
            "final_window_s": self.time_span_seconds,
            "window_changes": self.window_changes,
            "memory_limited_periods": self.memory_limited_periods,
            "mean_window_s": (sum(windows) / len(windows)) if windows else None,
            "min_window_s": min(windows) if windows else None,
            "max_window_s": max(windows) if windows else None,
            "monitor_entries": len(self.monitor_first),
            "peak_monitor_entries": self.peak_monitor_entries,
            "monitor_memory_bytes": self.monitor_memory_bytes(),
            "control_history": self.history,
        })

        return stats
