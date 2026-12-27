"""Phase 4 benchmark prompt builder, code extractor, JSONL logger, and multi-trial runner."""

from collections import Counter, defaultdict
from contextlib import nullcontext
from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any, Callable, Sequence
import uuid

import httpx

try:
    import agent_obs
except ImportError:
    agent_obs = None

from .llm_client import LLMClientError, LLMConfig, chat_completion
from .python_baseline import evaluate_python_solution, render_python_prompt
from .renderer import render_spec
from .task_catalog import TASKS
from .tasks import TaskEvalResult, TaskSpec, evaluate_solution, render_task_prompt
from .variant import VariantConfig

_FENCED_BLOCK_RE = re.compile(r"```([^\r\n`]*)\r?\n(.*?)```", re.DOTALL)
_INLINE_FENCE_RE = re.compile(r"```([^\n`]+)```")
_NON_CODE_LANGS = frozenset({"output", "expected", "console"})


def extract_code_block(raw_reply: str, *, mode: str = "invented") -> str | None:
    """Extract the final closed fenced code block from a model reply, or None if missing."""
    matches = _FENCED_BLOCK_RE.findall(raw_reply)
    non_empty = [(lang.strip().lower(), body.strip("\r\n")) for lang, body in matches if body.strip()]
    if non_empty:
        if mode == "python":
            py_blocks = [
                body
                for lang, body in non_empty
                if (lang.split("=", 1)[-1].strip() if "=" in lang else lang) in {"python", "py", "python3"}
            ]
            if py_blocks:
                return py_blocks[-1]
        code_blocks = [body for lang, body in non_empty if lang not in _NON_CODE_LANGS]
        return code_blocks[-1] if code_blocks else non_empty[-1][1]

    inline_matches = [m.strip() for m in _INLINE_FENCE_RE.findall(raw_reply) if m.strip()]
    if inline_matches:
        return inline_matches[-1]
    return None


def build_prompt_messages(
    task: TaskSpec,
    cfg: VariantConfig | None,
    *,
    mode: str = "invented",
    include_spec: bool = True,
) -> tuple[list[dict[str, str]], str]:
    """Construct chat messages and combined user prompt (with full variant spec when invented)."""
    if mode == "python":
        system_msg = (
            "You are a precise coding assistant. Reply with a single ```python fenced code block "
            "containing only valid Python 3 code matching the instructions."
        )
        user_msg = render_python_prompt(task)
    elif mode == "invented":
        if cfg is None:
            raise ValueError("VariantConfig is required for invented mode")
        system_msg = (
            "You are a precise coding assistant. Follow the provided language specification strictly. "
            "Wrap your entire reply in one triple-backtick code block: start with ``` on its own line "
            "(followed by a newline), put only valid code in that language inside, and end with ``` on its own line."
        )
        task_text = render_task_prompt(task, cfg)
        format_hint = (
            "\n\nOutput format: start your reply with ``` on its own line, then the code, then ``` on its own line."
        )
        if include_spec:
            spec_text = render_spec(cfg).rstrip("\n")
            user_msg = f"{spec_text}\n\n---\n\n{task_text}{format_hint}"
        else:
            user_msg = f"{task_text}{format_hint}"
    else:
        raise ValueError(f"Unsupported benchmark mode: {mode!r}")

    messages = [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]
    return messages, user_msg


def _enter_obs_run(
    task: TaskSpec,
    *,
    llm_cfg: LLMConfig,
    cfg: VariantConfig | None,
    seed: int | None,
    mode: str,
    trial: int,
    include_spec: bool,
    run_id: str,
    condition: str | None,
) -> Any:
    """Start an optional agent_obs run for one benchmark trial; fail-safe if absent or disabled."""
    if agent_obs is None:
        return None
    try:
        default_db = Path(__file__).resolve().parent.parent / "runs" / "agent_obs.db"
        if any(k in os.environ for k in ("OBS_DB_PATH", "OBS_ENABLED", "OBS_STORE_CONTENT", "OBS_HMAC_KEY_PATH")):
            agent_obs.configure_from_env()
            if not os.getenv("OBS_DB_PATH"):
                agent_obs.configure(db_path=default_db)
        elif agent_obs.get_config().db_path == Path("agent_obs.db"):
            agent_obs.configure(db_path=default_db)
        resolved_cond = condition or (
            f"{cfg.difficulty}_{'spec' if include_spec else 'nospec'}"
            if (mode == "invented" and cfg is not None)
            else mode
        )
        return agent_obs.start_run(
            source="invented-lang-bench",
            run_type="benchmark_trial",
            name=task.task_id,
            model=llm_cfg.model,
            base_url=llm_cfg.base_url,
            tags={
                "bench_run_id": run_id,
                "condition": resolved_cond,
                "mode": mode,
                "task_id": task.task_id,
                "task_type": task.task_type,
                "task_difficulty": task.difficulty,
                "variant_difficulty": cfg.difficulty if cfg is not None else None,
                "seed": seed,
                "trial": trial,
                "include_spec": include_spec,
            },
        ).__enter__()
    except Exception:
        return None


def _finish_obs_trial(
    obs_run: Any,
    *,
    status: str,
    passed: bool,
    label: str,
    detail: str = "",
    passed_cases: int = 0,
    total_cases: int = 0,
) -> None:
    if obs_run is None:
        return
    try:
        err = None if passed else (f"{label}: {detail}".strip(": ") if (label or detail) else "failed")
        obs_run.set_status(status, error=err)
        obs_run.score("eval_pass", 1.0 if passed else 0.0, label=label, comment=detail[:300] if detail else None)
        if total_cases > 0:
            obs_run.score(
                "cases_ratio",
                round(passed_cases / total_cases, 6),
                label=f"{passed_cases}/{total_cases}",
            )
    finally:
        obs_run.__exit__(None, None, None)


def run_trial(
    task: TaskSpec,
    *,
    llm_cfg: LLMConfig,
    cfg: VariantConfig | None,
    seed: int | None,
    mode: str = "invented",
    trial: int = 0,
    temperature: float = 0.6,
    llm_seed: int | None = None,
    include_spec: bool = True,
    step_limit: int = 10_000,
    eval_timeout_sec: float = 1.0,
    use_cache: bool = True,
    run_id: str = "",
    condition: str | None = None,
    client: httpx.Client | None = None,
    python_approver: Callable[[str, TaskSpec], bool] | None = None,
    allow_unapproved_python: bool = False,
) -> dict[str, Any]:
    """Execute one model call + evaluation trial and return one complete JSONL-serializable log record."""
    if mode == "invented" and not include_spec:
        # Phase 5 uses include_spec=False as a control; in Phase 4 include_spec defaults to True.
        pass

    messages, user_prompt = build_prompt_messages(task, cfg, mode=mode, include_spec=include_spec)
    variant_dict = asdict(cfg) if cfg is not None else None
    base_record: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "run_id": run_id,
        "mode": mode,
        "task_id": task.task_id,
        "task_type": task.task_type,
        "task_difficulty": task.difficulty,
        "trial": trial,
        "model": llm_cfg.model,
        "base_url": llm_cfg.base_url,
        "temperature": temperature,
        "max_tokens": llm_cfg.max_tokens,
        "seed": seed,
        "variant_difficulty": cfg.difficulty if cfg is not None else None,
        "llm_seed": llm_seed,
        "include_spec": include_spec,
        "variant": variant_dict,
        "prompt": user_prompt,
        "prompt_messages": messages,
    }

    obs_run = _enter_obs_run(
        task,
        llm_cfg=llm_cfg,
        cfg=cfg,
        seed=seed,
        mode=mode,
        trial=trial,
        include_spec=include_spec,
        run_id=run_id,
        condition=condition,
    )
    if obs_run_id := getattr(obs_run, "run_id", ""):
        base_record["obs_run_id"] = obs_run_id

    obs_closed = False
    try:
        try:
            llm_cm = (
                obs_run.step(
                    "llm",
                    "chat.completions",
                    model=llm_cfg.model,
                    input=messages,
                    meta={"temperature": temperature, "max_tokens": llm_cfg.max_tokens},
                )
                if obs_run is not None
                else nullcontext()
            )
            with llm_cm as llm_st:
                resp = chat_completion(
                    llm_cfg,
                    messages,
                    temperature=temperature,
                    trial=trial,
                    llm_seed=llm_seed,
                    use_cache=use_cache,
                    client=client,
                )
                if llm_st is not None:
                    usage = resp.usage or {}
                    if any(k in usage for k in ("prompt_tokens", "completion_tokens", "total_tokens")):
                        llm_st.set_tokens(
                            prompt=usage.get("prompt_tokens"),
                            completion=usage.get("completion_tokens"),
                            total=usage.get("total_tokens"),
                            source="api",
                        )
                    llm_st.set_cache_hit(bool(resp.cache_hit))
                    llm_st.set_meta({"finish_reason": resp.finish_reason, "cache_hit": bool(resp.cache_hit)})
                    llm_st.set_output(resp.content)
        except LLMClientError as exc:
            _finish_obs_trial(
                obs_run,
                status="error",
                passed=False,
                label="api_error",
                detail=str(exc),
                passed_cases=0,
                total_cases=len(task.test_cases),
            )
            obs_closed = True
            return {
                **base_record,
                "raw_reply": "",
                "finish_reason": None,
                "extracted_code": None,
                "passed": False,
                "passed_cases": 0,
                "total_cases": len(task.test_cases),
                "error_type": "api_error",
                "detail": str(exc),
                "extra_stdout": "",
                "max_steps": 0,
                "total_steps": 0,
                "usage": {},
                "cache_hit": False,
                "llm_elapsed_sec": 0.0,
                "eval_elapsed_sec": 0.0,
            }

        extracted = extract_code_block(resp.content, mode=mode)
        t_eval = time.monotonic()
        eval_cm = (
            obs_run.step(
                "eval",
                "evaluate_solution",
                input=extracted or "",
                meta={"mode": mode, "includes_approval_wait": mode == "python"},
            )
            if obs_run is not None
            else nullcontext()
        )
        with eval_cm as eval_st:
            if extracted is None:
                detail = "no fenced code block found in reply"
                if resp.finish_reason == "length":
                    detail = "reply cut off at max_tokens before closing code fence"
                eval_res = TaskEvalResult(False, 0, len(task.test_cases), "no_code_found", detail, 0, 0, "")
            elif mode == "invented":
                assert cfg is not None
                eval_res = evaluate_solution(
                    extracted,
                    task,
                    cfg,
                    step_limit=step_limit,
                    timeout_sec=eval_timeout_sec,
                )
            else:
                eval_res = evaluate_python_solution(
                    extracted,
                    task,
                    timeout_sec=eval_timeout_sec,
                    approver=python_approver,
                    allow_unapproved=allow_unapproved_python,
                )
            if eval_st is not None:
                eval_st.set_output(
                    {
                        "passed": eval_res.passed,
                        "passed_cases": eval_res.passed_cases,
                        "total_cases": eval_res.total_cases,
                        "error_type": eval_res.error_type,
                        "detail": eval_res.detail,
                    }
                )
                eval_st.set_meta({"max_steps": eval_res.max_steps, "total_steps": eval_res.total_steps})
                if not eval_res.passed:
                    st_name = (
                        "timeout"
                        if eval_res.error_type == "timeout"
                        else ("denied" if eval_res.error_type == "approval_denied" else "error")
                    )
                    eval_st.set_status(st_name, error=f"{eval_res.error_type}: {eval_res.detail}".strip(": "))
        eval_elapsed = time.monotonic() - t_eval

        run_status = (
            "completed"
            if eval_res.passed
            else ("timeout" if eval_res.error_type == "timeout" else "failed")
        )
        _finish_obs_trial(
            obs_run,
            status=run_status,
            passed=eval_res.passed,
            label=eval_res.error_type,
            detail=eval_res.detail,
            passed_cases=eval_res.passed_cases,
            total_cases=eval_res.total_cases,
        )
        obs_closed = True

        return {
            **base_record,
            "raw_reply": resp.content,
            "finish_reason": resp.finish_reason,
            "extracted_code": extracted,
            "passed": eval_res.passed,
            "passed_cases": eval_res.passed_cases,
            "total_cases": eval_res.total_cases,
            "error_type": eval_res.error_type,
            "detail": eval_res.detail,
            "extra_stdout": eval_res.extra_stdout,
            "max_steps": eval_res.max_steps,
            "total_steps": eval_res.total_steps,
            "usage": resp.usage,
            "cache_hit": resp.cache_hit,
            "llm_elapsed_sec": round(resp.elapsed_sec, 4),
            "eval_elapsed_sec": round(eval_elapsed, 4),
        }
    except BaseException:
        if obs_run is not None and not obs_closed:
            obs_run.__exit__(*sys.exc_info())
        raise


def run_benchmark(
    tasks: Sequence[TaskSpec] = TASKS,
    *,
    llm_cfg: LLMConfig,
    cfg: VariantConfig | None,
    seed: int | None,
    mode: str = "invented",
    trials: int = 3,
    temperature: float = 0.6,
    llm_seed: int | None = None,
    include_spec: bool = True,
    step_limit: int = 10_000,
    eval_timeout_sec: float = 1.0,
    use_cache: bool = True,
    condition: str | None = None,
    log_path: Path | str | None = None,
    client: httpx.Client | None = None,
    python_approver: Callable[[str, TaskSpec], bool] | None = None,
    allow_unapproved_python: bool = False,
    progress_fn: Callable[[dict[str, Any]], None] | None = None,
) -> list[dict[str, Any]]:
    """Run multiple trials per task, writing each record immediately to log_path if provided."""
    if trials <= 0:
        raise ValueError(f"trials must be >= 1, got {trials}")
    if mode == "invented" and cfg is None:
        raise ValueError("cfg is required for mode='invented'")

    run_id = uuid.uuid4().hex[:12]
    records: list[dict[str, Any]] = []
    log_file = None
    if log_path is not None:
        lp = Path(log_path)
        lp.parent.mkdir(parents=True, exist_ok=True)
        log_file = lp.open("a", encoding="utf-8")

    try:
        for task in tasks:
            for trial in range(trials):
                rec = run_trial(
                    task,
                    llm_cfg=llm_cfg,
                    cfg=cfg,
                    seed=seed,
                    mode=mode,
                    trial=trial,
                    temperature=temperature,
                    llm_seed=llm_seed,
                    include_spec=include_spec,
                    step_limit=step_limit,
                    eval_timeout_sec=eval_timeout_sec,
                    use_cache=use_cache,
                    run_id=run_id,
                    condition=condition,
                    client=client,
                    python_approver=python_approver,
                    allow_unapproved_python=allow_unapproved_python,
                )
                records.append(rec)
                if log_file is not None:
                    log_file.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    log_file.flush()
                if progress_fn is not None:
                    progress_fn(rec)
    finally:
        if log_file is not None:
            log_file.close()

    return records


def summarize_records(records: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate pass/trial counts by task, task_type, difficulty, and error_type."""
    by_task: dict[str, dict[str, Any]] = {}
    by_type: dict[str, dict[str, int]] = defaultdict(lambda: {"passed": 0, "total": 0})
    by_diff: dict[str, dict[str, int]] = defaultdict(lambda: {"passed": 0, "total": 0})
    errors: Counter[str] = Counter()

    for rec in records:
        tid = rec["task_id"]
        ttype = rec["task_type"]
        tdiff = rec["task_difficulty"]
        passed = bool(rec["passed"])
        err = rec["error_type"]

        entry = by_task.setdefault(
            tid,
            {
                "task_id": tid,
                "task_type": ttype,
                "task_difficulty": tdiff,
                "passed": 0,
                "total": 0,
                "errors": Counter(),
            },
        )
        entry["total"] += 1
        by_type[ttype]["total"] += 1
        by_diff[tdiff]["total"] += 1
        if passed:
            entry["passed"] += 1
            by_type[ttype]["passed"] += 1
            by_diff[tdiff]["passed"] += 1
        entry["errors"][err] += 1
        errors[err] += 1

    for entry in by_task.values():
        entry["errors"] = dict(entry["errors"])

    total_passed = sum(1 for r in records if r["passed"])
    total_trials = len(records)
    tasks_any_pass = sum(1 for e in by_task.values() if e["passed"] > 0)
    tasks_all_pass = sum(1 for e in by_task.values() if e["passed"] == e["total"] and e["total"] > 0)

    return {
        "total_passed": total_passed,
        "total_trials": total_trials,
        "tasks_count": len(by_task),
        "tasks_any_pass": tasks_any_pass,
        "tasks_all_pass": tasks_all_pass,
        "by_task": list(by_task.values()),
        "by_type": dict(by_type),
        "by_difficulty": dict(by_diff),
        "errors": dict(errors),
    }


def format_summary_table(records: Sequence[dict[str, Any]]) -> str:
    """Format multi-trial counts and error breakdown as plain text."""
    s = summarize_records(records)
    lines = [
        f"Trials passed: {s['total_passed']}/{s['total_trials']} | "
        f"Tasks >=1 pass: {s['tasks_any_pass']}/{s['tasks_count']} | "
        f"Tasks all pass: {s['tasks_all_pass']}/{s['tasks_count']}",
        "",
        "Task                      Type       Diff    Pass/Trials  Errors",
        "------------------------  ---------  ------  -----------  ------------------------------",
    ]
    for e in s["by_task"]:
        err_str = ", ".join(f"{k}={v}" for k, v in sorted(e["errors"].items()) if k != "passed") or "-"
        lines.append(
            f"{e['task_id']:<24}  {e['task_type']:<9}  {e['task_difficulty']:<6}  "
            f"{e['passed']}/{e['total']:<9}  {err_str}"
        )
    lines.append("")
    lines.append(
        "By type: "
        + ", ".join(f"{k}={v['passed']}/{v['total']}" for k, v in sorted(s["by_type"].items()))
    )
    lines.append(
        "By difficulty: "
        + ", ".join(f"{k}={v['passed']}/{v['total']}" for k, v in sorted(s["by_difficulty"].items()))
    )
    lines.append("Outcome counts: " + ", ".join(f"{k}={v}" for k, v in sorted(s["errors"].items())))
    return "\n".join(lines)
