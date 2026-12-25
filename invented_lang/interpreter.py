"""Bounded AST evaluator for the invented language (pure stdlib, no exec/eval)."""

import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Sequence

from .ast_nodes import (
    AssignStmt,
    BinaryExpr,
    CallExpr,
    Expr,
    ExprStmt,
    FnDef,
    IfStmt,
    IndexExpr,
    ListLiteral,
    Literal,
    Program,
    ReturnStmt,
    Stmt,
    UnaryExpr,
    VarExpr,
    WhileStmt,
)
from .errors import LangRuntimeError, LangTimeoutError, SpecLangError, StepLimitError
from .lexer import tokenize
from .parser import parse
from .variant import VariantConfig

MAX_COLLECTION_SIZE = 10_000
MAX_OUTPUT_CHARS = 64_000
MAX_COMPARE_NODES = 50_000
MAX_INT_BITS = 3322
MAX_INT_DIGITS = 1000
_INT_RE = re.compile(r"^\s*[+-]?[0-9]+\s*$")


def _check_int(value: int, line: int | None = None) -> int:
    if value.bit_length() > MAX_INT_BITS:
        raise LangRuntimeError(f"integer exceeds {MAX_INT_BITS}-bit limit", line)
    return value


def _escape_str(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )


def _format_into(
    value: Any,
    parts: list[str],
    total: list[int],
    max_chars: int,
    deadline: float | None,
    in_list: bool,
    active: set[int],
) -> None:
    if deadline is not None and time.monotonic() > deadline:
        raise LangTimeoutError("execution timed out while formatting value")

    def _emit(chunk: str) -> None:
        total[0] += len(chunk)
        if total[0] > max_chars:
            raise LangRuntimeError(f"formatted value exceeds {max_chars} characters")
        parts.append(chunk)

    if value is None:
        _emit("null")
    elif type(value) is bool:
        _emit("true" if value else "false")
    elif type(value) is int:
        _check_int(value)
        try:
            _emit(str(value))
        except ValueError as exc:
            raise LangRuntimeError(f"integer formatting failed: {exc}") from exc
    elif type(value) is str:
        _emit(f'"{_escape_str(value)}"' if in_list else value)
    elif type(value) is list:
        vid = id(value)
        if vid in active:
            raise LangRuntimeError("cannot format cyclic list")
        if len(active) >= 200:
            raise LangRuntimeError("list nesting depth exceeded")
        active.add(vid)
        try:
            _emit("[")
            for idx, item in enumerate(value):
                if idx > 0:
                    _emit(", ")
                _format_into(item, parts, total, max_chars, deadline, True, active)
            _emit("]")
        finally:
            active.remove(vid)
    else:
        raise LangRuntimeError(f"unsupported runtime value type: {type(value).__name__}")


def format_val(
    value: Any,
    in_list: bool = False,
    *,
    max_chars: int = MAX_OUTPUT_CHARS,
    deadline: float | None = None,
) -> str:
    """Format a runtime value canonically while enforcing size and timeout limits."""
    parts: list[str] = []
    _format_into(value, parts, [0], max_chars, deadline, in_list, set())
    return "".join(parts)


def is_truthy(value: Any) -> bool:
    """Return language truthiness (false, 0, '', [], null are falsy)."""
    return value not in (False, 0, "", [], None)


def canonical_eq(
    left: Any,
    right: Any,
    *,
    max_nodes: int = MAX_COMPARE_NODES,
    deadline: float | None = None,
    on_visit: Callable[[], None] | None = None,
) -> bool:
    """Strict same-type equality bounded by visited nodes and wall-clock deadline."""
    visits = [0]
    active: set[tuple[int, int]] = set()

    def _eq(a: Any, b: Any) -> bool:
        visits[0] += 1
        if visits[0] > max_nodes:
            raise LangRuntimeError(f"equality comparison exceeded {max_nodes} nodes")
        if deadline is not None and time.monotonic() > deadline:
            raise LangTimeoutError("execution timed out during equality comparison")
        if on_visit is not None:
            on_visit()
        if type(a) is not type(b):
            return False
        if type(a) is list:
            pair = (id(a), id(b))
            if pair in active:
                raise LangRuntimeError("cannot compare cyclic lists")
            if len(active) >= 200:
                raise LangRuntimeError("list nesting depth exceeded")
            if len(a) != len(b):
                return False
            active.add(pair)
            try:
                return all(_eq(x, y) for x, y in zip(a, b))
            finally:
                active.remove(pair)
        return a == b

    return _eq(left, right)


def _clone_value(value: Any, active: set[int] | None = None) -> Any:
    if value is None or type(value) is bool or type(value) is str:
        return value
    if type(value) is int:
        return _check_int(value)
    if type(value) is list:
        if len(value) > MAX_COLLECTION_SIZE:
            raise LangRuntimeError(f"list argument exceeds {MAX_COLLECTION_SIZE} items")
        seen = active if active is not None else set()
        vid = id(value)
        if vid in seen:
            raise LangRuntimeError("cyclic list argument is not supported")
        if len(seen) >= 200:
            raise LangRuntimeError("list nesting depth exceeded")
        seen.add(vid)
        try:
            return [_clone_value(item, seen) for item in value]
        finally:
            seen.remove(vid)
    raise LangRuntimeError(f"unsupported argument type: {type(value).__name__}")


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
        if self.steps >= self.step_limit:
            raise StepLimitError(f"step limit exceeded ({self.step_limit} steps)", line, steps=self.steps)
        self.steps += 1
        if time.monotonic() > self.deadline:
            raise LangTimeoutError(f"execution timed out after {self.timeout_sec:.2f}s", line, steps=self.steps)

    def _emit_stdout(self, text: str, line: int) -> None:
        if self.stdout_chars + len(text) > MAX_OUTPUT_CHARS:
            raise LangRuntimeError(f"output exceeded {MAX_OUTPUT_CHARS} characters", line)
        self.stdout_parts.append(text)
        self.stdout_chars += len(text)

    def run(self, program: Program) -> RunResult:
        """Execute top-level statements and collect stdout."""
        self._reset_timer()
        try:
            for stmt in program.stmts:
                self._exec_stmt(stmt, local_env=None)
            return RunResult("".join(self.stdout_parts), None, self.steps, time.monotonic() - self.start_time)
        except SpecLangError as exc:
            if exc.steps is None:
                exc.steps = self.steps
            raise
        except (RecursionError, ValueError, MemoryError) as exc:
            raise LangRuntimeError(f"execution aborted ({type(exc).__name__}): {exc}") from exc

    def call(self, fn_name: str, args: Sequence[Any] = ()) -> RunResult:
        """Invoke a defined function by name with defensive copies of list arguments."""
        self._reset_timer()
        try:
            if fn_name not in self.functions:
                raise LangRuntimeError(f"undefined function {fn_name!r}")
            cloned_args = [_clone_value(a) for a in args]
            val = self._call_user_fn(self.functions[fn_name], cloned_args, line=self.functions[fn_name].line)
            return RunResult("".join(self.stdout_parts), val, self.steps, time.monotonic() - self.start_time)
        except SpecLangError as exc:
            if exc.steps is None:
                exc.steps = self.steps
            raise
        except (RecursionError, ValueError, MemoryError) as exc:
            raise LangRuntimeError(f"execution aborted ({type(exc).__name__}): {exc}") from exc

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
            return _check_int(-val, expr.line)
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
            return canonical_eq(left, right, deadline=self.deadline, on_visit=lambda: self._tick(line))
        if op == "!=":
            return not canonical_eq(left, right, deadline=self.deadline, on_visit=lambda: self._tick(line))
        if op in {"<", "<=", ">", ">="}:
            if not ((type(left) is int and type(right) is int) or (type(left) is str and type(right) is str)):
                raise LangRuntimeError(
                    f"operator {op!r} requires two ints or two strs, got {type(left).__name__} and {type(right).__name__}",
                    line,
                )
            return left < right if op == "<" else left <= right if op == "<=" else left > right if op == ">" else left >= right
        if op == "+":
            if type(left) is int and type(right) is int:
                return _check_int(left + right, line)
            if type(left) is str and type(right) is str:
                if len(left) + len(right) > MAX_COLLECTION_SIZE:
                    raise LangRuntimeError(f"string length exceeds {MAX_COLLECTION_SIZE}", line)
                return left + right
            raise LangRuntimeError(f"'+' requires two ints or two strs, got {type(left).__name__} and {type(right).__name__}", line)
        if type(left) is not int or type(right) is not int:
            raise LangRuntimeError(f"operator {op!r} requires two ints, got {type(left).__name__} and {type(right).__name__}", line)
        if op == "-":
            return _check_int(left - right, line)
        if op == "*":
            return _check_int(left * right, line)
        if right == 0:
            raise LangRuntimeError("division or modulo by zero", line)
        if op == "/":
            return _check_int(left // right, line)
        if op == "%":
            return _check_int(left % right, line)
        raise LangRuntimeError(f"unknown binary operator {op!r}", line)

    def _call_named(self, name: str, args: list[Any], line: int) -> Any:
        c = self.cfg
        if name == c.kw_print:
            remaining = max(0, MAX_OUTPUT_CHARS - self.stdout_chars)
            formatted = [format_val(a, max_chars=remaining, deadline=self.deadline) for a in args]
            self._emit_stdout(" ".join(formatted) + "\n", line)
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
            return format_val(args[0], in_list=False, max_chars=MAX_OUTPUT_CHARS, deadline=self.deadline)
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
        stripped = raw.strip()
        digits = stripped.lstrip("+-").lstrip("0") or "0"
        if len(digits) > MAX_INT_DIGITS or len(stripped) > MAX_INT_DIGITS * 2:
            raise LangRuntimeError(f"{name}() integer string exceeds {MAX_INT_DIGITS} digits", line)
        try:
            val = int(stripped)
        except ValueError as exc:
            raise LangRuntimeError(f"{name}() invalid or oversized integer {raw!r}", line) from exc
        return _check_int(val, line)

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
    try:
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
    except SpecLangError:
        raise
    except (RecursionError, ValueError, MemoryError) as exc:
        raise LangRuntimeError(f"execution aborted ({type(exc).__name__}): {exc}") from exc
