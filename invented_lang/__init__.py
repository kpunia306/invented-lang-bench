"""Invented programming language tokenizer, parser, and AST interpreter."""

from .ast_nodes import collect_identifiers
from .errors import LangRuntimeError, LangSyntaxError, LangTimeoutError, SpecLangError, StepLimitError
from .grader import build_prompt_messages, extract_code_block, format_summary_table, run_benchmark, run_trial, summarize_records
from .interpreter import Interpreter, RunResult, canonical_eq, format_val, is_truthy, run_source
from .lexer import tokenize
from .llm_client import LLMClientError, LLMConfig, LLMResponse, block_if_remote, chat_completion, load_llm_config
from .parser import parse
from .python_baseline import PYTHON_BASELINES, InteractivePythonApprover, PythonBaselineSpec, evaluate_python_solution, render_python_prompt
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
    "InteractivePythonApprover",
    "Interpreter",
    "LLMClientError",
    "LLMConfig",
    "LLMResponse",
    "PYTHON_BASELINES",
    "PythonBaselineSpec",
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
    "block_if_remote",
    "build_prompt_messages",
    "canonical_eq",
    "chat_completion",
    "collect_all_task_identifiers",
    "collect_identifiers",
    "collect_task_identifiers",
    "evaluate_python_solution",
    "evaluate_solution",
    "extract_code_block",
    "format_summary_table",
    "format_val",
    "generate_variant",
    "is_truthy",
    "load_llm_config",
    "parse",
    "render_ast",
    "render_base_source",
    "render_python_prompt",
    "render_spec",
    "render_task_prompt",
    "run_benchmark",
    "run_source",
    "run_trial",
    "summarize_records",
    "tokenize",
]
