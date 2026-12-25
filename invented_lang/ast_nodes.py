"""Immutable AST node definitions for the canonical invented language."""

from dataclasses import dataclass
from typing import Union


@dataclass(frozen=True)
class Literal:
    value: Union[int, str, bool, None]
    line: int


@dataclass(frozen=True)
class ListLiteral:
    items: tuple["Expr", ...]
    line: int


@dataclass(frozen=True)
class VarExpr:
    name: str
    line: int


@dataclass(frozen=True)
class IndexExpr:
    target: "Expr"
    index: "Expr"
    line: int


@dataclass(frozen=True)
class UnaryExpr:
    op: str  # "neg" | "not"
    operand: "Expr"
    line: int


@dataclass(frozen=True)
class BinaryExpr:
    op: str  # "+", "-", "*", "/", "%", "==", "!=", "<", "<=", ">", ">=", "and", "or"
    left: "Expr"
    right: "Expr"
    line: int


@dataclass(frozen=True)
class CallExpr:
    callee: str
    args: tuple["Expr", ...]
    line: int


Expr = Union[Literal, ListLiteral, VarExpr, IndexExpr, UnaryExpr, BinaryExpr, CallExpr]


@dataclass(frozen=True)
class AssignStmt:
    name: str
    indices: tuple[Expr, ...]
    value: Expr
    line: int


@dataclass(frozen=True)
class IfStmt:
    cond: Expr
    then_body: tuple["Stmt", ...]
    else_body: tuple["Stmt", ...]
    line: int


@dataclass(frozen=True)
class WhileStmt:
    cond: Expr
    body: tuple["Stmt", ...]
    line: int


@dataclass(frozen=True)
class FnDef:
    name: str
    params: tuple[str, ...]
    body: tuple["Stmt", ...]
    line: int


@dataclass(frozen=True)
class ReturnStmt:
    value: Expr | None
    line: int


@dataclass(frozen=True)
class ExprStmt:
    expr: Expr
    line: int


Stmt = Union[AssignStmt, IfStmt, WhileStmt, FnDef, ReturnStmt, ExprStmt]


@dataclass(frozen=True)
class Program:
    stmts: tuple[Stmt, ...]


def collect_identifiers(program: Program) -> set[str]:
    """Return every variable, parameter, and function identifier appearing in program AST."""
    names: set[str] = set()

    def _visit_expr(expr: Expr) -> None:
        if isinstance(expr, VarExpr):
            names.add(expr.name)
        elif isinstance(expr, ListLiteral):
            for item in expr.items:
                _visit_expr(item)
        elif isinstance(expr, IndexExpr):
            _visit_expr(expr.target)
            _visit_expr(expr.index)
        elif isinstance(expr, UnaryExpr):
            _visit_expr(expr.operand)
        elif isinstance(expr, BinaryExpr):
            _visit_expr(expr.left)
            _visit_expr(expr.right)
        elif isinstance(expr, CallExpr):
            names.add(expr.callee)
            for arg in expr.args:
                _visit_expr(arg)

    def _visit_stmts(stmts: tuple[Stmt, ...]) -> None:
        for stmt in stmts:
            if isinstance(stmt, AssignStmt):
                names.add(stmt.name)
                for idx in stmt.indices:
                    _visit_expr(idx)
                _visit_expr(stmt.value)
            elif isinstance(stmt, IfStmt):
                _visit_expr(stmt.cond)
                _visit_stmts(stmt.then_body)
                _visit_stmts(stmt.else_body)
            elif isinstance(stmt, WhileStmt):
                _visit_expr(stmt.cond)
                _visit_stmts(stmt.body)
            elif isinstance(stmt, FnDef):
                names.add(stmt.name)
                names.update(stmt.params)
                _visit_stmts(stmt.body)
            elif isinstance(stmt, ReturnStmt):
                if stmt.value is not None:
                    _visit_expr(stmt.value)
            elif isinstance(stmt, ExprStmt):
                _visit_expr(stmt.expr)

    _visit_stmts(program.stmts)
    return names
