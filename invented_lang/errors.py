"""Explicit syntax, runtime, step-limit, and timeout error types."""


class SpecLangError(Exception):
    """Base error with category label and optional 1-based source location."""

    kind = "error"

    def __init__(
        self,
        message: str,
        line: int | None = None,
        col: int | None = None,
        *,
        steps: int | None = None,
    ) -> None:
        self.message = message
        self.line = line
        self.col = col
        self.steps = steps
        loc = f"line {line}" + (f", col {col}" if col is not None else "") if line is not None else ""
        super().__init__(f"{loc}: {message}" if loc else message)


class LangSyntaxError(SpecLangError):
    """Raised during tokenization or parsing."""

    kind = "syntax_error"


class LangRuntimeError(SpecLangError):
    """Raised on dynamic type errors, bounds errors, undefined names, etc."""

    kind = "runtime_error"


class StepLimitError(LangRuntimeError):
    """Raised when evaluation exceeds the per-run step budget."""

    kind = "step_limit"


class LangTimeoutError(LangRuntimeError):
    """Raised when evaluation exceeds the wall-clock timeout."""

    kind = "timeout"
