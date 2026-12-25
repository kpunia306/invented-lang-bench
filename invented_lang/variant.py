"""Variant configuration schema and canonical Base / pilot presets."""

from dataclasses import dataclass


@dataclass(frozen=True)
class VariantConfig:
    """Syntax, keyword, operator, and built-in mapping for one language variant."""

    variant_id: str
    difficulty: str
    comment_prefix: str
    block_mode: str  # "braces" | "indent" | "keywords"
    block_open: str
    block_close: str
    assign_order: str  # "target_first" | "value_first"
    builtin_arg_order: str  # "target_first" | "value_first"
    kw_var: str
    kw_fn: str
    kw_return: str
    kw_if: str
    kw_else: str
    kw_while: str
    kw_print: str
    kw_true: str
    kw_false: str
    op_and: str
    op_or: str
    op_not: str
    op_eq: str
    op_ne: str
    op_div: str
    op_mod: str
    fn_len: str
    fn_push: str
    fn_slice: str
    fn_str: str
    fn_int: str
    fn_read_line: str
    fn_read_int: str

    def __post_init__(self) -> None:
        self.validate()

    def word_tokens(self) -> dict[str, str]:
        """Return all identifier-shaped syntax/builtin words mapped to their role."""
        candidates = {
            "kw_var": self.kw_var,
            "kw_fn": self.kw_fn,
            "kw_return": self.kw_return,
            "kw_if": self.kw_if,
            "kw_else": self.kw_else,
            "kw_while": self.kw_while,
            "kw_print": self.kw_print,
            "kw_true": self.kw_true,
            "kw_false": self.kw_false,
            "fn_len": self.fn_len,
            "fn_push": self.fn_push,
            "fn_slice": self.fn_slice,
            "fn_str": self.fn_str,
            "fn_int": self.fn_int,
            "fn_read_line": self.fn_read_line,
            "fn_read_int": self.fn_read_int,
        }
        if self.block_mode == "keywords":
            candidates["block_open"] = self.block_open
            candidates["block_close"] = self.block_close
        for role, op in (
            ("op_and", self.op_and),
            ("op_or", self.op_or),
            ("op_not", self.op_not),
            ("op_eq", self.op_eq),
            ("op_ne", self.op_ne),
            ("op_div", self.op_div),
            ("op_mod", self.op_mod),
        ):
            if op.isidentifier():
                candidates[role] = op
        return candidates

    def reserved_words(self) -> set[str]:
        """Return all reserved keyword, block, word-operator, and built-in names."""
        return set(self.word_tokens().values()) | {"null"}

    def builtin_names(self) -> set[str]:
        """Return built-in callable names that user code cannot redeclare."""
        return {
            self.kw_print,
            self.fn_len,
            self.fn_push,
            self.fn_slice,
            self.fn_str,
            self.fn_int,
            self.fn_read_line,
            self.fn_read_int,
        }

    def validate(self) -> None:
        """Verify structural invariants and pairwise disjointness of variant tokens."""
        if self.comment_prefix not in {"#", "//", ";;", "%%"}:
            raise ValueError(f"Unsupported comment_prefix: {self.comment_prefix!r}")
        if self.block_mode not in {"braces", "indent", "keywords"}:
            raise ValueError(f"Unsupported block_mode: {self.block_mode!r}")
        if self.assign_order not in {"target_first", "value_first"}:
            raise ValueError(f"Unsupported assign_order: {self.assign_order!r}")
        if self.builtin_arg_order not in {"target_first", "value_first"}:
            raise ValueError(f"Unsupported builtin_arg_order: {self.builtin_arg_order!r}")
        if self.block_mode == "keywords":
            if not self.block_open.isidentifier() or not self.block_close.isidentifier():
                raise ValueError("Keyword block delimiters must be valid identifiers")
        words = self.word_tokens()
        seen: dict[str, str] = {}
        for role, word in words.items():
            if not word.isidentifier():
                raise ValueError(f"{role} must be a valid identifier, got {word!r}")
            if word == "null":
                raise ValueError(f"{role} cannot reuse reserved literal 'null'")
            if word in seen:
                raise ValueError(f"Collision between {seen[word]} and {role}: {word!r}")
            seen[word] = role


BASE_VARIANT = VariantConfig(
    variant_id="base",
    difficulty="base",
    comment_prefix="#",
    block_mode="braces",
    block_open="{",
    block_close="}",
    assign_order="target_first",
    builtin_arg_order="target_first",
    kw_var="let",
    kw_fn="fn",
    kw_return="return",
    kw_if="if",
    kw_else="else",
    kw_while="while",
    kw_print="print",
    kw_true="true",
    kw_false="false",
    op_and="and",
    op_or="or",
    op_not="not",
    op_eq="==",
    op_ne="!=",
    op_div="/",
    op_mod="%",
    fn_len="len",
    fn_push="push",
    fn_slice="slice",
    fn_str="str",
    fn_int="int",
    fn_read_line="read_line",
    fn_read_int="read_int",
)

HARD_MANUAL_01 = VariantConfig(
    variant_id="hard-manual-01",
    difficulty="hard",
    comment_prefix=";;",
    block_mode="keywords",
    block_open="begin",
    block_close="end",
    assign_order="value_first",
    builtin_arg_order="value_first",
    kw_var="stow",
    kw_fn="proc",
    kw_return="yield",
    kw_if="when",
    kw_else="otherwise",
    kw_while="whilst",
    kw_print="emit",
    kw_true="verity",
    kw_false="falsity",
    op_and="&&",
    op_or="||",
    op_not="!",
    op_eq="eq",
    op_ne="<>",
    op_div="div",
    op_mod="mod",
    fn_len="extent",
    fn_push="tack",
    fn_slice="crop",
    fn_str="totext",
    fn_int="tonum",
    fn_read_line="pull_line",
    fn_read_int="pull_num",
)
