"""AST-to-variant source renderer and one-page spec generator."""

from pathlib import Path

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
from .lexer import tokenize
from .parser import parse
from .variant import BASE_VARIANT, VariantConfig

DEFAULT_SPEC_TEMPLATE = Path(__file__).resolve().parent.parent / "SPEC_TEMPLATE.md"

_BIN_PREC: dict[str, int] = {
    "or": 1,
    "and": 2,
    "==": 4,
    "!=": 4,
    "<": 4,
    "<=": 4,
    ">": 4,
    ">=": 4,
    "+": 5,
    "-": 5,
    "*": 6,
    "/": 6,
    "%": 6,
}

_ASSOC_OPS = {"or", "and", "+", "*"}

_EXAMPLE_BASE = """\
# Quick example: print inside and after a loop
fn trace_halves(k) {
    let seen = []
    while k > 0 and not (k == 99) {
        push(seen, k)
        print(k)
        if k % 2 == 0 {
            let k = k / 2
        } else {
            let k = k - 1
        }
    }
    print("done", len(seen), slice(seen, 0, 2))
    return seen
}
"""


def _expr_prec(expr: Expr) -> int:
    if isinstance(expr, BinaryExpr):
        return _BIN_PREC[expr.op]
    if isinstance(expr, UnaryExpr):
        return 3 if expr.op == "not" else 7
    return 8


def _escape_literal_str(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )


def _source_builtin_map(source_cfg: VariantConfig, target_cfg: VariantConfig) -> dict[str, str]:
    return {
        source_cfg.kw_print: target_cfg.kw_print,
        source_cfg.fn_len: target_cfg.fn_len,
        source_cfg.fn_push: target_cfg.fn_push,
        source_cfg.fn_slice: target_cfg.fn_slice,
        source_cfg.fn_str: target_cfg.fn_str,
        source_cfg.fn_int: target_cfg.fn_int,
        source_cfg.fn_read_line: target_cfg.fn_read_line,
        source_cfg.fn_read_int: target_cfg.fn_read_int,
    }


def _op_lexeme(op: str, cfg: VariantConfig) -> str:
    return {
        "and": cfg.op_and,
        "or": cfg.op_or,
        "not": cfg.op_not,
        "==": cfg.op_eq,
        "!=": cfg.op_ne,
        "/": cfg.op_div,
        "%": cfg.op_mod,
    }.get(op, op)


def render_expr(expr: Expr, cfg: VariantConfig, source_cfg: VariantConfig = BASE_VARIANT) -> str:
    """Render an expression AST node into variant source syntax."""
    if isinstance(expr, Literal):
        val = expr.value
        if val is None:
            return "null"
        if type(val) is bool:
            return cfg.kw_true if val else cfg.kw_false
        if type(val) is int:
            return str(val)
        return f'"{_escape_literal_str(str(val))}"'
    if isinstance(expr, ListLiteral):
        return "[" + ", ".join(render_expr(item, cfg, source_cfg) for item in expr.items) + "]"
    if isinstance(expr, VarExpr):
        return expr.name
    if isinstance(expr, IndexExpr):
        target_s = render_expr(expr.target, cfg, source_cfg)
        if isinstance(expr.target, (UnaryExpr, BinaryExpr)):
            target_s = f"({target_s})"
        idx_s = render_expr(expr.index, cfg, source_cfg)
        return f"{target_s}[{idx_s}]"
    if isinstance(expr, UnaryExpr):
        inner = render_expr(expr.operand, cfg, source_cfg)
        if expr.op == "neg":
            if isinstance(expr.operand, (UnaryExpr, BinaryExpr)):
                return f"-({inner})"
            return f"-{inner}"
        if _expr_prec(expr.operand) < 3 or isinstance(expr.operand, UnaryExpr):
            inner = f"({inner})"
        op_txt = cfg.op_not
        return f"{op_txt} {inner}" if op_txt.isidentifier() else f"{op_txt}{inner}"
    if isinstance(expr, BinaryExpr):
        my_prec = _BIN_PREC[expr.op]
        left_s = render_expr(expr.left, cfg, source_cfg)
        left_prec = _expr_prec(expr.left)
        if left_prec < my_prec or (my_prec == 4 and left_prec == 4):
            left_s = f"({left_s})"
        right_s = render_expr(expr.right, cfg, source_cfg)
        right_prec = _expr_prec(expr.right)
        need_right_parens = (
            right_prec < my_prec
            or (my_prec == 4 and right_prec == 4)
            or (right_prec == my_prec and expr.op not in _ASSOC_OPS)
        )
        if need_right_parens:
            right_s = f"({right_s})"
        return f"{left_s} {_op_lexeme(expr.op, cfg)} {right_s}"
    if isinstance(expr, CallExpr):
        bmap = _source_builtin_map(source_cfg, cfg)
        callee = bmap.get(expr.callee, expr.callee)
        rendered_args = [render_expr(a, cfg, source_cfg) for a in expr.args]
        if expr.callee == source_cfg.fn_push and len(rendered_args) == 2:
            if source_cfg.builtin_arg_order != cfg.builtin_arg_order:
                rendered_args = [rendered_args[1], rendered_args[0]]
        elif expr.callee == source_cfg.fn_slice and len(rendered_args) == 3:
            if source_cfg.builtin_arg_order != cfg.builtin_arg_order:
                if cfg.builtin_arg_order == "value_first":
                    rendered_args = [rendered_args[1], rendered_args[2], rendered_args[0]]
                else:
                    rendered_args = [rendered_args[2], rendered_args[0], rendered_args[1]]
        return f"{callee}(" + ", ".join(rendered_args) + ")"
    raise TypeError(f"Unsupported expression node: {type(expr).__name__}")


def _render_block_lines(stmts: tuple[Stmt, ...], cfg: VariantConfig, source_cfg: VariantConfig, indent: int) -> list[str]:
    if not stmts and cfg.block_mode == "indent":
        return [(" " * indent) + "null"]
    lines: list[str] = []
    for stmt in stmts:
        lines.extend(_render_stmt_lines(stmt, cfg, source_cfg, indent))
    return lines


def _block_header_suffix(cfg: VariantConfig) -> str:
    if cfg.block_mode == "braces":
        return " {"
    if cfg.block_mode == "indent":
        return ":"
    return f" {cfg.block_open}"


def _render_stmt_lines(stmt: Stmt, cfg: VariantConfig, source_cfg: VariantConfig, indent: int) -> list[str]:
    pad = " " * indent
    if isinstance(stmt, AssignStmt):
        idx_suffix = "".join(f"[{render_expr(idx, cfg, source_cfg)}]" for idx in stmt.indices)
        target = f"{stmt.name}{idx_suffix}"
        val_s = render_expr(stmt.value, cfg, source_cfg)
        if cfg.assign_order == "target_first":
            return [f"{pad}{cfg.kw_var} {target} = {val_s}"]
        return [f"{pad}{cfg.kw_var} {val_s} -> {target}"]
    if isinstance(stmt, ExprStmt):
        return [f"{pad}{render_expr(stmt.expr, cfg, source_cfg)}"]
    if isinstance(stmt, ReturnStmt):
        if stmt.value is None:
            return [f"{pad}{cfg.kw_return}"]
        return [f"{pad}{cfg.kw_return} {render_expr(stmt.value, cfg, source_cfg)}"]
    if isinstance(stmt, WhileStmt):
        cond_s = render_expr(stmt.cond, cfg, source_cfg)
        lines = [f"{pad}{cfg.kw_while} {cond_s}{_block_header_suffix(cfg)}"]
        lines.extend(_render_block_lines(stmt.body, cfg, source_cfg, indent + 4))
        if cfg.block_mode == "braces":
            lines.append(f"{pad}}}")
        elif cfg.block_mode == "keywords":
            lines.append(f"{pad}{cfg.block_close}")
        return lines
    if isinstance(stmt, FnDef):
        params_s = ", ".join(stmt.params)
        lines = [f"{pad}{cfg.kw_fn} {stmt.name}({params_s}){_block_header_suffix(cfg)}"]
        lines.extend(_render_block_lines(stmt.body, cfg, source_cfg, indent + 4))
        if cfg.block_mode == "braces":
            lines.append(f"{pad}}}")
        elif cfg.block_mode == "keywords":
            lines.append(f"{pad}{cfg.block_close}")
        return lines
    if isinstance(stmt, IfStmt):
        cond_s = render_expr(stmt.cond, cfg, source_cfg)
        lines = [f"{pad}{cfg.kw_if} {cond_s}{_block_header_suffix(cfg)}"]
        lines.extend(_render_block_lines(stmt.then_body, cfg, source_cfg, indent + 4))
        if stmt.else_body:
            if cfg.block_mode == "braces":
                lines.append(f"{pad}}} {cfg.kw_else} {{")
                lines.extend(_render_block_lines(stmt.else_body, cfg, source_cfg, indent + 4))
                lines.append(f"{pad}}}")
            elif cfg.block_mode == "keywords":
                lines.append(f"{pad}{cfg.block_close} {cfg.kw_else} {cfg.block_open}")
                lines.extend(_render_block_lines(stmt.else_body, cfg, source_cfg, indent + 4))
                lines.append(f"{pad}{cfg.block_close}")
            else:
                lines.append(f"{pad}{cfg.kw_else}:")
                lines.extend(_render_block_lines(stmt.else_body, cfg, source_cfg, indent + 4))
        else:
            if cfg.block_mode == "braces":
                lines.append(f"{pad}}}")
            elif cfg.block_mode == "keywords":
                lines.append(f"{pad}{cfg.block_close}")
        return lines
    raise TypeError(f"Unsupported statement node: {type(stmt).__name__}")


def render_ast(program: Program, cfg: VariantConfig, source_cfg: VariantConfig = BASE_VARIANT) -> str:
    """Render a full Program AST into variant source code."""
    lines: list[str] = []
    for stmt in program.stmts:
        lines.extend(_render_stmt_lines(stmt, cfg, source_cfg, indent=0))
    return "\n".join(lines) + ("\n" if lines else "")


def render_base_source(base_source: str, cfg: VariantConfig) -> str:
    """Parse canonical Base source code and render it in cfg syntax."""
    ast = parse(tokenize(base_source, BASE_VARIANT), BASE_VARIANT)
    return render_ast(ast, cfg, source_cfg=BASE_VARIANT)


def _block_rule_text(cfg: VariantConfig) -> str:
    if cfg.block_mode == "braces":
        return "open with `{` at the end of the header line and close with `}` on its own line (`} " + cfg.kw_else + " {` for else)."
    if cfg.block_mode == "indent":
        return "end header lines with `:` and indent the block body by 4 spaces (no tabs)."
    return (
        f"open with `{cfg.block_open}` at the end of the header line and close with `{cfg.block_close}` "
        f"(`{cfg.block_close} {cfg.kw_else} {cfg.block_open}` for else)."
    )


def _control_flow_text(cfg: VariantConfig) -> str:
    sfx = _block_header_suffix(cfg)
    if cfg.block_mode == "braces":
        if_part = f"{cfg.kw_if} <cond> {{\n    <stmt>\n}} {cfg.kw_else} {{\n    <stmt>\n}}"
        end_line = "\n}"
    elif cfg.block_mode == "indent":
        if_part = f"{cfg.kw_if} <cond>:\n    <stmt>\n{cfg.kw_else}:\n    <stmt>"
        end_line = ""
    else:
        if_part = f"{cfg.kw_if} <cond> {cfg.block_open}\n    <stmt>\n{cfg.block_close} {cfg.kw_else} {cfg.block_open}\n    <stmt>\n{cfg.block_close}"
        end_line = f"\n{cfg.block_close}"
    return (
        f"{if_part}\n\n"
        f"{cfg.kw_while} <cond>{sfx}\n    <stmt>{end_line}\n\n"
        f"{cfg.kw_fn} name(p1, p2){sfx}\n    <stmt>{end_line}"
    )


def render_spec(cfg: VariantConfig, template_path: Path = DEFAULT_SPEC_TEMPLATE) -> str:
    """Fill SPEC_TEMPLATE.md cleanly for cfg, including an AST-rendered example."""
    template = template_path.read_text(encoding="utf-8")
    if cfg.assign_order == "target_first":
        assign_rule = f"`{cfg.kw_var} <name> = <expr>` and `{cfg.kw_var} <name>[<index>] = <expr>` (target first)."
    else:
        assign_rule = f"`{cfg.kw_var} <expr> -> <name>` and `{cfg.kw_var} <expr> -> <name>[<index>]` (value first, then `->`, then target)."

    if cfg.builtin_arg_order == "target_first":
        push_rule = f"`{cfg.fn_push}(list, item)`: append `item` to `list` in place and return `null` (list first)."
        slice_rule = f"`{cfg.fn_slice}(seq, start, end)`: return slice for `0 <= start <= end` (clamped to `{cfg.fn_len}(seq)`)."
    else:
        push_rule = f"`{cfg.fn_push}(item, list)`: append `item` to `list` in place and return `null` (item first, list second)."
        slice_rule = f"`{cfg.fn_slice}(start, end, seq)`: return slice for `0 <= start <= end` (clamped to `{cfg.fn_len}(seq)`)."

    rendered_example = (
        f"{cfg.comment_prefix} Quick example: print inside and after a loop\n"
        + render_base_source(_EXAMPLE_BASE, cfg).rstrip("\n")
    )

    replacements = {
        "variant_id": cfg.variant_id,
        "difficulty": cfg.difficulty,
        "comment_prefix": cfg.comment_prefix,
        "block_rule": _block_rule_text(cfg),
        "kw_true": cfg.kw_true,
        "kw_false": cfg.kw_false,
        "fn_str": cfg.fn_str,
        "kw_print": cfg.kw_print,
        "kw_var": cfg.kw_var,
        "assign_rule": assign_rule,
        "op_or": cfg.op_or,
        "op_and": cfg.op_and,
        "op_not": cfg.op_not,
        "op_eq": cfg.op_eq,
        "op_ne": cfg.op_ne,
        "op_div": cfg.op_div,
        "op_mod": cfg.op_mod,
        "fn_len": cfg.fn_len,
        "control_flow_syntax": _control_flow_text(cfg),
        "kw_return": cfg.kw_return,
        "kw_fn": cfg.kw_fn,
        "kw_while": cfg.kw_while,
        "kw_if": cfg.kw_if,
        "kw_else": cfg.kw_else,
        "push_rule": push_rule,
        "slice_rule": slice_rule,
        "fn_int": cfg.fn_int,
        "fn_read_line": cfg.fn_read_line,
        "fn_read_int": cfg.fn_read_int,
        "rendered_example": rendered_example,
    }
    text = template
    for key, val in replacements.items():
        text = text.replace("{{" + key + "}}", val)
    if "{{" in text or "}}" in text:
        raise ValueError("Unresolved placeholder remaining in rendered spec")
    return text
