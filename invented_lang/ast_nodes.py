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
