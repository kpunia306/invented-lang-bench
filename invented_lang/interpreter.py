"""Bounded AST evaluator for the invented language (pure stdlib, no exec/eval)."""

import re
import time
from dataclasses import dataclass
from typing import Any, Sequence

from .ast_nodes import (
    AssignStmt,
    BinaryExpr,
    CallExpr,
    Expr,
    ExprStmt,
    FnDef,
    IfStmt,
    ListLiteral,
    Literal,
    Program,
    ReturnStmt,
    Stmt,
    UnaryExpr,
    VarExpr,
    WhileStmt,
    IndexExpr,
)
from .errors import LangRuntimeError, LangTimeoutError, StepLimitError
from .lexer import tokenize
from .parser import parse
from .variant import VariantConfig

MAX_COLLECTION_SIZE = 10_000
MAX_OUTPUT_CHARS = 64_000
_INT_RE = re.compile(r"^\s*[+-]?[0-9]+\s*$")


def _escape_str(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )


def format_val(value: Any, in_list: bool = False, _active: frozenset[int] = frozenset()) -> str:
    """Format a runtime value canonically (identical across all variants)."""
    if value is None:
        return "null"
    if type(value) is bool:
        return "true" if value else "false"
    if type(value) is int:
        return str(value)
    if type(value) is str:
        return f'"{_escape_str(value)}"' if in_list else value
    if type(value) is list:
        vid = id(value)
        if vid in _active:
            raise LangRuntimeError("cannot format cyclic list")
        if len(_active) >= 200:
            raise LangRuntimeError("list nesting depth exceeded")
        nxt = _active | {vid}
        return "[" + ", ".join(format_val(item, in_list=True, _active=nxt) for item in value) + "]"
    raise LangRuntimeError(f"unsupported runtime value type: {type(value).__name__}")


def is_truthy(value: Any) -> bool:
    """Return language truthiness (false, 0, '', [], null are falsy)."""
    return value not in (False, 0, "", [], None)


def canonical_eq(left: Any, right: Any, _active: frozenset[tuple[int, int]] = frozenset()) -> bool:
    """Strict same-type equality (e.g. 1 != true, '1' != 1)."""
    if type(left) is not type(right):
        return False
    if type(left) is list:
        pair = (id(left), id(right))
        if pair in _active:
            raise LangRuntimeError("cannot compare cyclic lists")
        if len(_active) >= 200:
            raise LangRuntimeError("list nesting depth exceeded")
        nxt = _active | {pair}
        return len(left) == len(right) and all(canonical_eq(a, b, nxt) for a, b in zip(left, right))
    return left == right


class _ReturnSignal(Exception):
    def __init__(self, value: Any) -> None:
        self.value = value


@dataclass(frozen=True)
class RunResult:
    """Execution outputs and resource usage from one interpreter run."""

    stdout: str
    return_value: Any
    steps: int
    elapsed_sec: float


class Interpreter:
    """Sandboxed AST evaluator with step limit, wall-clock timeout, and depth caps."""

    def __init__(
        self,
        cfg: VariantConfig,
        *,
        stdin_lines: Sequence[str] = (),
        step_limit: int = 10_000,
        timeout_sec: float = 1.0,
        max_call_depth: int = 200,
    ) -> None:
        self.cfg = cfg
        self.stdin_iter = iter(stdin_lines)
        self.step_limit = step_limit
        self.timeout_sec = timeout_sec
        self.max_call_depth = max_call_depth
        self.steps = 0
        self.depth = 0
        self.start_time = 0.0
        self.deadline = 0.0
        self.globals: dict[str, Any] = {}
        self.functions: dict[str, FnDef] = {}
        self.stdout_parts: list[str] = []
        self.stdout_chars = 0

    def _reset_timer(self) -> None:
        self.start_time = time.monotonic()
        self.deadline = self.start_time + self.timeout_sec

    def _tick(self, line: int) -> None:
        self.steps += 1
        if self.steps > self.step_limit:
            raise StepLimitError(f"step limit exceeded ({self.step_limit} steps)", line)
        if time.monotonic() > self.deadline:
            raise LangTimeoutError(f"execution timed out after {self.timeout_sec:.2f}s", line)

    def _emit_stdout(self, text: str, line: int) -> None:
        if self.stdout_chars + len(text) > MAX_OUTPUT_CHARS:
            raise LangRuntimeError(f"output exceeded {MAX_OUTPUT_CHARS} characters", line)
        self.stdout_parts.append(text)
        self.stdout_chars += len(text)

    def run(self, program: Program) -> RunResult:
        """Execute top-level statements and collect stdout."""
        self._reset_timer()
        for stmt in program.stmts:
            self._exec_stmt(stmt, local_env=None)
        return RunResult("".join(self.stdout_parts), None, self.steps, time.monotonic() - self.start_time)

    def call(self, fn_name: str, args: Sequence[Any] = ()) -> RunResult:
        """Invoke a defined function by name with given runtime arguments."""
        if fn_name not in self.functions:
            raise LangRuntimeError(f"undefined function {fn_name!r}")
        if self.start_time == 0.0:
            self._reset_timer()
        val = self._call_user_fn(self.functions[fn_name], list(args), line=self.functions[fn_name].line)
        return RunResult("".join(self.stdout_parts), val, self.steps, time.monotonic() - self.start_time)

    def _lookup(self, name: str, local_env: dict[str, Any] | None, line: int) -> Any:
        if local_env is not None and name in local_env:
            return local_env[name]
        if name in self.globals:
            return self.globals[name]
        raise LangRuntimeError(f"undefined variable {name!r}", line)

    def _exec_stmt(self, stmt: Stmt, local_env: dict[str, Any] | None) -> None:
        self._tick(stmt.line)
        if isinstance(stmt, FnDef):
            self.functions[stmt.name] = stmt
            return
        if isinstance(stmt, AssignStmt):
            val = self._eval_expr(stmt.value, local_env)
            if not stmt.indices:
                target_env = local_env if local_env is not None else self.globals
                target_env[stmt.name] = val
                return
            container = self._lookup(stmt.name, local_env, stmt.line)
            for idx_expr in stmt.indices[:-1]:
                idx = self._eval_index_int(idx_expr, local_env)
                if type(container) is not list:
                    raise LangRuntimeError(f"cannot index-assign non-list {type(container).__name__}", stmt.line)
                if idx < 0 or idx >= len(container):
                    raise LangRuntimeError(f"index {idx} out of bounds for length {len(container)}", stmt.line)
                container = container[idx]
            last_idx = self._eval_index_int(stmt.indices[-1], local_env)
            if type(container) is not list:
                raise LangRuntimeError(f"cannot mutate element of non-list {type(container).__name__}", stmt.line)
            if last_idx < 0 or last_idx >= len(container):
                raise LangRuntimeError(f"index {last_idx} out of bounds for length {len(container)}", stmt.line)
            container[last_idx] = val
            return
        if isinstance(stmt, IfStmt):
            branch = stmt.then_body if is_truthy(self._eval_expr(stmt.cond, local_env)) else stmt.else_body
            for inner in branch:
                self._exec_stmt(inner, local_env)
            return
        if isinstance(stmt, WhileStmt):
            while is_truthy(self._eval_expr(stmt.cond, local_env)):
                for inner in stmt.body:
                    self._exec_stmt(inner, local_env)
            return
        if isinstance(stmt, ReturnStmt):
            val = self._eval_expr(stmt.value, local_env) if stmt.value is not None else None
            raise _ReturnSignal(val)
        if isinstance(stmt, ExprStmt):
            self._eval_expr(stmt.expr, local_env)
            return
        raise LangRuntimeError(f"unknown statement type: {type(stmt).__name__}", stmt.line)

    def _eval_index_int(self, expr: Expr, local_env: dict[str, Any] | None) -> int:
        idx = self._eval_expr(expr, local_env)
        if type(idx) is not int:
            raise LangRuntimeError(f"list/string index must be int, got {type(idx).__name__}", expr.line)
        return idx

    def _eval_expr(self, expr: Expr, local_env: dict[str, Any] | None) -> Any:
        self._tick(expr.line)
        if isinstance(expr, Literal):
            return expr.value
        if isinstance(expr, ListLiteral):
            if len(expr.items) > MAX_COLLECTION_SIZE:
                raise LangRuntimeError(f"list literal exceeds {MAX_COLLECTION_SIZE} items", expr.line)
            return [self._eval_expr(item, local_env) for item in expr.items]
        if isinstance(expr, VarExpr):
            return self._lookup(expr.name, local_env, expr.line)
        if isinstance(expr, IndexExpr):
            seq = self._eval_expr(expr.target, local_env)
            idx = self._eval_index_int(expr.index, local_env)
            if type(seq) not in (str, list):
                raise LangRuntimeError(f"cannot index into {type(seq).__name__}", expr.line)
            if idx < 0 or idx >= len(seq):
                raise LangRuntimeError(f"index {idx} out of bounds for length {len(seq)}", expr.line)
            return seq[idx]
        if isinstance(expr, UnaryExpr):
            val = self._eval_expr(expr.operand, local_env)
            if expr.op == "not":
                return not is_truthy(val)
            if type(val) is not int:
                raise LangRuntimeError(f"unary '-' expects int, got {type(val).__name__}", expr.line)
            return -val
        if isinstance(expr, BinaryExpr):
            if expr.op == "and":
                left = self._eval_expr(expr.left, local_env)
                return is_truthy(self._eval_expr(expr.right, local_env)) if is_truthy(left) else False
            if expr.op == "or":
                left = self._eval_expr(expr.left, local_env)
                return True if is_truthy(left) else is_truthy(self._eval_expr(expr.right, local_env))
            left = self._eval_expr(expr.left, local_env)
            right = self._eval_expr(expr.right, local_env)
            return self._eval_binary_strict(expr.op, left, right, expr.line)
        if isinstance(expr, CallExpr):
            args = [self._eval_expr(a, local_env) for a in expr.args]
            return self._call_named(expr.callee, args, expr.line)
        raise LangRuntimeError(f"unknown expression type: {type(expr).__name__}", expr.line)

    def _eval_binary_strict(self, op: str, left: Any, right: Any, line: int) -> Any:
        if op == "==":
            return canonical_eq(left, right)
        if op == "!=":
            return not canonical_eq(left, right)
        if op in {"<", "<=", ">", ">="}:
            if not ((type(left) is int and type(right) is int) or (type(left) is str and type(right) is str)):
                raise LangRuntimeError(
                    f"operator {op!r} requires two ints or two strs, got {type(left).__name__} and {type(right).__name__}",
                    line,
                )
            return left < right if op == "<" else left <= right if op == "<=" else left > right if op == ">" else left >= right
        if op == "+":
            if type(left) is int and type(right) is int:
                return left + right
            if type(left) is str and type(right) is str:
                if len(left) + len(right) > MAX_COLLECTION_SIZE:
                    raise LangRuntimeError(f"string length exceeds {MAX_COLLECTION_SIZE}", line)
                return left + right
            raise LangRuntimeError(f"'+' requires two ints or two strs, got {type(left).__name__} and {type(right).__name__}", line)
        if type(left) is not int or type(right) is not int:
            raise LangRuntimeError(f"operator {op!r} requires two ints, got {type(left).__name__} and {type(right).__name__}", line)
        if op == "-":
            return left - right
        if op == "*":
            return left * right
        if right == 0:
            raise LangRuntimeError("division or modulo by zero", line)
        if op == "/":
            return left // right
        if op == "%":
            return left % right
        raise LangRuntimeError(f"unknown binary operator {op!r}", line)

    def _call_named(self, name: str, args: list[Any], line: int) -> Any:
        c = self.cfg
        if name == c.kw_print:
            self._emit_stdout(" ".join(format_val(a) for a in args) + "\n", line)
            return None
        if name == c.fn_len:
            self._require_arity(name, args, 1, line)
            if type(args[0]) not in (str, list):
                raise LangRuntimeError(f"{name}() expects str or list, got {type(args[0]).__name__}", line)
            return len(args[0])
        if name == c.fn_push:
            self._require_arity(name, args, 2, line)
            lst, item = (args[0], args[1]) if c.builtin_arg_order == "target_first" else (args[1], args[0])
            if type(lst) is not list:
                raise LangRuntimeError(f"{name}() expects list target, got {type(lst).__name__}", line)
            if len(lst) >= MAX_COLLECTION_SIZE:
                raise LangRuntimeError(f"list size exceeds {MAX_COLLECTION_SIZE}", line)
            lst.append(item)
            return None
        if name == c.fn_slice:
            self._require_arity(name, args, 3, line)
            seq, start, end = (args[0], args[1], args[2]) if c.builtin_arg_order == "target_first" else (args[2], args[0], args[1])
            if type(seq) not in (str, list):
                raise LangRuntimeError(f"{name}() expects str or list, got {type(seq).__name__}", line)
            if type(start) is not int or type(end) is not int:
                raise LangRuntimeError(f"{name}() start/end must be ints", line)
            if start < 0 or end < start:
                raise LangRuntimeError(f"{name}() requires 0 <= start <= end, got {start}..{end}", line)
            return seq[start:end]
        if name == c.fn_str:
            self._require_arity(name, args, 1, line)
            return format_val(args[0], in_list=False)
        if name == c.fn_int:
            self._require_arity(name, args, 1, line)
            return self._parse_int(name, args[0], line)
        if name == c.fn_read_line:
            self._require_arity(name, args, 0, line)
            return self._next_stdin_line(name, line)
        if name == c.fn_read_int:
            self._require_arity(name, args, 0, line)
            return self._parse_int(name, self._next_stdin_line(name, line), line)
        if name in self.functions:
            return self._call_user_fn(self.functions[name], args, line)
        raise LangRuntimeError(f"undefined function {name!r}", line)

    def _require_arity(self, name: str, args: list[Any], expected: int, line: int) -> None:
        if len(args) != expected:
            raise LangRuntimeError(f"{name}() takes {expected} argument(s), got {len(args)}", line)

    def _next_stdin_line(self, name: str, line: int) -> str:
        try:
            return next(self.stdin_iter).rstrip("\r\n")
        except StopIteration as exc:
            raise LangRuntimeError(f"{name}() reached end of input", line) from exc

    def _parse_int(self, name: str, raw: Any, line: int) -> int:
        if type(raw) is not str or not _INT_RE.match(raw):
            raise LangRuntimeError(f"{name}() invalid integer string {raw!r}", line)
        return int(raw)

    def _call_user_fn(self, fn: FnDef, args: list[Any], line: int) -> Any:
        self._require_arity(fn.name, args, len(fn.params), line)
        if self.depth >= self.max_call_depth:
            raise LangRuntimeError(f"call depth limit exceeded ({self.max_call_depth})", line)
        self.depth += 1
        local_env = dict(zip(fn.params, args))
        try:
            for stmt in fn.body:
                self._exec_stmt(stmt, local_env)
            return None
        except _ReturnSignal as ret:
            return ret.value
        finally:
            self.depth -= 1


def run_source(
    source: str,
    cfg: VariantConfig,
    *,
    stdin_lines: Sequence[str] = (),
    entry_fn: str | None = None,
    call_args: Sequence[Any] = (),
    step_limit: int = 10_000,
    timeout_sec: float = 1.0,
    max_call_depth: int = 200,
) -> RunResult:
    """Tokenize, parse, execute top-level program, and optionally call entry_fn."""
    tokens = tokenize(source, cfg)
    program = parse(tokens, cfg)
    interp = Interpreter(
        cfg,
        stdin_lines=stdin_lines,
        step_limit=step_limit,
        timeout_sec=timeout_sec,
        max_call_depth=max_call_depth,
    )
    res = interp.run(program)
    if entry_fn is not None:
        return interp.call(entry_fn, call_args)
    return res
