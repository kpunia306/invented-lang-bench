"""CLI runner for Phase 4 invented-language and plain-Python benchmark runs."""

import argparse
import os
import sys
from pathlib import Path

from invented_lang import (
    LLMClientError,
    TASKS,
    TASKS_BY_ID,
    block_if_remote,
    format_summary_table,
    generate_variant,
    load_llm_config,
    run_benchmark,
)
from invented_lang.python_baseline import InteractivePythonApprover


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Run invented-lang or plain-Python benchmark trials.")
    p.add_argument("--mode", choices=("invented", "python"), default="invented")
    p.add_argument("--seed", type=int, default=0, help="Variant RNG seed (for invented mode)")
    p.add_argument("--difficulty", choices=("easy", "hard"), default="hard", help="Variant difficulty")
    p.add_argument("--trials", type=int, default=3, help="Number of trials per task")
    p.add_argument("--temperature", type=float, default=0.6, help="Sampling temperature")
    p.add_argument("--llm-seed", type=int, default=None, help="Optional API seed field")
    p.add_argument("--tasks", nargs="*", default=None, help="Subset of task IDs to run")
    p.add_argument("--limit", type=int, default=None, help="Optional max number of tasks")
    p.add_argument("--model", default=None, help="Override LLM_MODEL")
    p.add_argument("--base-url", default=None, help="Override LLM_BASE_URL")
    p.add_argument("--max-tokens", type=int, default=None, help="Override MAX_OUTPUT_TOKENS")
    p.add_argument("--timeout", type=float, default=None, help="Override REQUEST_TIMEOUT")
    p.add_argument("--step-limit", type=int, default=int(os.getenv("STEP_LIMIT", "10000")))
    p.add_argument("--eval-timeout", type=float, default=float(os.getenv("EVAL_TIMEOUT_SEC", "1.0")))
    p.add_argument("--no-cache", action="store_true", help="Bypass disk response cache")
    p.add_argument("--output", default=None, help="JSONL log output path (default under runs/)")
    p.add_argument(
        "--allow-python-subprocess",
        action="store_true",
        help="Run model-written Python without interactive prompt (use only after review or in a sandbox)",
    )
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    llm_cfg = load_llm_config(
        base_url=args.base_url,
        model=args.model,
        max_tokens=args.max_tokens,
        timeout_sec=args.timeout,
    )
    try:
        block_if_remote(llm_cfg.base_url, allow_remote=llm_cfg.allow_remote)
    except LLMClientError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.tasks:
        unknown = [tid for tid in args.tasks if tid not in TASKS_BY_ID]
        if unknown:
            print(f"ERROR: unknown task ID(s): {unknown}", file=sys.stderr)
            return 2
        selected = [TASKS_BY_ID[tid] for tid in args.tasks]
    else:
        selected = list(TASKS)
    if args.limit is not None:
        selected = selected[: args.limit]

    cfg = generate_variant(args.seed, args.difficulty) if args.mode == "invented" else None
    out_path = Path(args.output) if args.output else Path("runs") / (
        f"{args.mode}_{args.difficulty}_seed{args.seed}.jsonl" if cfg else f"python_baseline.jsonl"
    )

    approver = InteractivePythonApprover() if args.mode == "python" and not args.allow_python_subprocess else None

    print(
        f"Mode={args.mode} | Model={llm_cfg.model} | Endpoint={llm_cfg.base_url} | "
        f"Temp={args.temperature} | Trials={args.trials} | Tasks={len(selected)} | Log={out_path}"
    )
    if cfg is not None:
        print(f"Variant={cfg.variant_id} (block={cfg.block_mode}, assign={cfg.assign_order}, args={cfg.builtin_arg_order})")

    def _on_progress(rec: dict) -> None:
        cache_tag = "cache" if rec["cache_hit"] else f"{rec['llm_elapsed_sec']:.1f}s"
        toks = (rec.get("usage") or {}).get("completion_tokens", "?")
        extra = f" extra_stdout={rec['extra_stdout']!r}" if rec.get("extra_stdout") else ""
        print(
            f"[{rec['task_id']} t={rec['trial']}] passed={rec['passed']} "
            f"({rec['passed_cases']}/{rec['total_cases']}) err={rec['error_type']} "
            f"steps={rec['max_steps']} tok={toks} ({cache_tag}){extra}"
        )

    records = run_benchmark(
        selected,
        llm_cfg=llm_cfg,
        cfg=cfg,
        seed=args.seed if cfg is not None else None,
        mode=args.mode,
        trials=args.trials,
        temperature=args.temperature,
        llm_seed=args.llm_seed,
        include_spec=True,
        step_limit=args.step_limit,
        eval_timeout_sec=args.eval_timeout,
        use_cache=not args.no_cache,
        log_path=out_path,
        python_approver=approver,
        allow_unapproved_python=args.allow_python_subprocess,
        progress_fn=_on_progress,
    )
    print("\n" + format_summary_table(records))
    return 1 if any(r["error_type"] == "api_error" for r in records) else 0


if __name__ == "__main__":
    raise SystemExit(main())
