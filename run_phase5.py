"""CLI runner and reporter for Phase 5 baselines and controls."""

import argparse
import os
from pathlib import Path
import sys
from typing import Any

from invented_lang import LLMClientError, TASKS, TASKS_BY_ID, block_if_remote, load_llm_config
from invented_lang.phase5 import (
    PHASE5_CONDITION_ORDER,
    PHASE5_DEFAULT_CACHE_DIR,
    PHASE5_DEFAULT_OUTPUT_DIR,
    PHASE5_SEEDS,
    build_phase5_conditions,
    count_cached_responses,
    expected_condition_settings,
    format_phase5_report,
    load_jsonl_records,
    load_phase5_logs,
    run_phase5_condition,
    validate_phase5_cache_dir,
    validate_resume_settings,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Run and report Phase 5 multi-seed controls.")
    p.add_argument(
        "--conditions",
        nargs="+",
        choices=PHASE5_CONDITION_ORDER,
        default=list(PHASE5_CONDITION_ORDER),
        help="Subset of Phase 5 conditions to run or report.",
    )
    p.add_argument("--seeds", nargs="+", type=int, default=list(PHASE5_SEEDS), help="Variant RNG seeds (default: 0 1 2 3).")
    p.add_argument("--trials-invented", type=int, default=1, help="Trials per (seed, task) for invented conditions (default: 1).")
    p.add_argument("--trials-python", type=int, default=3, help="Trials per task for Python baseline (default: 3).")
    p.add_argument("--temperature", type=float, default=0.6, help="Sampling temperature (default: 0.6).")
    p.add_argument("--llm-seed", type=int, default=None, help="Optional API seed field.")
    p.add_argument("--tasks", nargs="*", default=None, help="Optional subset of task IDs.")
    p.add_argument("--limit", type=int, default=None, help="Optional max number of tasks.")
    p.add_argument("--output-dir", default=str(PHASE5_DEFAULT_OUTPUT_DIR), help="Directory for Phase 5 condition JSONL logs.")
    p.add_argument("--cache-dir", default=str(PHASE5_DEFAULT_CACHE_DIR), help="Dedicated Phase 5 response cache directory.")
    p.add_argument(
        "--allow-shared-cache",
        action="store_true",
        help="Allow reusing Phase 4 cache dir (.cache/llm_responses); blocked by default.",
    )
    p.add_argument(
        "--reset-cache",
        action="store_true",
        help="Delete cached .json files inside --cache-dir (including subfolders) before starting.",
    )
    p.add_argument("--no-cache", action="store_true", help="Disable disk response cache reads/writes.")
    p.add_argument(
        "--retry-denied",
        action="store_true",
        help="Retry previously logged approval_denied trials when resuming.",
    )
    p.add_argument(
        "--no-retry-api-errors",
        action="store_true",
        help="Skip retrying previously logged api_error trials when resuming.",
    )
    p.add_argument(
        "--max-consecutive-api-errors",
        type=int,
        default=5,
        help="Abort condition cleanly after N consecutive api_error failures (0 disables).",
    )
    p.add_argument("--model", default=None, help="Override LLM_MODEL.")
    p.add_argument("--base-url", default=None, help="Override LLM_BASE_URL.")
    p.add_argument("--max-tokens", type=int, default=None, help="Override MAX_OUTPUT_TOKENS.")
    p.add_argument("--timeout", type=float, default=None, help="Override REQUEST_TIMEOUT.")
    p.add_argument("--step-limit", type=int, default=int(os.getenv("STEP_LIMIT", "10000")))
    p.add_argument("--eval-timeout", type=float, default=float(os.getenv("EVAL_TIMEOUT_SEC", "1.0")))
    p.add_argument(
        "--allow-python-subprocess",
        action="store_true",
        help="Run model-written Python without interactive prompts (python3 -I in temp dir, NOT a full OS sandbox).",
    )
    p.add_argument(
        "--report-only",
        action="store_true",
        help="Read existing logs in --output-dir and print the Phase 5 report without running trials.",
    )
    return p.parse_args(argv)


def _clear_cache_files(cache_dir: Path) -> int:
    if not cache_dir.exists():
        return 0
    removed = 0
    for pattern in ("*.json", "*.json.tmp"):
        for path in cache_dir.rglob(pattern):
            if path.is_file():
                path.unlink()
                if pattern == "*.json":
                    removed += 1
    for sub in sorted((p for p in cache_dir.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        try:
            sub.rmdir()
        except OSError:
            pass
    return removed


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    out_dir = Path(args.output_dir)

    if args.report_only:
        loaded = load_phase5_logs(out_dir, args.conditions)
        print(format_phase5_report(loaded, cache_dir=args.cache_dir))
        return 0

    try:
        cache_dir = validate_phase5_cache_dir(args.cache_dir, allow_shared_cache=args.allow_shared_cache)
        llm_cfg = load_llm_config(
            base_url=args.base_url,
            model=args.model,
            max_tokens=args.max_tokens,
            timeout_sec=args.timeout,
            cache_dir=cache_dir,
        )
    except LLMClientError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    conditions_map = build_phase5_conditions(
        seeds=args.seeds,
        trials_invented=args.trials_invented,
        trials_python=args.trials_python,
    )
    selected_conditions = [conditions_map[name] for name in args.conditions]

    if any(c.mode != "dummy" for c in selected_conditions):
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
        selected_tasks = [TASKS_BY_ID[tid] for tid in args.tasks]
    else:
        selected_tasks = list(TASKS)
    if args.limit is not None:
        selected_tasks = selected_tasks[: args.limit]

    try:
        for cond in selected_conditions:
            log_path = out_dir / f"{cond.name}.jsonl"
            existing = load_jsonl_records(log_path)
            exp_model, exp_temp, exp_max_tok = expected_condition_settings(cond, llm_cfg, args.temperature)
            validate_resume_settings(
                existing,
                model=exp_model,
                temperature=exp_temp,
                max_tokens=exp_max_tok,
                log_path=log_path,
            )
    except LLMClientError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.reset_cache:
        removed = _clear_cache_files(cache_dir)
        print(f"Cleared {removed} cached response file(s) from {cache_dir}.")

    total_llm = sum(c.scheduled_llm_calls(len(selected_tasks)) for c in selected_conditions)
    total_evals = sum(c.scheduled_calls(len(selected_tasks)) for c in selected_conditions)
    existing_cache_entries = count_cached_responses(cache_dir)
    print(
        f"Phase5 | Model={llm_cfg.model} | Endpoint={llm_cfg.base_url} | Temp={args.temperature} | "
        f"Seeds={args.seeds} | Tasks={len(selected_tasks)} | ScheduledEvals={total_evals} (LLM={total_llm})\n"
        f"OutputDir={out_dir} | CacheDir={cache_dir} (enabled={not args.no_cache}, existing_entries={existing_cache_entries})"
    )

    def _on_progress(rec: dict[str, Any]) -> None:
        cond_name = rec.get("condition", "")
        vlabel = (
            f"{rec['variant_difficulty']}-{rec['seed']}"
            if rec.get("variant_difficulty") is not None and rec.get("seed") is not None
            else rec.get("mode", "")
        )
        cache_tag = "cache" if rec.get("cache_hit") else f"{rec['llm_elapsed_sec']:.1f}s"
        toks = (rec.get("usage") or {}).get("completion_tokens", "?")
        print(
            f"[{cond_name} | {vlabel} | {rec['task_id']} t={rec['trial']}] "
            f"passed={rec['passed']} ({rec['passed_cases']}/{rec['total_cases']}) "
            f"err={rec['error_type']} steps={rec['max_steps']} tok={toks} ({cache_tag})"
        )

    exit_code = 0
    try:
        for cond in selected_conditions:
            def _notice(done_n: int, pending_n: int, *, cname: str = cond.name) -> None:
                print(f"\n==> Condition {cname}: {done_n} already logged, {pending_n} to run")

            run_phase5_condition(
                cond,
                llm_cfg=llm_cfg,
                tasks=selected_tasks,
                output_dir=out_dir,
                temperature=args.temperature,
                llm_seed=args.llm_seed,
                step_limit=args.step_limit,
                eval_timeout_sec=args.eval_timeout,
                use_cache=not args.no_cache,
                allow_shared_cache=args.allow_shared_cache,
                retry_api_errors=not args.no_retry_api_errors,
                retry_denied=args.retry_denied,
                max_consecutive_api_errors=args.max_consecutive_api_errors,
                allow_unapproved_python=args.allow_python_subprocess,
                resume_notice_fn=_notice,
                progress_fn=_on_progress,
            )
    except KeyboardInterrupt:
        print("\nInterrupted; partial progress saved. Re-run the same command to resume cleanly.", file=sys.stderr)
        exit_code = 130
    except LLMClientError as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        exit_code = 1

    loaded = load_phase5_logs(out_dir, args.conditions)
    print("\n" + format_phase5_report(loaded, cache_dir=cache_dir))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
