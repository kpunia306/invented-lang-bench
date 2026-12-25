"""Recursive-descent parser for the variant-configured invented language."""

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
from .errors import LangSyntaxError
from .lexer import Token
from .variant import VariantConfig

_CMP_KINDS = {"OP_EQ", "OP_NE", "OP_LT", "OP_LE", "OP_GT", "OP_GE"}
MAX_PARSE_DEPTH = 50


class Parser:
    """Parse a token stream into canonical AST nodes."""

    def __init__(self, tokens: list[Token], cfg: VariantConfig) -> None:
        self.tokens = tokens
        self.cfg = cfg
        self.builtins = cfg.builtin_names()
        self.pos = 0
        self.depth = 0

    def _enter_depth(self, tok: Token) -> None:
        self.depth += 1
        if self.depth > MAX_PARSE_DEPTH:
            raise LangSyntaxError(f"maximum nesting depth exceeded ({MAX_PARSE_DEPTH})", tok.line, tok.col)

    def _peek(self, offset: int = 0) -> Token:
        idx = self.pos + offset
        return self.tokens[idx] if idx < len(self.tokens) else self.tokens[-1]

    def _advance(self) -> Token:
        tok = self._peek()
        self.pos += 1
        return tok

    def _expect(self, kind: str, msg: str | None = None) -> Token:
        tok = self._peek()
        if tok.kind != kind:
            raise LangSyntaxError(msg or f"expected {kind}, got {tok.kind} ({tok.value!r})", tok.line, tok.col)
        return self._advance()

    def _skip_newlines(self) -> None:
        while self._peek().kind == "NEWLINE":
            self._advance()

    def _has_following_else(self) -> bool:
        offset = 0
        while self._peek(offset).kind == "NEWLINE":
            offset += 1
        return self._peek(offset).kind == "KW_ELSE"

    def _check_ident_assignable(self, tok: Token) -> None:
        if tok.value in self.builtins:
            raise LangSyntaxError(f"cannot assign to built-in or reserved name {tok.value!r}", tok.line, tok.col)

    def _expect_stmt_end(self) -> None:
        tok = self._peek()
        if tok.kind == "NEWLINE":
            self._advance()
            return
        if self.cfg.block_mode == "braces" and tok.kind == "RBRACE":
            return
        if self.cfg.block_mode == "keywords" and tok.kind == "BLOCK_CLOSE":
            return
        if self.cfg.block_mode == "indent" and tok.kind in {"DEDENT", "EOF"}:
            return
        if tok.kind == "EOF":
            return
        raise LangSyntaxError(f"expected newline after statement, got {tok.kind} ({tok.value!r})", tok.line, tok.col)

    def parse_program(self) -> Program:
        stmts: list[Stmt] = []
        seen_fns: set[str] = set()
        self._skip_newlines()
        while self._peek().kind != "EOF":
            stmt = self.parse_stmt(in_function=False, top_level=True)
            if isinstance(stmt, FnDef):
                if stmt.name in seen_fns:
                    raise LangSyntaxError(f"duplicate function definition {stmt.name!r}", stmt.line, 1)
                seen_fns.add(stmt.name)
            stmts.append(stmt)
            self._skip_newlines()
        return Program(tuple(stmts))

    def parse_block(self, in_function: bool) -> tuple[Stmt, ...]:
        mode = self.cfg.block_mode
        if mode == "braces":
            open_tok = self._expect("LBRACE", "expected '{' to start block")
            close_kind = "RBRACE"
            self._skip_newlines()
        elif mode == "indent":
            open_tok = self._expect("COLON", "expected ':' before indented block")
            self._expect("NEWLINE", "expected newline after ':'")
            self._expect("INDENT", "expected indented block")
            close_kind = "DEDENT"
        else:
            open_tok = self._expect("BLOCK_OPEN", f"expected {self.cfg.block_open!r} to start block")
            close_kind = "BLOCK_CLOSE"
            self._skip_newlines()

        self._enter_depth(open_tok)
        try:
            stmts: list[Stmt] = []
            while self._peek().kind != close_kind:
                if self._peek().kind == "EOF":
                    tok = self._peek()
                    raise LangSyntaxError(f"unclosed block (expected {close_kind})", tok.line, tok.col)
                stmts.append(self.parse_stmt(in_function=in_function, top_level=False))
                if mode != "indent":
                    self._skip_newlines()
                else:
                    while self._peek().kind == "NEWLINE":
                        self._advance()
            self._advance()
            return tuple(stmts)
        finally:
            self.depth -= 1

    def parse_stmt(self, in_function: bool, top_level: bool) -> Stmt:
        tok = self._peek()
        if tok.kind == "KW_VAR":
            stmt = self.parse_assign()
            self._expect_stmt_end()
            return stmt
        if tok.kind == "KW_IF":
            return self.parse_if(in_function=in_function)
        if tok.kind == "KW_WHILE":
            return self.parse_while(in_function=in_function)
        if tok.kind == "KW_FN":
            if not top_level:
                raise LangSyntaxError("function definitions must be at top level", tok.line, tok.col)
            return self.parse_fn()
        if tok.kind == "KW_RETURN":
            if not in_function:
                raise LangSyntaxError("return statement outside function", tok.line, tok.col)
            stmt = self.parse_return()
            self._expect_stmt_end()
            return stmt
        expr = self.parse_expr()
        self._expect_stmt_end()
        return ExprStmt(expr, tok.line)

    def parse_assign(self) -> AssignStmt:
        kw = self._expect("KW_VAR")
        if self.cfg.assign_order == "target_first":
            name_tok = self._expect("IDENT", "expected variable name after assignment keyword")
            self._check_ident_assignable(name_tok)
            indices = self._parse_lvalue_indices()
            self._expect("ASSIGN", "expected '=' in assignment")
            val = self.parse_expr()
            return AssignStmt(str(name_tok.value), indices, val, kw.line)

        val = self.parse_expr()
        self._expect("ARROW", "expected '->' in value-first assignment")
        name_tok = self._expect("IDENT", "expected target variable name after '->'")
        self._check_ident_assignable(name_tok)
        indices = self._parse_lvalue_indices()
        return AssignStmt(str(name_tok.value), indices, val, kw.line)

    def _parse_lvalue_indices(self) -> tuple[Expr, ...]:
        indices: list[Expr] = []
        while self._peek().kind == "LBRACKET":
            self._advance()
            indices.append(self.parse_expr())
            self._expect("RBRACKET", "expected ']' after index")
        return tuple(indices)

    def parse_if(self, in_function: bool) -> IfStmt:
        tok = self._expect("KW_IF")
        cond = self.parse_expr()
        then_body = self.parse_block(in_function=in_function)
        else_body: tuple[Stmt, ...] = ()
        if self._has_following_else():
            self._skip_newlines()
            self._expect("KW_ELSE")
            if self._peek().kind == "KW_IF":
                bad = self._peek()
                raise LangSyntaxError(
                    f"'{self.cfg.kw_else} {self.cfg.kw_if}' is not supported; nest '{self.cfg.kw_if}' inside '{self.cfg.kw_else}' block",
                    bad.line,
                    bad.col,
                )
            else_body = self.parse_block(in_function=in_function)
        return IfStmt(cond, then_body, else_body, tok.line)

    def parse_while(self, in_function: bool) -> WhileStmt:
        tok = self._expect("KW_WHILE")
        cond = self.parse_expr()
        body = self.parse_block(in_function=in_function)
        return WhileStmt(cond, body, tok.line)

    def parse_fn(self) -> FnDef:
        tok = self._expect("KW_FN")
        name_tok = self._expect("IDENT", "expected function name")
        self._check_ident_assignable(name_tok)
        self._expect("LPAREN", "expected '(' after function name")
        params: list[str] = []
        if self._peek().kind != "RPAREN":
            while True:
                p = self._expect("IDENT", "expected parameter name")
                self._check_ident_assignable(p)
                if str(p.value) in params:
                    raise LangSyntaxError(f"duplicate parameter name {p.value!r}", p.line, p.col)
                params.append(str(p.value))
                if self._peek().kind == "COMMA":
                    self._advance()
                    continue
                break
        self._expect("RPAREN", "expected ')' after parameter list")
        body = self.parse_block(in_function=True)
        return FnDef(str(name_tok.value), tuple(params), body, tok.line)

    def parse_return(self) -> ReturnStmt:
        tok = self._expect("KW_RETURN")
        nxt = self._peek()
        if nxt.kind in {"NEWLINE", "RBRACE", "BLOCK_CLOSE", "DEDENT", "EOF"}:
            return ReturnStmt(None, tok.line)
        return ReturnStmt(self.parse_expr(), tok.line)

    def parse_expr(self) -> Expr:
        return self.parse_or()

    def parse_or(self) -> Expr:
        expr = self.parse_and()
        while self._peek().kind == "OP_OR":
            tok = self._advance()
            expr = BinaryExpr("or", expr, self.parse_and(), tok.line)
        return expr

    def parse_and(self) -> Expr:
        expr = self.parse_not()
        while self._peek().kind == "OP_AND":
            tok = self._advance()
            expr = BinaryExpr("and", expr, self.parse_not(), tok.line)
        return expr

    def parse_not(self) -> Expr:
        if self._peek().kind == "OP_NOT":
            tok = self._advance()
            self._enter_depth(tok)
            try:
                return UnaryExpr("not", self.parse_not(), tok.line)
            finally:
                self.depth -= 1
        return self.parse_cmp()

    def parse_cmp(self) -> Expr:
        expr = self.parse_add()
        if self._peek().kind in _CMP_KINDS:
            tok = self._advance()
            right = self.parse_add()
            if self._peek().kind in _CMP_KINDS:
                bad = self._peek()
                raise LangSyntaxError("comparisons cannot be chained", bad.line, bad.col)
            expr = BinaryExpr(str(tok.value), expr, right, tok.line)
        return expr

    def parse_add(self) -> Expr:
        expr = self.parse_mul()
        while self._peek().kind in {"OP_ADD", "OP_SUB"}:
            tok = self._advance()
            expr = BinaryExpr(str(tok.value), expr, self.parse_mul(), tok.line)
        return expr

    def parse_mul(self) -> Expr:
        expr = self.parse_unary()
        while self._peek().kind in {"OP_MUL", "OP_DIV", "OP_MOD"}:
            tok = self._advance()
            expr = BinaryExpr(str(tok.value), expr, self.parse_unary(), tok.line)
        return expr

    def parse_unary(self) -> Expr:
        if self._peek().kind == "OP_SUB":
            tok = self._advance()
            self._enter_depth(tok)
            try:
                return UnaryExpr("neg", self.parse_unary(), tok.line)
            finally:
                self.depth -= 1
        return self.parse_postfix()

    def parse_postfix(self) -> Expr:
        expr = self.parse_atom()
        while True:
            nxt = self._peek()
            if nxt.kind == "LBRACKET":
                self._advance()
                idx = self.parse_expr()
                self._expect("RBRACKET", "expected ']' after index expression")
                expr = IndexExpr(expr, idx, nxt.line)
            elif nxt.kind == "LPAREN":
                if not isinstance(expr, VarExpr):
                    raise LangSyntaxError("only named functions can be called", nxt.line, nxt.col)
                self._advance()
                args: list[Expr] = []
                if self._peek().kind != "RPAREN":
                    while True:
                        args.append(self.parse_expr())
                        if self._peek().kind == "COMMA":
                            self._advance()
                            continue
                        break
                self._expect("RPAREN", "expected ')' after arguments")
                expr = CallExpr(expr.name, tuple(args), expr.line)
            else:
                return expr

    def parse_atom(self) -> Expr:
        tok = self._peek()
        if tok.kind in {"INT", "STR", "BOOL", "NULL"}:
            self._advance()
            return Literal(tok.value, tok.line)
        if tok.kind == "IDENT":
            self._advance()
            return VarExpr(str(tok.value), tok.line)
        if tok.kind == "LPAREN":
            self._advance()
            self._enter_depth(tok)
            try:
                inner = self.parse_expr()
                self._expect("RPAREN", "expected ')'")
                return inner
            finally:
                self.depth -= 1
        if tok.kind == "LBRACKET":
            self._advance()
            self._enter_depth(tok)
            try:
                items: list[Expr] = []
                if self._peek().kind != "RBRACKET":
                    while True:
                        items.append(self.parse_expr())
                        if self._peek().kind == "COMMA":
                            self._advance()
                            continue
                        break
                self._expect("RBRACKET", "expected ']' after list literal")
                return ListLiteral(tuple(items), tok.line)
            finally:
                self.depth -= 1
        raise LangSyntaxError(f"unexpected token {tok.kind} ({tok.value!r})", tok.line, tok.col)


def parse(tokens: list[Token], cfg: VariantConfig) -> Program:
    """Parse tokens for cfg into a Program AST."""
    try:
        return Parser(tokens, cfg).parse_program()
    except (RecursionError, ValueError, MemoryError) as exc:
        raise LangSyntaxError(f"parse error: {exc}") from exc
