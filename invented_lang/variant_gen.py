"""Deterministic collision-safe language variant generator."""

import random
from typing import Iterable

from .variant import VariantConfig

TASK_RESERVED_NAMES: frozenset[str] = frozenset(
    {
        "i",
        "j",
        "k",
        "n",
        "m",
        "x",
        "y",
        "a",
        "b",
        "c",
        "s",
        "xs",
        "ys",
        "res",
        "out",
        "ans",
        "total",
        "count",
        "hits",
        "idx",
        "arr",
        "lst",
        "item",
        "val",
        "flag",
        "found",
        "ok",
        "solve",
        "main",
        "helper",
        "limit",
        "target",
        "nums",
        "words",
        "seen",
        "step_trace",
        "trace_halves",
        "lo",
        "hi",
        "mid",
        "acc",
        "cur",
        "prev",
        "nxt",
        "left",
        "right",
        "row",
        "col",
        "grid",
        "name",
        "line",
        "text",
        "tmp",
        "result",
        "output",
        "branch",
        "cond",
        "other",
        "best",
        "bin_search",
        "bounded_evens",
        "cnt",
        "collatz_steps",
        "contains",
        "count_in_range",
        "count_matches",
        "div_parts",
        "fib_seq",
        "find_seq",
        "gcd_val",
        "is_palindrome",
        "is_sorted",
        "keep_above",
        "lines",
        "max_val",
        "merge_sorted",
        "pat",
        "q",
        "r",
        "reverse_list",
        "rle_pairs",
        "row_pos_sums",
        "second",
        "second_largest",
        "steps",
        "sum_pos",
        "tag_numbers",
        "take_prefix",
        "unique_items",
    }
)

_KW_POOLS: dict[str, tuple[str, ...]] = {
    "kw_var": ("bind", "stow", "keep", "make", "hold", "slot", "grab", "store"),
    "kw_fn": ("func", "proc", "task", "rule", "opfn", "subr", "defn", "routine"),
    "kw_return": ("give", "yield", "reply", "send", "ret", "deliver", "produce", "handback"),
    "kw_if": ("when", "suppose", "checkif", "ifso", "branchif", "condif", "guard", "incase"),
    "kw_else": ("otherwise", "elsewise", "fallback", "orelse", "altwise", "altcase"),
    "kw_while": ("whilst", "during", "spin", "aslong", "repeat", "loopwhile", "cycle"),
    "kw_print": ("emit", "show", "echo", "say", "writeout", "display", "putline", "announce"),
    "kw_true": ("verity", "truth", "aye", "affirm", "yesval", "onval", "tval"),
    "kw_false": ("falsity", "untruth", "nay", "deny", "noval", "offval", "fval"),
}

_BUILTIN_POOLS: dict[str, tuple[str, ...]] = {
    "fn_len": ("extent", "measure", "span", "width", "tally"),
    "fn_push": ("tack", "append_item", "enq", "adjoin", "stash"),
    "fn_slice": ("crop", "subseq", "carve", "excerpt", "window"),
    "fn_str": ("totext", "as_str", "stringify", "fmt_val", "render_str"),
    "fn_int": ("tonum", "parse_int", "to_int", "decode_num", "as_int"),
    "fn_read_line": ("pull_line", "fetch_line", "readln", "intake_line", "grab_line"),
    "fn_read_int": ("pull_num", "fetch_num", "readnum", "intake_int", "grab_num"),
}

_WORD_OP_POOLS: dict[str, tuple[str, ...]] = {
    "op_and": ("both", "conj", "andalso", "allof"),
    "op_or": ("either", "disj", "altor", "anyof"),
    "op_not": ("flip", "negate", "invert", "untrue"),
    "op_eq": ("eq", "same", "equals"),
    "op_ne": ("neq", "diff", "unequal"),
    "op_div": ("div", "idiv", "quot"),
    "op_mod": ("mod", "rem", "modulo"),
}

_EQ_POOL = ("==", "===", "eq", "same", "equals")
_NE_POOL = ("!=", "<>", "neq", "diff", "unequal")
_DIV_POOL = ("/", "div", "idiv", "quot")
_MOD_POOL = ("%", "mod", "rem", "modulo")

_BLOCK_WORD_PAIRS: tuple[tuple[str, str], ...] = (
    ("begin", "end"),
    ("do", "done"),
    ("start", "stop"),
)

_FIXED_BUILTINS = {
    "fn_len": "len",
    "fn_push": "push",
    "fn_slice": "slice",
    "fn_str": "str",
    "fn_int": "int",
    "fn_read_line": "read_line",
    "fn_read_int": "read_int",
}


def _pick_unique(rng: random.Random, pool: tuple[str, ...], used: set[str], role: str) -> str:
    choices = [w for w in pool if w not in used]
    if not choices:
        raise RuntimeError(f"No collision-free candidate left for {role}")
    chosen = rng.choice(choices)
    used.add(chosen)
    return chosen


def _pick_op_token(rng: random.Random, pool: tuple[str, ...], used: set[str], role: str) -> str:
    choices = [w for w in pool if not w.isidentifier() or w not in used]
    if not choices:
        raise RuntimeError(f"No collision-free operator left for {role}")
    chosen = rng.choice(choices)
    if chosen.isidentifier():
        used.add(chosen)
    return chosen


def generate_variant(
    seed: int,
    difficulty: str = "hard",
    *,
    extra_reserved: Iterable[str] = (),
    overrides: dict[str, str] | None = None,
) -> VariantConfig:
    """Deterministically generate a collision-free VariantConfig from seed and difficulty."""
    if difficulty not in {"easy", "hard"}:
        raise ValueError(f"difficulty must be 'easy' or 'hard', got {difficulty!r}")

    rng = random.Random(f"{difficulty}:{seed}")
    used: set[str] = set(TASK_RESERVED_NAMES) | set(extra_reserved) | {"null"}
    ov = dict(overrides or {})

    for val in ov.values():
        if val.isidentifier():
            used.add(val)

    if difficulty == "easy":
        used.update(_FIXED_BUILTINS.values())
        easy_sets = [
            pair
            for pair in (("and", "or", "not"), ("both", "either", "flip"))
            if all(w not in used for w in pair)
        ]
        if easy_sets and not any(k in ov for k in ("op_and", "op_or", "op_not")):
            d_and, d_or, d_not = rng.choice(easy_sets)
            ov["op_and"], ov["op_or"], ov["op_not"] = d_and, d_or, d_not
            used.update((d_and, d_or, d_not))
        else:
            fallback_pools = {
                "op_and": ("and",) + _WORD_OP_POOLS["op_and"],
                "op_or": ("or",) + _WORD_OP_POOLS["op_or"],
                "op_not": ("not",) + _WORD_OP_POOLS["op_not"],
            }
            for k in ("op_and", "op_or", "op_not"):
                if k not in ov:
                    ov[k] = _pick_unique(rng, fallback_pools[k], used, k)
        builtins = dict(_FIXED_BUILTINS)
        comment_prefix = ov.get("comment_prefix", "#")
        block_mode = ov.get("block_mode", rng.choice(["braces", "indent"]))
        assign_order = ov.get("assign_order", "target_first")
        builtin_arg_order = ov.get("builtin_arg_order", "target_first")
        op_eq = ov.get("op_eq", "==")
        op_ne = ov.get("op_ne", "!=")
        op_div = ov.get("op_div", "/")
        op_mod = ov.get("op_mod", "%")
    else:
        comment_prefix = ov.get("comment_prefix", rng.choice(["#", "//", ";;", "%%"]))
        block_mode = ov.get("block_mode", rng.choice(["braces", "indent", "keywords"]))
        assign_order = ov.get("assign_order", rng.choice(["target_first", "value_first"]))
        builtin_arg_order = ov.get("builtin_arg_order", rng.choice(["target_first", "value_first"]))

        op_eq = ov["op_eq"] if "op_eq" in ov else _pick_op_token(rng, _EQ_POOL, used, "op_eq")
        op_ne = ov["op_ne"] if "op_ne" in ov else _pick_op_token(rng, _NE_POOL, used, "op_ne")
        op_div = ov["op_div"] if "op_div" in ov else _pick_op_token(rng, _DIV_POOL, used, "op_div")
        op_mod = ov["op_mod"] if "op_mod" in ov else _pick_op_token(rng, _MOD_POOL, used, "op_mod")

        if not all(k in ov for k in ("op_and", "op_or", "op_not")):
            word_ops_avail = all(any(w not in used for w in _WORD_OP_POOLS[k]) for k in ("op_and", "op_or", "op_not") if k not in ov)
            use_symbols = (not word_ops_avail) or rng.choice([True, False])
            if use_symbols:
                ov.setdefault("op_and", "&&")
                ov.setdefault("op_or", "||")
                ov.setdefault("op_not", "!")
            else:
                for k in ("op_and", "op_or", "op_not"):
                    if k not in ov:
                        ov[k] = _pick_unique(rng, _WORD_OP_POOLS[k], used, k)

        builtins = {
            role: ov[role] if role in ov else _pick_unique(rng, pool, used, role)
            for role, pool in _BUILTIN_POOLS.items()
        }

    if block_mode == "keywords":
        if "block_open" in ov and "block_close" in ov:
            block_open, block_close = ov["block_open"], ov["block_close"]
        else:
            avail_pairs = [(o, c) for o, c in _BLOCK_WORD_PAIRS if o not in used and c not in used]
            if not avail_pairs:
                raise RuntimeError("No collision-free block delimiter pair left")
            block_open, block_close = rng.choice(avail_pairs)
            used.update((block_open, block_close))
    elif block_mode == "braces":
        block_open, block_close = "{", "}"
    else:
        block_open, block_close = ":", ""

    kws = {
        role: ov[role] if role in ov else _pick_unique(rng, pool, used, role)
        for role, pool in _KW_POOLS.items()
    }

    return VariantConfig(
        variant_id=f"{difficulty}-{seed}",
        difficulty=difficulty,
        comment_prefix=comment_prefix,
        block_mode=block_mode,
        block_open=block_open,
        block_close=block_close,
        assign_order=assign_order,
        builtin_arg_order=builtin_arg_order,
        kw_var=kws["kw_var"],
        kw_fn=kws["kw_fn"],
        kw_return=kws["kw_return"],
        kw_if=kws["kw_if"],
        kw_else=kws["kw_else"],
        kw_while=kws["kw_while"],
        kw_print=kws["kw_print"],
        kw_true=kws["kw_true"],
        kw_false=kws["kw_false"],
        op_and=ov["op_and"],
        op_or=ov["op_or"],
        op_not=ov["op_not"],
        op_eq=op_eq,
        op_ne=op_ne,
        op_div=op_div,
        op_mod=op_mod,
        fn_len=builtins["fn_len"],
        fn_push=builtins["fn_push"],
        fn_slice=builtins["fn_slice"],
        fn_str=builtins["fn_str"],
        fn_int=builtins["fn_int"],
        fn_read_line=builtins["fn_read_line"],
        fn_read_int=builtins["fn_read_int"],
    )
