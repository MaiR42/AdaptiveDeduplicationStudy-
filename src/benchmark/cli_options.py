"""Command-line options shared by the single and repeated runners."""


def add_algorithm_arguments(parser):
    group = parser.add_argument_group(
        "algorithm configuration",
        "Options ignored by algorithms that do not use them.",
    )

    group.add_argument(
        "--window-seconds",
        type=float,
        default=None,
        help="Retention interval W for tlbf and exact_ttl "
             "(fractional seconds allowed; default 60).",
    )
    group.add_argument(
        "--tlbf-capacity",
        type=int,
        default=None,
        help="Initial TLBF capacity (default 14516).",
    )
    group.add_argument(
        "--tlbf-error-level",
        type=int,
        default=None,
        help="TLBF false-positive exponent: FPR target 10^-level (default 3).",
    )
    group.add_argument("--redis-port", type=int, default=None)

    adaptive = parser.add_argument_group("tlbf_adaptive controller")
    adaptive.add_argument("--w-init", type=float, default=None,
                          help="Initial W in seconds (default 30).")
    adaptive.add_argument("--w-min", type=float, default=None,
                          help="Minimum W in seconds (default 1).")
    adaptive.add_argument("--w-max", type=float, default=None,
                          help="Maximum W and monitor horizon (default 120).")
    adaptive.add_argument("--quantile", type=float, default=None,
                          help="Delay quantile q (default 0.99).")
    adaptive.add_argument("--margin", type=float, default=None,
                          help="Safety margin m (default 0.2).")
    adaptive.add_argument("--control-period", type=float, default=None,
                          help="Control period T_c in seconds (default 10).")
    adaptive.add_argument("--observation-window", type=float, default=None,
                          help="Delay observation window in seconds (default 30).")
    adaptive.add_argument("--hysteresis", type=float, default=None,
                          help="Minimum change of W in seconds (default 1).")
    adaptive.add_argument("--min-observations", type=int, default=None,
                          help="Minimum delays per decision (default 10).")
    adaptive.add_argument("--sample-modulus", type=int, default=None,
                          help="Monitor samples ids with crc32 %% N == 0 (default 20).")
    adaptive.add_argument("--memory-budget-bytes", type=int, default=None,
                          help="Optional memory budget M_budget.")
    adaptive.add_argument("--monitor-horizon-factor", type=float, default=None,
                          help="Monitor horizon = min(W_max, kappa*W) (default 3).")
    adaptive.add_argument("--ewma-alpha", type=float, default=None,
                          help="EWMA weight for the arrival rate (default 0.3).")


def algorithm_options(args) -> dict:
    """Translate parsed CLI arguments into algorithm keyword options."""

    return {
        "time_span_seconds": args.window_seconds,
        "capacity": args.tlbf_capacity,
        "error_level": args.tlbf_error_level,
        "port": args.redis_port,
        "w_init_s": args.w_init,
        "w_min_s": args.w_min,
        "w_max_s": args.w_max,
        "quantile_q": args.quantile,
        "margin": args.margin,
        "control_period_s": args.control_period,
        "observation_window_s": args.observation_window,
        "hysteresis_s": args.hysteresis,
        "min_observations": args.min_observations,
        "sample_modulus": args.sample_modulus,
        "memory_budget_bytes": args.memory_budget_bytes,
        "ewma_alpha": args.ewma_alpha,
        "monitor_horizon_factor": args.monitor_horizon_factor,
    }
