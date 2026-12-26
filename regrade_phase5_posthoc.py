"""Post-hoc lenient re-grader for saved Phase 5 invented-language logs (0 LLM calls, logs untouched)."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

from invented_lang.task_catalog import TASKS_BY_ID
from invented_lang.tasks import evaluate_solution
from invented_lang.variant import VariantConfig

INVENTED_CONDITIONS: tuple[str, ...] = ("easy_spec", "hard_spec", "easy_nospec", "hard_nospec")
_FENCED_BLOCK_RE = re.compile(r"```([^\r\n`]*)\r?\n(.*?)```", re.DOTALL)
_INLINE_FENCE_RE = re.compile(r"```([^\n`]+)```")
_NON_CODE_LANGS = frozenset({"output", "expected", "console"})


def _header_is_code(header: str) -> bool:
    """Return True if a markdown opening-fence info string looks like code rather than a language tag."""
    hs = header.strip()
    if not hs:
        return False
    return " " in hs or "\t" in hs or any(ch in hs for ch in ("(", ")", "{", "}", ":", ";", "[", "]"))


def lenient_extract_code_block(raw_reply: str) -> str | None:
    """Post-hoc extractor: keep code on opening fence line and treat fence-free replies as code."""
    candidates: list[tuple[str, str]] = []
    for raw_lang, raw_body in _FENCED_BLOCK_RE.findall(raw_reply):
        lang = raw_lang.strip().lower()
        body = raw_body.strip("\r\n")
        if _header_is_code(raw_lang):
            combined = (raw_lang.strip() + "\n" + body).strip("\r\n")
            if combined.strip():
                candidates.append(("", combined))
        elif body.strip():
            candidates.append((lang, body))

    if candidates:
        code_blocks = [body for lang, body in candidates if lang not in _NON_CODE_LANGS]
        return code_blocks[-1] if code_blocks else candidates[-1][1]

    inline_matches = [m.strip() for m in _INLINE_FENCE_RE.findall(raw_reply) if m.strip()]
    if inline_matches:
        return inline_matches[-1]

    if "```" not in raw_reply and raw_reply.strip():
        return raw_reply.strip("\r\n")

    return None


def _regrade_record_lenient(rec: Mapping[str, Any], *, step_limit: int, timeout_sec: float) -> dict[str, Any]:
    task = TASKS_BY_ID[rec["task_id"]]
    cfg = VariantConfig(**rec["variant"])
    code = lenient_extract_code_block(str(rec.get("raw_reply") or ""))
    if code is None:
        return {
            "task_id": task.task_id,
            "task_type": rec["task_type"],
            "seed": rec["seed"],
            "run_id": rec.get("run_id"),
            "passed": False,
            "error_type": "no_code_found",
            "detail": "no code found (unclosed fence or empty)",
            "changed_from_frozen": False,
        }
    ev = evaluate_solution(code, task, cfg, step_limit=step_limit, timeout_sec=timeout_sec)
    return {
        "task_id": task.task_id,
        "task_type": rec["task_type"],
        "seed": rec["seed"],
        "run_id": rec.get("run_id"),
        "passed": ev.passed,
        "error_type": ev.error_type,
        "detail": ev.detail,
        "changed_from_frozen": code != rec.get("extracted_code"),
    }


def _rate_str(passed: int, total: int) -> str:
    if total == 0:
        return "N/A"
    return f"{passed}/{total} ({100.0 * passed / total:.1f}%)"


def format_posthoc_report(
    frozen_by_cond: Mapping[str, Sequence[Mapping[str, Any]]],
    lenient_by_cond: Mapping[str, Sequence[Mapping[str, Any]]],
) -> str:
    """Format side-by-side pooled frozen vs post-hoc lenient scores for Write, Fix, Translate, and Overall."""
    lines = [
        "=== Post-Hoc Lenient Re-Grade vs Frozen Grader (Pooled Over Both Runs) ===",
        "NOTE: Post-hoc exploratory analysis only. Frozen logs and frozen grader (bench-freeze-v1) are unchanged.",
        "Lenient rules: (1) fence-free reply -> treat entire reply as code; (2) code on opening fence line -> keep line.",
        "",
        "Condition     Type       Frozen           Post-Hoc Lenient   Delta",
        "------------  ---------  ---------------  -----------------  ------",
    ]

    all_frozen: list[Mapping[str, Any]] = []
    all_lenient: list[Mapping[str, Any]] = []

    for cond in INVENTED_CONDITIONS:
        f_recs = list(frozen_by_cond.get(cond, ()))
        l_recs = list(lenient_by_cond.get(cond, ()))
        all_frozen.extend(f_recs)
        all_lenient.extend(l_recs)

        for label, tfilter in (("Write", "write"), ("Fix", "fix"), ("Translate", "translate"), ("Overall", None)):
            fs = [r for r in f_recs if tfilter is None or r["task_type"] == tfilter]
            ls = [r for r in l_recs if tfilter is None or r["task_type"] == tfilter]
            fp = sum(1 for r in fs if r.get("passed"))
            lp = sum(1 for r in ls if r.get("passed"))
            n = len(fs)
            dp = lp - fp
            sign = "+" if dp >= 0 else ""
            lines.append(
                f"{cond:<12}  {label:<9}  {_rate_str(fp, n):<15}  {_rate_str(lp, n):<17}  {sign}{dp}"
            )
        lines.append("-" * 70)

    for label, tfilter in (("Write", "write"), ("Fix", "fix"), ("Translate", "translate"), ("Overall", None)):
        fs = [r for r in all_frozen if tfilter is None or r["task_type"] == tfilter]
        ls = [r for r in all_lenient if tfilter is None or r["task_type"] == tfilter]
        fp = sum(1 for r in fs if r.get("passed"))
        lp = sum(1 for r in ls if r.get("passed"))
        n = len(fs)
        dp = lp - fp
        sign = "+" if dp >= 0 else ""
        lines.append(
            f"{'ALL_POOLED':<12}  {label:<9}  {_rate_str(fp, n):<15}  {_rate_str(lp, n):<17}  {sign}{dp}"
        )

    lines.extend(["", "--- Post-Hoc Error Breakdown Shift (Frozen -> Lenient) ---"])
    for cond in (*INVENTED_CONDITIONS, "ALL_POOLED"):
        f_recs = all_frozen if cond == "ALL_POOLED" else list(frozen_by_cond.get(cond, ()))
        l_recs = all_lenient if cond == "ALL_POOLED" else list(lenient_by_cond.get(cond, ()))
        f_err = Counter(str(r["error_type"]) for r in f_recs)
        l_err = Counter(str(r["error_type"]) for r in l_recs)
        changed_n = sum(1 for r in l_recs if r["changed_from_frozen"])
        gained = [
            f"{r['task_id']}(seed={r['seed']},run={r['run_id']},was={fr['error_type']},ext_changed={r['changed_from_frozen']})"
            for fr, r in zip(f_recs, l_recs)
            if not fr.get("passed") and r.get("passed")
        ]
        gained_ext = sum(
            1 for fr, r in zip(f_recs, l_recs) if not fr.get("passed") and r.get("passed") and r["changed_from_frozen"]
        )
        gained_same = len(gained) - gained_ext
        lost = [
            f"{r['task_id']}(seed={r['seed']},run={r['run_id']},now={r['error_type']})"
            for fr, r in zip(f_recs, l_recs)
            if fr.get("passed") and not r.get("passed")
        ]
        lines.append(
            f"{cond}: extracted_changed={changed_n}/{len(l_recs)} | gained={len(gained)} "
            f"(from_extractor={gained_ext}, unchanged_code_recheck={gained_same}) | lost={len(lost)}"
        )
        lines.append(f"  frozen : {dict(sorted(f_err.items()))}")
        lines.append(f"  lenient: {dict(sorted(l_err.items()))}")
        if gained:
            lines.append(f"  newly_passed: {', '.join(gained)}")
        if lost:
            lines.append(f"  newly_failed: {', '.join(lost)}")

    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Post-hoc lenient re-grade of Phase 5 invented logs.")
    p.add_argument("--logs-dir", default="runs/phase5", help="Directory containing Phase 5 JSONL logs.")
    p.add_argument("--step-limit", type=int, default=10_000)
    p.add_argument("--eval-timeout", type=float, default=1.0)
    args = p.parse_args(argv)

    base = Path(args.logs_dir)
    frozen_by_cond: dict[str, list[dict[str, Any]]] = {}
    lenient_by_cond: dict[str, list[dict[str, Any]]] = {}

    for cond in INVENTED_CONDITIONS:
        path = base / f"{cond}.jsonl"
        if not path.exists():
            continue
        raw_recs = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        frozen_by_cond[cond] = raw_recs
        lenient_by_cond[cond] = [
            _regrade_record_lenient(r, step_limit=args.step_limit, timeout_sec=args.eval_timeout)
            for r in raw_recs
        ]

    print(format_posthoc_report(frozen_by_cond, lenient_by_cond))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
