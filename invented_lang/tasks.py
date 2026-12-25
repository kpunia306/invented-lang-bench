"""Phase 3 benchmark task schemas, prompt rendering, identifier extraction, and grading."""

import ast
from dataclasses import dataclass
from typing import Any, Sequence

from .ast_nodes import collect_identifiers
from .errors import LangRuntimeError, LangSyntaxError, LangTimeoutError, SpecLangError, StepLimitError
from .interpreter import canonical_eq, format_val, run_source
from .lexer import tokenize
from .parser import parse
from .renderer import render_base_source
from .variant import BASE_VARIANT, VariantConfig

_PY_BUILTIN_NAMES = frozenset(
    {
        "bool",
        "int",
        "str",
        "list",
        "range",
        "len",
        "append",
        "True",
        "False",
        "None",
    }
)


@dataclass(frozen=True)
class HiddenTest:
    """Single hidden test case for a benchmark task."""

    stdin_lines: tuple[str, ...] = ()
    call_args: tuple[Any, ...] = ()
    expected_stdout: str = ""
    expected_return: Any = None


@dataclass(frozen=True)
class TaskSpec:
    """Benchmark task definition in Base reference syntax plus hidden tests."""

    task_id: str
    task_type: str  # "write" | "fix" | "translate"
    difficulty: str  # "easy" | "medium" | "hard"
    title: str
    prompt_template: str
    entry_fn: str | None
    reference_base_source: str
    test_cases: tuple[HiddenTest, ...]
    buggy_base_source: str | None = None
    python_source: str | None = None


@dataclass(frozen=True)
class TaskEvalResult:
    """Outcome of running a candidate solution against a task's hidden tests."""

    passed: bool
    passed_cases: int
    total_cases: int
    error_type: str  # "passed" | "no_code_found" | "syntax_error" | "runtime_error" | "timeout" | "step_limit" | "wrong_output" | "approval_denied"
    detail: str
    max_steps: int
    total_steps: int
    extra_stdout: str = ""


def render_task_prompt(task: TaskSpec, cfg: VariantConfig) -> str:
    """Render task prompt placeholders (and Fix starter code) for variant cfg."""
    replacements = {
        "kw_var": cfg.kw_var,
        "kw_fn": cfg.kw_fn,
        "kw_return": cfg.kw_return,
        "kw_if": cfg.kw_if,
        "kw_else": cfg.kw_else,
        "kw_while": cfg.kw_while,
        "kw_print": cfg.kw_print,
        "kw_true": cfg.kw_true,
        "kw_false": cfg.kw_false,
        "op_and": cfg.op_and,
        "op_or": cfg.op_or,
        "op_not": cfg.op_not,
        "op_eq": cfg.op_eq,
        "op_ne": cfg.op_ne,
        "op_div": cfg.op_div,
        "op_mod": cfg.op_mod,
        "fn_len": cfg.fn_len,
        "fn_push": cfg.fn_push,
        "fn_slice": cfg.fn_slice,
        "fn_str": cfg.fn_str,
        "fn_int": cfg.fn_int,
        "fn_read_line": cfg.fn_read_line,
        "fn_read_int": cfg.fn_read_int,
    }
    if task.buggy_base_source is not None:
        replacements["buggy_code"] = render_base_source(task.buggy_base_source, cfg).rstrip("\n")
    text = task.prompt_template
    for key, val in replacements.items():
        text = text.replace("{{" + key + "}}", val)
    if "{{" in text or "}}" in text:
        raise ValueError(f"Unresolved placeholder in task {task.task_id}")
    return text


def _format_extra_stdout(entries: list[tuple[int, str]]) -> str:
    if not entries:
        return ""
    texts = [s for _, s in entries]
    if len(set(texts)) == 1:
        return texts[0]
    parts: list[str] = []
    for idx, s in entries:
        tail = "" if s.endswith("\n") else "\n"
        parts.append(f"[case {idx}] {s}{tail}")
    return "".join(parts)


def evaluate_solution(
    source: str,
    task: TaskSpec,
    cfg: VariantConfig,
    *,
    step_limit: int = 10_000,
    timeout_sec: float = 1.0,
) -> TaskEvalResult:
    """Execute candidate source against all hidden tests using canonical_eq."""
    total_cases = len(task.test_cases)
    try:
        parse(tokenize(source, cfg), cfg)
    except LangSyntaxError as exc:
        return TaskEvalResult(False, 0, total_cases, "syntax_error", str(exc), 0, 0)
    except SpecLangError as exc:
        return TaskEvalResult(False, 0, total_cases, "runtime_error", str(exc), 0, 0)

    passed_cases = 0
    max_steps = 0
    total_steps = 0
    extra_entries: list[tuple[int, str]] = []

    for idx, tc in enumerate(task.test_cases):
        try:
            res = run_source(
                source,
                cfg,
                stdin_lines=tc.stdin_lines,
                entry_fn=task.entry_fn,
                call_args=tc.call_args,
                step_limit=step_limit,
                timeout_sec=timeout_sec,
            )
            max_steps = max(max_steps, res.steps)
            total_steps += res.steps
            if task.entry_fn is None:
                stdout_ok = res.stdout == tc.expected_stdout
                return_ok = True
            else:
                if res.stdout:
                    extra_entries.append((idx, res.stdout))
                stdout_ok = True
                return_ok = canonical_eq(res.return_value, tc.expected_return)
        except LangSyntaxError as exc:
            return TaskEvalResult(
                False, passed_cases, total_cases, "syntax_error", f"case {idx}: {exc}", max_steps, total_steps, _format_extra_stdout(extra_entries)
            )
        except LangTimeoutError as exc:
            err_steps = exc.steps if exc.steps is not None else 0
            max_steps = max(max_steps, err_steps)
            total_steps += err_steps
            return TaskEvalResult(
                False, passed_cases, total_cases, "timeout", f"case {idx}: {exc}", max_steps, total_steps, _format_extra_stdout(extra_entries)
            )
        except StepLimitError as exc:
            err_steps = exc.steps if exc.steps is not None else step_limit
            max_steps = max(max_steps, err_steps)
            total_steps += err_steps
            return TaskEvalResult(
                False, passed_cases, total_cases, "step_limit", f"case {idx}: {exc}", max_steps, total_steps, _format_extra_stdout(extra_entries)
            )
        except (LangRuntimeError, SpecLangError) as exc:
            err_steps = exc.steps if exc.steps is not None else 0
            max_steps = max(max_steps, err_steps)
            total_steps += err_steps
            return TaskEvalResult(
                False, passed_cases, total_cases, "runtime_error", f"case {idx}: {exc}", max_steps, total_steps, _format_extra_stdout(extra_entries)
            )

        if not stdout_ok or not return_ok:
            if not stdout_ok:
                detail = f"case {idx}: expected stdout {tc.expected_stdout!r}, got {res.stdout!r}"
            else:
                try:
                    got_s = format_val(res.return_value)
                except SpecLangError:
                    got_s = "<unformattable>"
                exp_s = format_val(tc.expected_return)
                detail = f"case {idx}: expected return {exp_s}, got {got_s}"
            return TaskEvalResult(
                False, passed_cases, total_cases, "wrong_output", detail, max_steps, total_steps, _format_extra_stdout(extra_entries)
            )

        passed_cases += 1

    return TaskEvalResult(True, passed_cases, total_cases, "passed", "ok", max_steps, total_steps, _format_extra_stdout(extra_entries))


def collect_task_identifiers(task: TaskSpec) -> set[str]:
    """Return all user identifiers referenced in a task's ASTs, signature, and Python source."""
    names: set[str] = set()
    ref_ast = parse(tokenize(task.reference_base_source, BASE_VARIANT), BASE_VARIANT)
    names.update(collect_identifiers(ref_ast) - BASE_VARIANT.builtin_names())

    if task.buggy_base_source is not None:
        buggy_ast = parse(tokenize(task.buggy_base_source, BASE_VARIANT), BASE_VARIANT)
        names.update(collect_identifiers(buggy_ast) - BASE_VARIANT.builtin_names())

    if task.entry_fn is not None:
        names.add(task.entry_fn)

    if task.python_source is not None:
        tree = ast.parse(task.python_source)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                names.add(node.name)
            elif isinstance(node, ast.arg):
                names.add(node.arg)
            elif isinstance(node, ast.Name) and node.id not in _PY_BUILTIN_NAMES:
                names.add(node.id)
    return names


def collect_all_task_identifiers(tasks: Sequence[TaskSpec]) -> set[str]:
    """Collect the combined identifier set across all tasks together."""
    all_names: set[str] = set()
    for task in tasks:
        all_names.update(collect_task_identifiers(task))
    return all_names
