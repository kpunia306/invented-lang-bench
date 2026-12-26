"""Phase 5 multi-seed controls, resumable cache-isolated runner, and segmented reporting."""

from collections import Counter
from dataclasses import asdict, dataclass, replace
import json
import math
from pathlib import Path
import time
from typing import Any, Callable, Iterable, Mapping, Sequence
import uuid

import httpx

from .grader import run_trial
from .llm_client import LLMClientError, LLMConfig
from .python_baseline import InteractivePythonApprover
from .renderer import render_base_source
from .task_catalog import TASKS
from .tasks import TaskSpec, evaluate_solution
from .variant import VariantConfig
from .variant_gen import generate_variant

PHASE5_SEEDS: tuple[int, ...] = (0, 1, 2, 3)
PHASE5_DEFAULT_CACHE_DIR = Path(".cache/phase5_v1")
PHASE5_SMOKE_CACHE_DIR = Path(".cache/llm_responses")
PHASE5_DEFAULT_OUTPUT_DIR = Path("runs/phase5")
EXCLUDED_ERROR_TYPES = frozenset({"api_error", "approval_denied"})
PHASE5_CONDITION_ORDER: tuple[str, ...] = (
    "dummy",
    "python",
    "easy_spec",
    "hard_spec",
    "easy_nospec",
    "hard_nospec",
)


@dataclass(frozen=True)
class Phase5Condition:
    """Configuration for a single Phase 5 benchmark condition."""

    name: str
    mode: str  # "dummy" | "python" | "invented"
    variant_difficulties: tuple[str, ...]
    seeds: tuple[int, ...]
    include_spec: bool
    trials: int

    @property
    def variants_count(self) -> int:
        if self.mode == "python":
            return 1
        return len(self.variant_difficulties) * len(self.seeds)

    def scheduled_calls(self, num_tasks: int = len(TASKS)) -> int:
        return self.variants_count * num_tasks * self.trials

    def scheduled_llm_calls(self, num_tasks: int = len(TASKS)) -> int:
        return 0 if self.mode == "dummy" else self.scheduled_calls(num_tasks)


def build_phase5_conditions(
    seeds: Sequence[int] = PHASE5_SEEDS,
    *,
    trials_invented: int = 1,
    trials_python: int = 3,
) -> dict[str, Phase5Condition]:
    """Construct the 6 Phase 5 conditions (dummy, python, easy/hard with/without spec)."""
    if trials_invented <= 0:
        raise ValueError(f"trials_invented must be >= 1, got {trials_invented}")
    if trials_python <= 0:
        raise ValueError(f"trials_python must be >= 1, got {trials_python}")
    seed_tuple = tuple(seeds)
    if not seed_tuple:
        raise ValueError("seeds must not be empty")

    conds = [
        Phase5Condition(
            name="dummy",
            mode="dummy",
            variant_difficulties=("easy", "hard"),
            seeds=seed_tuple,
            include_spec=False,
            trials=1,
        ),
        Phase5Condition(
            name="python",
            mode="python",
            variant_difficulties=(),
            seeds=(),
            include_spec=False,
            trials=trials_python,
        ),
        Phase5Condition(
            name="easy_spec",
            mode="invented",
            variant_difficulties=("easy",),
            seeds=seed_tuple,
            include_spec=True,
            trials=trials_invented,
        ),
        Phase5Condition(
            name="hard_spec",
            mode="invented",
            variant_difficulties=("hard",),
            seeds=seed_tuple,
            include_spec=True,
            trials=trials_invented,
        ),
        Phase5Condition(
            name="easy_nospec",
            mode="invented",
            variant_difficulties=("easy",),
            seeds=seed_tuple,
            include_spec=False,
            trials=trials_invented,
        ),
        Phase5Condition(
            name="hard_nospec",
            mode="invented",
            variant_difficulties=("hard",),
            seeds=seed_tuple,
            include_spec=False,
            trials=trials_invented,
        ),
    ]
    return {c.name: c for c in conds}


def validate_phase5_cache_dir(cache_dir: Path | str, *, allow_shared_cache: bool = False) -> Path:
    """Prevent accidental reuse of the Phase 4 smoke-run response cache."""
    resolved = Path(cache_dir).expanduser()
    if not allow_shared_cache and resolved.resolve() == PHASE5_SMOKE_CACHE_DIR.resolve():
        raise LLMClientError(
            f"Refusing to use Phase 4 smoke cache dir {PHASE5_SMOKE_CACHE_DIR}; "
            f"use a dedicated Phase 5 cache dir (default: {PHASE5_DEFAULT_CACHE_DIR}) "
            "or pass --allow-shared-cache."
        )
    return resolved


def condition_cache_dir(
    base_cache_dir: Path | str,
    condition_name: str,
    *,
    variant_difficulty: str | None = None,
    seed: int | None = None,
) -> Path:
    """Return isolated cache subfolder per condition and (when present) variant seed."""
    base = Path(base_cache_dir)
    if variant_difficulty is not None and seed is not None:
        return base / condition_name / f"{variant_difficulty}-{seed}"
    return base / condition_name


def count_cached_responses(cache_dir: Path | str) -> int:
    """Count cached completion JSON files across cache_dir and all subfolders."""
    p = Path(cache_dir)
    if not p.exists():
        return 0
    return sum(1 for item in p.rglob("*.json") if item.is_file())


def expected_condition_settings(
    cond: Phase5Condition,
    llm_cfg: LLMConfig,
    temperature: float,
) -> tuple[str, float, int]:
    """Return expected (model, temperature, max_tokens) logged for cond."""
    if cond.mode == "dummy":
        return ("dummy-zero", 0.0, 0)
    return (llm_cfg.model, float(temperature), int(llm_cfg.max_tokens))


def validate_resume_settings(
    records: Sequence[Mapping[str, Any]],
    *,
    model: str,
    temperature: float,
    max_tokens: int,
    log_path: Path | str,
) -> None:
    """Stop with an error if logged records used a different model, temperature, or max_tokens."""
    for idx, rec in enumerate(records, start=1):
        diffs: list[str] = []
        logged_model = rec.get("model")
        if logged_model != model:
            diffs.append(f"model: logged={logged_model!r} current={model!r}")

        logged_temp = rec.get("temperature")
        try:
            temp_ok = logged_temp is not None and math.isclose(
                float(logged_temp), float(temperature), rel_tol=0.0, abs_tol=1e-12
            )
        except (TypeError, ValueError):
            temp_ok = False
        if not temp_ok:
            diffs.append(f"temperature: logged={logged_temp!r} current={temperature!r}")

        logged_max_tok = rec.get("max_tokens")
        if logged_max_tok != max_tokens:
            diffs.append(f"max_tokens: logged={logged_max_tok!r} current={max_tokens!r}")

        if diffs:
            raise LLMClientError(
                f"Cannot resume {log_path} (record {idx}): logged settings differ from current settings ("
                + "; ".join(diffs)
                + ")."
            )


def infer_condition(rec: Mapping[str, Any]) -> str:
    """Resolve a record's condition label consistently."""
    cond = rec.get("condition")
    if isinstance(cond, str) and cond:
        return cond
    mode = rec.get("mode")
    if mode == "dummy":
        return "dummy"
    if mode == "python":
        return "python"
    diff = rec.get("variant_difficulty") or "unknown"
    spec_tag = "spec" if rec.get("include_spec", True) else "nospec"
    return f"{diff}_{spec_tag}"


def trial_key(rec: Mapping[str, Any]) -> tuple[Any, ...]:
    """Stable unique key identifying one scheduled trial for resume & deduplication."""
    return (
        infer_condition(rec),
        rec.get("mode"),
        rec.get("task_id"),
        rec.get("variant_difficulty"),
        rec.get("seed"),
        bool(rec.get("include_spec", False)),
        int(rec.get("trial", 0)),
    )


def _record_priority(rec: Mapping[str, Any]) -> int:
    err = rec.get("error_type")
    if err == "api_error":
        return 0
    if err == "approval_denied":
        return 1
    return 2


def deduplicate_records(records: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Keep at most one record per trial key, preferring graded results and latest attempts."""
    chosen_slot: dict[tuple[Any, ...], int] = {}
    chosen_meta: dict[tuple[Any, ...], tuple[int, int, dict[str, Any]]] = {}
    out: list[dict[str, Any]] = []

    for idx, raw in enumerate(records):
        rec = dict(raw)
        rec["condition"] = infer_condition(rec)
        key = trial_key(rec)
        rank = _record_priority(rec)
        if key not in chosen_slot:
            chosen_slot[key] = len(out)
            chosen_meta[key] = (rank, idx, rec)
            out.append(rec)
            continue

        prev_rank, prev_idx, _ = chosen_meta[key]
        if (rank, idx) >= (prev_rank, prev_idx):
            chosen_meta[key] = (rank, idx, rec)
            out[chosen_slot[key]] = rec
    return out


def load_jsonl_records(log_path: Path | str) -> list[dict[str, Any]]:
    """Load JSONL records from log_path if it exists."""
    p = Path(log_path)
    if not p.exists():
        return []
    out: list[dict[str, Any]] = []
    with p.open("r", encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except ValueError as exc:
                raise ValueError(f"Invalid JSON in {p} line {lineno}: {exc}") from exc
            if not isinstance(obj, dict):
                raise ValueError(f"Expected JSON object in {p} line {lineno}")
            out.append(obj)
    return out


def is_completed_for_resume(
    rec: Mapping[str, Any],
    *,
    retry_api_errors: bool = True,
    retry_denied: bool = False,
) -> bool:
    """Return True if a logged trial should be skipped when resuming."""
    err = rec.get("error_type")
    if err == "api_error":
        return not retry_api_errors
    if err == "approval_denied":
        return not retry_denied
    return True


def build_dummy_source(task: TaskSpec, cfg: VariantConfig) -> str:
    """Build a valid constant-0 dummy solution in variant cfg syntax."""
    if task.entry_fn is None:
        base = "print(0)\n"
    else:
        arity = len(task.test_cases[0].call_args)
        reserved_params = ("a", "b", "c")
        params = ", ".join(
            reserved_params[i] if i < len(reserved_params) else f"p{i}"
            for i in range(arity)
        )
        base = f"fn {task.entry_fn}({params}) {{\n    return 0\n}}\n"
    return render_base_source(base, cfg)


def run_dummy_trial(
    task: TaskSpec,
    cfg: VariantConfig,
    seed: int,
    *,
    run_id: str = "",
    step_limit: int = 10_000,
    eval_timeout_sec: float = 1.0,
) -> dict[str, Any]:
    """Evaluate a trivial constant-0 baseline program locally (0 LLM calls)."""
    dummy_src = build_dummy_source(task, cfg)
    t0 = time.monotonic()
    ev = evaluate_solution(dummy_src, task, cfg, step_limit=step_limit, timeout_sec=eval_timeout_sec)
    elapsed = time.monotonic() - t0
    return {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()),
        "run_id": run_id,
        "condition": "dummy",
        "mode": "dummy",
        "task_id": task.task_id,
        "task_type": task.task_type,
        "task_difficulty": task.difficulty,
        "trial": 0,
        "model": "dummy-zero",
        "base_url": "",
        "temperature": 0.0,
        "max_tokens": 0,
        "seed": seed,
        "variant_difficulty": cfg.difficulty,
        "llm_seed": None,
        "include_spec": False,
        "variant": asdict(cfg),
        "prompt": "",
        "prompt_messages": [],
        "raw_reply": dummy_src,
        "finish_reason": "stop",
        "extracted_code": dummy_src,
        "passed": ev.passed,
        "passed_cases": ev.passed_cases,
        "total_cases": ev.total_cases,
        "error_type": ev.error_type,
        "detail": ev.detail,
        "extra_stdout": ev.extra_stdout,
        "max_steps": ev.max_steps,
        "total_steps": ev.total_steps,
        "usage": {},
        "cache_hit": False,
        "llm_elapsed_sec": 0.0,
        "eval_elapsed_sec": round(elapsed, 4),
    }


def _iter_condition_schedule(
    cond: Phase5Condition,
    tasks: Sequence[TaskSpec],
) -> Iterable[tuple[TaskSpec, str | None, int | None, VariantConfig | None, int]]:
    if cond.mode == "python":
        for task in tasks:
            for trial in range(cond.trials):
                yield task, None, None, None, trial
        return

    for diff in cond.variant_difficulties:
        for seed in cond.seeds:
            cfg = generate_variant(seed, diff)
            for task in tasks:
                for trial in range(cond.trials):
                    yield task, diff, seed, cfg, trial


def run_phase5_condition(
    cond: Phase5Condition,
    *,
    llm_cfg: LLMConfig,
    tasks: Sequence[TaskSpec] = TASKS,
    output_dir: Path | str = PHASE5_DEFAULT_OUTPUT_DIR,
    temperature: float = 0.6,
    llm_seed: int | None = None,
    step_limit: int = 10_000,
    eval_timeout_sec: float = 1.0,
    use_cache: bool = True,
    allow_shared_cache: bool = False,
    retry_api_errors: bool = True,
    retry_denied: bool = False,
    max_consecutive_api_errors: int = 5,
    client: httpx.Client | None = None,
    python_approver: Callable[[str, TaskSpec], bool] | None = None,
    allow_unapproved_python: bool = False,
    resume_notice_fn: Callable[[int, int], None] | None = None,
    progress_fn: Callable[[dict[str, Any]], None] | None = None,
) -> list[dict[str, Any]]:
    """Run one Phase 5 condition into output_dir/<condition>.jsonl, resuming cleanly without duplicates."""
    if cond.mode != "dummy":
        validate_phase5_cache_dir(llm_cfg.cache_dir, allow_shared_cache=allow_shared_cache)

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / f"{cond.name}.jsonl"

    existing_raw = load_jsonl_records(log_path)
    exp_model, exp_temp, exp_max_tok = expected_condition_settings(cond, llm_cfg, temperature)
    validate_resume_settings(
        existing_raw,
        model=exp_model,
        temperature=exp_temp,
        max_tokens=exp_max_tok,
        log_path=log_path,
    )
    existing_dedup = deduplicate_records(existing_raw)
    completed_keys = {
        trial_key(rec)
        for rec in existing_dedup
        if is_completed_for_resume(
            rec,
            retry_api_errors=retry_api_errors,
            retry_denied=retry_denied,
        )
    }

    schedule = list(_iter_condition_schedule(cond, tasks))
    pending: list[tuple[TaskSpec, str | None, int | None, VariantConfig | None, int]] = []
    for item in schedule:
        task, diff, seed, _, trial = item
        k = (cond.name, cond.mode, task.task_id, diff, seed, bool(cond.include_spec), int(trial))
        if k not in completed_keys:
            pending.append(item)

    if resume_notice_fn is not None:
        resume_notice_fn(len(schedule) - len(pending), len(pending))

    all_records: list[dict[str, Any]] = list(existing_dedup)
    if not pending:
        return all_records

    run_id = uuid.uuid4().hex[:12]
    consecutive_api_errors = 0
    approver = (
        python_approver
        if python_approver is not None
        else (InteractivePythonApprover() if cond.mode == "python" and not allow_unapproved_python else None)
    )

    with log_path.open("a", encoding="utf-8") as log_fh:
        for task, diff, seed, cfg, trial in pending:
            if cond.mode == "dummy":
                assert cfg is not None and seed is not None
                rec = run_dummy_trial(
                    task,
                    cfg,
                    seed,
                    run_id=run_id,
                    step_limit=step_limit,
                    eval_timeout_sec=eval_timeout_sec,
                )
            else:
                trial_llm_cfg = replace(
                    llm_cfg,
                    cache_dir=condition_cache_dir(
                        llm_cfg.cache_dir,
                        cond.name,
                        variant_difficulty=diff,
                        seed=seed,
                    ),
                )
                rec = run_trial(
                    task,
                    llm_cfg=trial_llm_cfg,
                    cfg=cfg,
                    seed=seed,
                    mode=cond.mode,
                    trial=trial,
                    temperature=temperature,
                    llm_seed=llm_seed,
                    include_spec=cond.include_spec,
                    step_limit=step_limit,
                    eval_timeout_sec=eval_timeout_sec,
                    use_cache=use_cache,
                    run_id=run_id,
                    condition=cond.name,
                    client=client,
                    python_approver=approver,
                    allow_unapproved_python=allow_unapproved_python,
                )
                rec["condition"] = cond.name

            log_fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            log_fh.flush()
            all_records.append(rec)
            if progress_fn is not None:
                progress_fn(rec)

            if rec["error_type"] == "api_error":
                consecutive_api_errors += 1
                if max_consecutive_api_errors > 0 and consecutive_api_errors >= max_consecutive_api_errors:
                    raise LLMClientError(
                        f"Stopped {cond.name} after {consecutive_api_errors} consecutive api_error "
                        f"failures ({rec['detail']}). Partial progress saved in {log_path}."
                    )
            else:
                consecutive_api_errors = 0

    return deduplicate_records(all_records)


def _empty_bucket() -> dict[str, Any]:
    return {
        "passed": 0,
        "scored": 0,
        "api_error": 0,
        "approval_denied": 0,
        "excluded": 0,
        "total_records": 0,
        "pass_rate": None,
    }


def _add_to_bucket(bucket: dict[str, Any], rec: Mapping[str, Any]) -> None:
    bucket["total_records"] += 1
    err = rec.get("error_type")
    if err == "api_error":
        bucket["api_error"] += 1
        bucket["excluded"] += 1
    elif err == "approval_denied":
        bucket["approval_denied"] += 1
        bucket["excluded"] += 1
    else:
        bucket["scored"] += 1
        if rec.get("passed"):
            bucket["passed"] += 1
    bucket["pass_rate"] = (
        bucket["passed"] / bucket["scored"] if bucket["scored"] > 0 else None
    )


def summarize_condition(
    records: Iterable[Mapping[str, Any]],
    *,
    condition_name: str = "",
) -> dict[str, Any]:
    """Summarize deduplicated records for one condition, excluding api_error and approval_denied from pass rates."""
    deduped = deduplicate_records(records)
    overall = _empty_bucket()
    by_type = {t: _empty_bucket() for t in ("write", "fix", "translate")}
    by_diff = {d: _empty_bucket() for d in ("easy", "medium", "hard")}
    by_seed: dict[str, dict[str, Any]] = {}
    by_task: dict[str, dict[str, Any]] = {}
    graded_errors: Counter[str] = Counter()
    excluded_errors: Counter[str] = Counter()
    prompt_tokens = 0
    completion_tokens = 0
    total_tokens = 0
    cache_hits = 0
    llm_elapsed_sec = 0.0
    eval_elapsed_sec = 0.0

    for rec in deduped:
        _add_to_bucket(overall, rec)
        ttype = str(rec.get("task_type") or "")
        if ttype in by_type:
            _add_to_bucket(by_type[ttype], rec)
        tdiff = str(rec.get("task_difficulty") or "")
        if tdiff in by_diff:
            _add_to_bucket(by_diff[tdiff], rec)

        vdiff = rec.get("variant_difficulty")
        seed = rec.get("seed")
        seed_label = f"{vdiff}-{seed}" if vdiff is not None and seed is not None else "python"
        _add_to_bucket(by_seed.setdefault(seed_label, _empty_bucket()), rec)

        tid = str(rec.get("task_id") or "")
        _add_to_bucket(by_task.setdefault(tid, _empty_bucket()), rec)

        err = str(rec.get("error_type") or "")
        if err in EXCLUDED_ERROR_TYPES:
            excluded_errors[err] += 1
        elif err and err != "passed":
            graded_errors[err] += 1

        usage = rec.get("usage") or {}
        if isinstance(usage, Mapping):
            prompt_tokens += int(usage.get("prompt_tokens") or 0)
            completion_tokens += int(usage.get("completion_tokens") or 0)
            total_tokens += int(usage.get("total_tokens") or 0)
        if rec.get("cache_hit"):
            cache_hits += 1
        llm_elapsed_sec += float(rec.get("llm_elapsed_sec") or 0.0)
        eval_elapsed_sec += float(rec.get("eval_elapsed_sec") or 0.0)

    return {
        "condition": condition_name,
        "overall": overall,
        "by_type": by_type,
        "by_task_difficulty": by_diff,
        "by_seed": by_seed,
        "by_task": by_task,
        "graded_errors": dict(graded_errors),
        "excluded_errors": dict(excluded_errors),
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "cache_hits": cache_hits,
            "llm_elapsed_sec": round(llm_elapsed_sec, 2),
            "eval_elapsed_sec": round(eval_elapsed_sec, 2),
        },
    }


def load_phase5_logs(
    output_dir: Path | str = PHASE5_DEFAULT_OUTPUT_DIR,
    conditions: Sequence[str] = PHASE5_CONDITION_ORDER,
) -> dict[str, list[dict[str, Any]]]:
    """Load and deduplicate existing Phase 5 condition logs from output_dir."""
    base = Path(output_dir)
    loaded: dict[str, list[dict[str, Any]]] = {}
    for name in conditions:
        p = base / f"{name}.jsonl"
        if p.exists():
            loaded[name] = deduplicate_records(load_jsonl_records(p))
    return loaded


def _fmt_bucket(bucket: Mapping[str, Any], *, star: bool = False) -> str:
    p = int(bucket["passed"])
    s = int(bucket["scored"])
    mark = "*" if star else ""
    if s == 0:
        return f"N/A (0/0){mark}"
    pct = 100.0 * p / s
    return f"{p}/{s} ({pct:.1f}%){mark}"


def format_phase5_report(
    records_by_condition: Mapping[str, Sequence[Mapping[str, Any]]],
    *,
    cache_dir: Path | str | None = None,
) -> str:
    """Format multi-condition Phase 5 tables, keeping api_error and approval_denied out of pass rates."""
    ordered = [c for c in PHASE5_CONDITION_ORDER if c in records_by_condition]
    ordered.extend(c for c in records_by_condition if c not in ordered)
    if not ordered:
        return "No Phase 5 logs found."

    summaries = {
        name: summarize_condition(records_by_condition[name], condition_name=name)
        for name in ordered
    }

    lines = [
        "=== Phase 5 Baselines & Controls Report ===",
        f"CacheDir: {cache_dir}" if cache_dir is not None else "CacheDir: (unspecified)",
        "Pass rates count graded trials only (api_error and approval_denied excluded from denominators).",
        "",
        "Condition     Write            Fix              Translate*       Overall          Excluded (api/denied)",
        "------------  ---------------  ---------------  ---------------  ---------------  ---------------------",
    ]
    for name in ordered:
        s = summaries[name]
        ov = s["overall"]
        bt = s["by_type"]
        excl = f"{ov['excluded']} ({ov['api_error']}/{ov['approval_denied']})"
        lines.append(
            f"{name:<12}  "
            f"{_fmt_bucket(bt['write']):<15}  "
            f"{_fmt_bucket(bt['fix']):<15}  "
            f"{_fmt_bucket(bt['translate'], star=(name == 'python')):<15}  "
            f"{_fmt_bucket(ov):<15}  "
            f"{excl}"
        )

    lines.extend(
        [
            "",
            "* Caveat: in python mode, Translate prompts use an English algorithm description rather than",
            "  translating existing Python code, so python Translate is NOT a like-for-like comparison.",
            "  Compare invented vs python primarily on Write and Fix.",
            "",
            "--- By Task Difficulty (Write/Fix/Translate combined, excluded omitted from denominators) ---",
            "Condition     Task-Easy        Task-Medium      Task-Hard        Graded errors",
            "------------  ---------------  ---------------  ---------------  ------------------------------",
        ]
    )
    for name in ordered:
        s = summaries[name]
        bd = s["by_task_difficulty"]
        err_str = ", ".join(f"{k}={v}" for k, v in sorted(s["graded_errors"].items())) or "-"
        lines.append(
            f"{name:<12}  "
            f"{_fmt_bucket(bd['easy']):<15}  "
            f"{_fmt_bucket(bd['medium']):<15}  "
            f"{_fmt_bucket(bd['hard']):<15}  "
            f"{err_str}"
        )

    lines.extend(
        [
            "",
            "--- Per-Seed Breakdown (with excluded counts logged separately) ---",
            "Condition     Variant/Seed  Write            Fix              Translate        Overall          Excluded (api/denied)",
            "------------  ------------  ---------------  ---------------  ---------------  ---------------  ---------------------",
        ]
    )
    for name in ordered:
        deduped = deduplicate_records(records_by_condition[name])
        seed_groups: dict[str, list[dict[str, Any]]] = {}
        for rec in deduped:
            vdiff = rec.get("variant_difficulty")
            seed = rec.get("seed")
            label = f"{vdiff}-{seed}" if vdiff is not None and seed is not None else "python"
            seed_groups.setdefault(label, []).append(rec)
        for label in sorted(seed_groups):
            sub = summarize_condition(seed_groups[label], condition_name=f"{name}:{label}")
            ov = sub["overall"]
            bt = sub["by_type"]
            excl = f"{ov['excluded']} ({ov['api_error']}/{ov['approval_denied']})"
            lines.append(
                f"{name:<12}  {label:<12}  "
                f"{_fmt_bucket(bt['write']):<15}  "
                f"{_fmt_bucket(bt['fix']):<15}  "
                f"{_fmt_bucket(bt['translate'], star=(name == 'python')):<15}  "
                f"{_fmt_bucket(ov):<15}  "
                f"{excl}"
            )

    lines.extend(
        [
            "",
            "--- Tokens, Cache Hits & Timing ---",
            "Condition     Logged  PromptTok  CompTok  CacheHits  LLM_s    Eval_s",
            "------------  ------  ---------  -------  ---------  -------  ------",
        ]
    )
    for name in ordered:
        s = summaries[name]
        u = s["usage"]
        lines.append(
            f"{name:<12}  {s['overall']['total_records']:<6}  "
            f"{u['prompt_tokens']:<9}  {u['completion_tokens']:<7}  "
            f"{u['cache_hits']:<9}  {u['llm_elapsed_sec']:<7.1f}  {u['eval_elapsed_sec']:.2f}"
        )

    return "\n".join(lines)
