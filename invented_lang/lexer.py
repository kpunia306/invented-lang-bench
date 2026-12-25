"""Variant-driven tokenizer for the invented language."""

from dataclasses import dataclass

from .errors import LangSyntaxError
from .variant import VariantConfig

_ESCAPES = {'"': '"', "\\": "\\", "n": "\n", "t": "\t"}
_COMPOUND_ASSIGN = ("+=", "-=", "*=", "/=", "%=")
MAX_INT_DIGITS = 1000


@dataclass(frozen=True)
class Token:
    """Single lexical token with 1-based line and column."""

    kind: str
    value: object
    line: int
    col: int


def _build_word_map(cfg: VariantConfig) -> dict[str, tuple[str, object]]:
    words: dict[str, tuple[str, object]] = {
        cfg.kw_var: ("KW_VAR", cfg.kw_var),
        cfg.kw_fn: ("KW_FN", cfg.kw_fn),
        cfg.kw_return: ("KW_RETURN", cfg.kw_return),
        cfg.kw_if: ("KW_IF", cfg.kw_if),
        cfg.kw_else: ("KW_ELSE", cfg.kw_else),
        cfg.kw_while: ("KW_WHILE", cfg.kw_while),
        cfg.kw_true: ("BOOL", True),
        cfg.kw_false: ("BOOL", False),
        "null": ("NULL", None),
    }
    if cfg.block_mode == "keywords":
        words[cfg.block_open] = ("BLOCK_OPEN", cfg.block_open)
        words[cfg.block_close] = ("BLOCK_CLOSE", cfg.block_close)
    op_roles = (
        ("OP_AND", cfg.op_and, "and"),
        ("OP_OR", cfg.op_or, "or"),
        ("OP_NOT", cfg.op_not, "not"),
        ("OP_EQ", cfg.op_eq, "=="),
        ("OP_NE", cfg.op_ne, "!="),
        ("OP_DIV", cfg.op_div, "/"),
        ("OP_MOD", cfg.op_mod, "%"),
    )
    for kind, lexeme, canonical in op_roles:
        if lexeme.isidentifier():
            words[lexeme] = (kind, canonical)
    return words


def _build_symbol_table(cfg: VariantConfig) -> list[tuple[str, str, str]]:
    table: list[tuple[str, str, str]] = [
        ("->", "ARROW", "->"),
        ("<=", "OP_LE", "<="),
        (">=", "OP_GE", ">="),
        ("<", "OP_LT", "<"),
        (">", "OP_GT", ">"),
        ("+", "OP_ADD", "+"),
        ("-", "OP_SUB", "-"),
        ("*", "OP_MUL", "*"),
        ("=", "ASSIGN", "="),
        ("(", "LPAREN", "("),
        (")", "RPAREN", ")"),
        ("[", "LBRACKET", "["),
        ("]", "RBRACKET", "]"),
        (",", "COMMA", ","),
        (":", "COLON", ":"),
        ("{", "LBRACE", "{"),
        ("}", "RBRACE", "}"),
    ]
    symbolic_ops = (
        (cfg.op_eq, "OP_EQ", "=="),
        (cfg.op_ne, "OP_NE", "!="),
        (cfg.op_and, "OP_AND", "and"),
        (cfg.op_or, "OP_OR", "or"),
        (cfg.op_not, "OP_NOT", "not"),
        (cfg.op_div, "OP_DIV", "/"),
        (cfg.op_mod, "OP_MOD", "%"),
    )
    for lexeme, kind, canonical in symbolic_ops:
        if not lexeme.isidentifier():
            table.append((lexeme, kind, canonical))
    table.sort(key=lambda item: len(item[0]), reverse=True)
    return table


def tokenize(source: str, cfg: VariantConfig) -> list[Token]:
    """Tokenize source text according to cfg, raising LangSyntaxError on invalid syntax."""
    try:
        return _tokenize_inner(source, cfg)
    except LangSyntaxError:
        raise
    except (ValueError, MemoryError, RecursionError) as exc:
        raise LangSyntaxError(f"lexer error: {exc}") from exc


def _tokenize_inner(source: str, cfg: VariantConfig) -> list[Token]:
    text = source.replace("\r\n", "\n").replace("\r", "\n")
    word_map = _build_word_map(cfg)
    symbols = _build_symbol_table(cfg)
    inactive_syms = {
        sym
        for sym in ("===", "==", "!=", "<>", "&&", "||", "!", "/", "%")
        if sym not in {cfg.op_eq, cfg.op_ne, cfg.op_and, cfg.op_or, cfg.op_not, cfg.op_div, cfg.op_mod}
    }
    all_symbols: list[tuple[str, str | None, str | None]] = [(s, k, c) for s, k, c in symbols]
    all_symbols.extend((s, None, None) for s in inactive_syms)
    all_symbols.sort(key=lambda item: len(item[0]), reverse=True)

    tokens: list[Token] = []
    indent_stack = [0]
    nesting = 0
    at_line_start = True
    pos, n, line, col = 0, len(text), 1, 1

    while pos < n:
        if at_line_start and nesting == 0:
            indent = 0
            while pos < n and text[pos] == " ":
                pos += 1
                col += 1
                indent += 1
            if pos < n and text[pos] == "\t":
                if cfg.block_mode == "indent":
                    raise LangSyntaxError("tabs are not allowed in indentation", line, col)
                while pos < n and text[pos] in " \t":
                    pos += 1
                    col += 1
            if pos >= n:
                break
            if text[pos] == "\n":
                pos += 1
                line += 1
                col = 1
                continue
            if text.startswith(cfg.comment_prefix, pos):
                while pos < n and text[pos] != "\n":
                    pos += 1
                if pos < n:
                    pos += 1
                    line += 1
                    col = 1
                continue
            if cfg.block_mode == "indent":
                if indent > indent_stack[-1]:
                    indent_stack.append(indent)
                    tokens.append(Token("INDENT", indent, line, 1))
                elif indent < indent_stack[-1]:
                    while indent < indent_stack[-1]:
                        indent_stack.pop()
                        tokens.append(Token("DEDENT", indent, line, 1))
                    if indent != indent_stack[-1]:
                        raise LangSyntaxError("inconsistent indentation", line, 1)
            at_line_start = False

        if text[pos] in " \t":
            pos += 1
            col += 1
            continue
        if text[pos] == "\n":
            nl_line, nl_col = line, col
            pos += 1
            line += 1
            col = 1
            if nesting == 0:
                tokens.append(Token("NEWLINE", "\n", nl_line, nl_col))
                at_line_start = True
            continue
        if text.startswith(cfg.comment_prefix, pos):
            while pos < n and text[pos] != "\n":
                pos += 1
                col += 1
            continue
        if cfg.comment_prefix != "//" and text.startswith("//", pos):
            raise LangSyntaxError(f"unexpected '//' (comments start with {cfg.comment_prefix!r})", line, col)

        start_line, start_col = line, col
        ch = text[pos]

        if ch == '"':
            pos += 1
            col += 1
            chars: list[str] = []
            while pos < n and text[pos] != '"':
                c = text[pos]
                if c == "\n":
                    raise LangSyntaxError("unterminated string literal", start_line, start_col)
                if c == "\\":
                    pos += 1
                    col += 1
                    if pos >= n or text[pos] not in _ESCAPES:
                        bad = text[pos] if pos < n else "EOF"
                        raise LangSyntaxError(f"invalid string escape '\\{bad}'", line, col)
                    chars.append(_ESCAPES[text[pos]])
                    pos += 1
                    col += 1
                else:
                    chars.append(c)
                    pos += 1
                    col += 1
            if pos >= n:
                raise LangSyntaxError("unterminated string literal", start_line, start_col)
            pos += 1
            col += 1
            tokens.append(Token("STR", "".join(chars), start_line, start_col))
            continue

        if ch.isdigit():
            end = pos
            while end < n and text[end].isdigit():
                end += 1
            if end < n and (text[end].isalpha() or text[end] in "._"):
                raise LangSyntaxError("floats and alphanumeric numbers are not supported", start_line, start_col)
            if end - pos > MAX_INT_DIGITS:
                raise LangSyntaxError(f"integer literal exceeds {MAX_INT_DIGITS} digits", start_line, start_col)
            try:
                int_val = int(text[pos:end])
            except ValueError as exc:
                raise LangSyntaxError(f"invalid integer literal: {exc}", start_line, start_col) from exc
            tokens.append(Token("INT", int_val, start_line, start_col))
            col += end - pos
            pos = end
            continue

        if ch.isalpha() or ch == "_":
            end = pos
            while end < n and (text[end].isalnum() or text[end] == "_"):
                end += 1
            word = text[pos:end]
            kind, val = word_map.get(word, ("IDENT", word))
            tokens.append(Token(kind, val, start_line, start_col))
            col += end - pos
            pos = end
            continue

        for bad_assign in _COMPOUND_ASSIGN:
            if text.startswith(bad_assign, pos):
                raise LangSyntaxError(f"compound assignment '{bad_assign}' is not supported", start_line, start_col)

        if ch == ".":
            raise LangSyntaxError("unexpected '.' (floats and dot/method syntax are not supported)", start_line, start_col)
        if ch == ";":
            raise LangSyntaxError("unexpected ';'", start_line, start_col)

        for sym, kind, canonical in all_symbols:
            if text.startswith(sym, pos):
                if kind is None or canonical is None:
                    raise LangSyntaxError(f"operator {sym!r} is not valid in variant {cfg.variant_id}", start_line, start_col)
                if sym in {"(", "["}:
                    nesting += 1
                elif sym in {")", "]"} and nesting > 0:
                    nesting -= 1
                tokens.append(Token(kind, canonical, start_line, start_col))
                pos += len(sym)
                col += len(sym)
                break
        else:
            raise LangSyntaxError(f"unexpected character {ch!r}", start_line, start_col)

    if tokens and tokens[-1].kind != "NEWLINE" and nesting == 0:
        tokens.append(Token("NEWLINE", "\n", line, col))
    while len(indent_stack) > 1:
        indent_stack.pop()
        tokens.append(Token("DEDENT", 0, line, col))
    tokens.append(Token("EOF", "", line, col))
    return tokens
