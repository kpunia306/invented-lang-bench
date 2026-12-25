"""Invented programming language tokenizer, parser, and AST interpreter."""

from .ast_nodes import collect_identifiers
from .errors import LangRuntimeError, LangSyntaxError, LangTimeoutError, SpecLangError, StepLimitError
from .interpreter import Interpreter, RunResult, canonical_eq, format_val, is_truthy, run_source
from .lexer import tokenize
from .parser import parse
from .renderer import render_ast, render_base_source, render_spec
from .task_catalog import FIX_TASKS, TASKS, TASKS_BY_ID, TRANSLATE_TASKS, WRITE_TASKS
from .tasks import (
    HiddenTest,
    TaskEvalResult,
    TaskSpec,
    collect_all_task_identifiers,
    collect_task_identifiers,
    evaluate_solution,
    render_task_prompt,
)
from .variant import BASE_VARIANT, HARD_MANUAL_01, VariantConfig
from .variant_gen import TASK_RESERVED_NAMES, generate_variant

__all__ = [
    "BASE_VARIANT",
    "FIX_TASKS",
    "HARD_MANUAL_01",
    "HiddenTest",
    "Interpreter",
    "LangRuntimeError",
    "LangSyntaxError",
    "LangTimeoutError",
    "RunResult",
    "SpecLangError",
    "StepLimitError",
    "TASK_RESERVED_NAMES",
    "TASKS",
    "TASKS_BY_ID",
    "TRANSLATE_TASKS",
    "TaskEvalResult",
    "TaskSpec",
    "VariantConfig",
    "WRITE_TASKS",
    "canonical_eq",
    "collect_all_task_identifiers",
    "collect_identifiers",
    "collect_task_identifiers",
    "evaluate_solution",
    "format_val",
    "generate_variant",
    "is_truthy",
    "parse",
    "render_ast",
    "render_base_source",
    "render_spec",
    "render_task_prompt",
    "run_source",
    "tokenize",
]
