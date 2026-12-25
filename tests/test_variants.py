"""Phase 2 tests: variant determinism, collision safety, spec rendering, and combination fuzzing."""

import itertools
import random
import unittest

from invented_lang import (
    BASE_VARIANT,
    HARD_MANUAL_01,
    SpecLangError,
    TASK_RESERVED_NAMES,
    canonical_eq,
    collect_identifiers,
    generate_variant,
    parse,
    render_ast,
    render_base_source,
    render_spec,
    run_source,
    tokenize,
)
from invented_lang.ast_nodes import (
    AssignStmt,
    BinaryExpr,
    CallExpr,
    Expr,
    ExprStmt,
    IndexExpr,
    ListLiteral,
    Literal,
    Program,
    UnaryExpr,
    VarExpr,
)

REFERENCE_PROGRAM = r"""
# Comprehensive Base reference program across all Phase 1/2 language features
let global_base = 100

fn fail_div() {
    return 1 / 0
}

fn fact(n) {
    if n <= 1 {
        return 1
    } else {
        return n * fact(n - 1)
    }
}

fn bare_ret() {
    let tmp = 1
    return
}

fn verify_all(xs) {
    let nums = [
        1,
        2,
        3
    ]
    let nums[1] = 20
    push(nums, 4)
    let r = push(xs, 99)
    let grid = [[1, 2], [3, 4]]
    let grid[0][1] = 88

    let line_in = read_line()
    let num_in = read_int()

    let calc = (1 + 2) * 3 - (5 - 2)
    let neg_calc = -(-4) + (-7 / 2) + (-7 % 2)
    let cond_ok = (false and fail_div() == 1) == false and (true or fail_div() == 1)
    let not_ok = (not (1 == 2)) and ((not true) == false)

    if cond_ok and not_ok {
        let branch = "ok"
    } else {
        let branch = "bad"
    }

    let i = 0
    let acc = 0
    while i < len(nums) {
        if nums[i] % 2 == 0 {
            let acc = acc + nums[i]
        } else {
            let acc = acc + 1
        }
        let i = i + 1
    }

    print(line_in, num_in + 10, int("-12") + 2)
    print(r, xs, nums, grid, slice(nums, 1, 3), slice("abcdef", 2, 10))
    print(str([1, "a\"b\nc", true, null]), calc, neg_calc, branch, bare_ret(), global_base)
    return [fact(5), acc, len("hi"), 1 == true, "1" == 1, [1, 2] == [1, 2]]
}
"""

EXPECTED_STDOUT = (
    "alice 5 -10\n"
    "null [10, 20, 30, 99] [1, 20, 3, 4] [[1, 88], [3, 4]] [20, 3] cdef\n"
    r'[1, "a\"b\nc", true, null]' + " 6 1 ok null 100\n"
)
EXPECTED_RETURN = [120, 26, 2, False, False, True]
REF_IDENTIFIERS = collect_identifiers(parse(tokenize(REFERENCE_PROGRAM, BASE_VARIANT), BASE_VARIANT)) - BASE_VARIANT.builtin_names()


def _extract_quick_example(spec_text: str) -> str:
    section = spec_text.split("## 7. Quick Example\n```", 1)[1]
    return section.split("\n```", 1)[0].lstrip("\n")


class VariantGeneratorTests(unittest.TestCase):
    def test_seed_determinism(self) -> None:
        for diff in ("easy", "hard"):
            v1 = generate_variant(42, diff)
            v2 = generate_variant(42, diff)
            v3 = generate_variant(43, diff)
            self.assertEqual(v1, v2)
            self.assertNotEqual(v1, v3)
            self.assertEqual(render_spec(v1), render_spec(v2))

    def test_collision_free_and_easy_fixed_builtins(self) -> None:
        for seed in range(50):
            easy = generate_variant(seed, "easy")
            self.assertEqual(
                (easy.fn_len, easy.fn_push, easy.fn_slice, easy.fn_str, easy.fn_int, easy.fn_read_line, easy.fn_read_int),
                ("len", "push", "slice", "str", "int", "read_line", "read_int"),
            )
            self.assertEqual(easy.comment_prefix, "#")
            self.assertEqual(easy.assign_order, "target_first")
            self.assertEqual(easy.builtin_arg_order, "target_first")
            self.assertEqual(easy.reserved_words() & TASK_RESERVED_NAMES, set())

            hard = generate_variant(seed, "hard")
            self.assertEqual(hard.reserved_words() & TASK_RESERVED_NAMES, set())

        avoid = generate_variant(7, "hard", extra_reserved={"stow", "proc", "extent"})
        self.assertNotIn("stow", avoid.reserved_words())
        self.assertNotIn("proc", avoid.reserved_words())
        self.assertNotIn("extent", avoid.reserved_words())

    def test_spec_rendering_and_quick_example_execution(self) -> None:
        for seed in range(10):
            for diff in ("easy", "hard"):
                cfg = generate_variant(seed, diff)
                spec = render_spec(cfg)
                self.assertNotIn("{{", spec)
                self.assertNotIn("}}", spec)
                self.assertLess(len(spec), 4200)
                example_code = _extract_quick_example(spec)
                res = run_source(example_code, cfg, entry_fn="trace_halves", call_args=[6])
                self.assertEqual(res.stdout, "6\n3\n2\n1\ndone 4 [6, 3]\n")
                self.assertTrue(canonical_eq(res.return_value, [6, 3, 2, 1]))

    def test_spec_defines_every_keyword_in_words_and_no_ifnot(self) -> None:
        from invented_lang.variant_gen import _KW_POOLS

        self.assertNotIn("ifnot", _KW_POOLS["kw_else"])
        variants = [BASE_VARIANT, HARD_MANUAL_01]
        variants.extend(generate_variant(s, "easy") for s in range(25))
        variants.extend(generate_variant(s, "hard") for s in range(25))
        for cfg in variants:
            self.assertNotEqual(cfg.kw_else, "ifnot")
            spec = render_spec(cfg)
            self.assertLess(len(spec), 4200)
            self.assertIn("Top-level statements run directly", spec)
            self.assertIn("no `main` function is called automatically", spec)
            body_lines = spec.split("## 7. Quick Example", 1)[0].splitlines()
            checks = [
                ("kw_var", f"`{cfg.kw_var}`", ("declaration", "assignment")),
                ("kw_true", f"`{cfg.kw_true}`", ("boolean true",)),
                ("kw_false", f"`{cfg.kw_false}`", ("boolean false",)),
                ("kw_if", f"`{cfg.kw_if}`", ("conditional", "branch")),
                ("kw_else", f"`{cfg.kw_else}`", ("`else` branch", "falsy")),
                ("kw_while", f"`{cfg.kw_while}`", ("`while` loop",)),
                ("kw_fn", f"`{cfg.kw_fn}`", ("function definition",)),
                ("kw_return", f"`{cfg.kw_return}`", ("return",)),
                ("kw_print", f"`{cfg.kw_print}(a, ...)`", ("print/output",)),
            ]
            for role, token_pat, meanings in checks:
                matched = any(
                    token_pat in line and any(m in line for m in meanings)
                    for line in body_lines
                )
                self.assertTrue(matched, msg=f"{cfg.variant_id} missing word definition for {role}={token_pat}")


class VariantExecutionAndFuzzTests(unittest.TestCase):
    def _assert_runs_reference(self, cfg, roundtrip_check: bool = True) -> None:
        rendered = render_base_source(REFERENCE_PROGRAM, cfg)
        res = run_source(
            rendered,
            cfg,
            stdin_lines=["alice", " -5 \n"],
            entry_fn="verify_all",
            call_args=[[10, 20, 30]],
        )
        self.assertEqual(res.stdout, EXPECTED_STDOUT, msg=f"variant={cfg.variant_id}\n{rendered}")
        self.assertTrue(
            canonical_eq(res.return_value, EXPECTED_RETURN),
            msg=f"variant={cfg.variant_id} got={res.return_value!r}\n{rendered}",
        )
        if roundtrip_check:
            ast2 = parse(tokenize(rendered, cfg), cfg)
            rendered2 = render_ast(ast2, cfg, source_cfg=cfg)
            self.assertEqual(rendered2, rendered, msg=f"roundtrip mismatch on {cfg.variant_id}")

    def test_ten_plus_seeded_variants_and_presets(self) -> None:
        variants = [BASE_VARIANT, HARD_MANUAL_01]
        variants.extend(generate_variant(s, "easy") for s in range(10))
        variants.extend(generate_variant(s, "hard") for s in range(10))
        for cfg in variants:
            with self.subTest(variant=cfg.variant_id):
                self._assert_runs_reference(cfg)

    def test_cartesian_combination_fuzz(self) -> None:
        op_sets = {
            "words": {
                "op_and": "both",
                "op_or": "either",
                "op_not": "flip",
                "op_eq": "eq",
                "op_ne": "neq",
                "op_div": "div",
                "op_mod": "mod",
            },
            "symbols": {
                "op_and": "&&",
                "op_or": "||",
                "op_not": "!",
                "op_eq": "===",
                "op_ne": "<>",
                "op_div": "/",
                "op_mod": "%",
            },
        }
        combos = itertools.product(
            ("braces", "indent", "keywords"),
            ("target_first", "value_first"),
            ("target_first", "value_first"),
            ("words", "symbols"),
            ("#", "//", ";;", "%%"),
        )
        count = 0
        for idx, (block_mode, assign_order, builtin_order, op_kind, comment_prefix) in enumerate(combos):
            count += 1
            overrides = {
                "block_mode": block_mode,
                "assign_order": assign_order,
                "builtin_arg_order": builtin_order,
                "comment_prefix": comment_prefix,
                **op_sets[op_kind],
            }
            if block_mode == "keywords":
                overrides["block_open"], overrides["block_close"] = ("begin", "end") if idx % 2 == 0 else ("do", "done")
            cfg = generate_variant(1000 + idx, "hard", overrides=overrides)
            with self.subTest(combo=idx, block=block_mode, assign=assign_order, builtin=builtin_order, ops=op_kind, cmt=comment_prefix):
                self._assert_runs_reference(cfg)
                spec = render_spec(cfg)
                self.assertLess(len(spec), 4200)
                ex = _extract_quick_example(spec)
                ex_res = run_source(ex, cfg, entry_fn="trace_halves", call_args=[6])
                self.assertTrue(canonical_eq(ex_res.return_value, [6, 3, 2, 1]))
        self.assertEqual(count, 96)

    def test_40_extra_random_seeds(self) -> None:
        for seed in range(100, 120):
            for diff in ("easy", "hard"):
                cfg = generate_variant(seed, diff, extra_reserved=REF_IDENTIFIERS)
                with self.subTest(seed=seed, diff=diff):
                    self._assert_runs_reference(cfg)
                    self.assertEqual(cfg.reserved_words() & REF_IDENTIFIERS, set())

    def test_2400_random_expressions_equivalence(self) -> None:
        # Include regression cases for * vs / precedence like 2 * (7 / 2)
        explicit_src = "\n".join(
            [
                "print(2 * (7 / 2), 2 * (7 % 2), (1 + 2) * (3 + 4))",
                "print(1 - (2 - 3), -(2 + 3), -(-5), not (1 == 2), (not 1) == 2)",
                "print((2 * 7) / 2, (7 / 2) * 2)",
            ]
        )
        base_explicit = run_source(explicit_src, BASE_VARIANT).stdout
        self.assertEqual(base_explicit.splitlines()[0], "6 2 21")
        variants = [
            HARD_MANUAL_01,
            generate_variant(11, "easy"),
            generate_variant(12, "hard"),
            generate_variant(13, "hard", overrides={"block_mode": "indent", "op_div": "div", "op_mod": "mod", "op_eq": "eq", "op_ne": "neq"}),
            generate_variant(14, "hard", overrides={"assign_order": "value_first", "op_and": "&&", "op_or": "||", "op_not": "!"}),
        ]
        for cfg in variants:
            self.assertEqual(run_source(render_base_source(explicit_src, cfg), cfg).stdout, base_explicit)

        rng = random.Random(2026)
        atoms = [
            VarExpr("a", 1),
            VarExpr("b", 1),
            VarExpr("c", 1),
            VarExpr("t", 1),
            VarExpr("f", 1),
            VarExpr("s", 1),
            VarExpr("xs", 1),
            VarExpr("n", 1),
            Literal(2, 1),
            Literal(7, 1),
            Literal(0, 1),
            Literal(True, 1),
            Literal(False, 1),
            Literal("hi", 1),
            Literal(None, 1),
        ]
        bin_ops = ("+", "-", "*", "/", "%", "==", "!=", "<", "<=", ">", ">=", "and", "or")

        def rand_expr(depth: int) -> Expr:
            if depth <= 0 or rng.random() < 0.35:
                pick = rng.choice(atoms)
                if rng.random() < 0.2:
                    return IndexExpr(rng.choice([VarExpr("xs", 1), VarExpr("s", 1)]), rng.choice([Literal(0, 1), VarExpr("b", 1), VarExpr("c", 1)]), 1)
                if rng.random() < 0.15:
                    return CallExpr("len", (rng.choice([VarExpr("xs", 1), VarExpr("s", 1), VarExpr("a", 1)]),), 1)
                return pick
            r = rng.random()
            if r < 0.18:
                return UnaryExpr(rng.choice(["neg", "not"]), rand_expr(depth - 1), 1)
            if r < 0.25:
                return ListLiteral((rand_expr(depth - 1), rand_expr(depth - 1)), 1)
            return BinaryExpr(rng.choice(bin_ops), rand_expr(depth - 1), rand_expr(depth - 1), 1)

        prelude = (
            AssignStmt("a", (), Literal(7, 1), 1),
            AssignStmt("b", (), UnaryExpr("neg", Literal(2, 1), 1), 1),
            AssignStmt("c", (), Literal(0, 1), 1),
            AssignStmt("t", (), Literal(True, 1), 1),
            AssignStmt("f", (), Literal(False, 1), 1),
            AssignStmt("s", (), Literal("hi", 1), 1),
            AssignStmt("xs", (), ListLiteral((Literal(1, 1), Literal(2, 1), Literal(3, 1)), 1), 1),
            AssignStmt("n", (), Literal(None, 1), 1),
        )

        for idx in range(2400):
            expr = rand_expr(3)
            prog = Program(prelude + (AssignStmt("res", (), expr, 1), ExprStmt(CallExpr("print", (VarExpr("res", 1),), 1), 1)))
            cfg = variants[idx % len(variants)]
            base_src = render_ast(prog, BASE_VARIANT)
            var_src = render_ast(prog, cfg)
            try:
                base_out = run_source(base_src, BASE_VARIANT).stdout
                base_err: type[BaseException] | None = None
            except SpecLangError as exc:
                base_out = None
                base_err = type(exc)
            try:
                var_out = run_source(var_src, cfg).stdout
                var_err: type[BaseException] | None = None
            except SpecLangError as exc:
                var_out = None
                var_err = type(exc)
            self.assertEqual(var_err, base_err, msg=f"idx={idx} base={base_src!r}\nvar={var_src!r}")
            self.assertEqual(var_out, base_out, msg=f"idx={idx} base={base_src!r}\nvar={var_src!r}")

    def test_reserved_operator_words_over_200_seeds(self) -> None:
        all_hard_op_words = {
            "and",
            "or",
            "not",
            "both",
            "either",
            "flip",
            "conj",
            "disj",
            "negate",
            "eq",
            "same",
            "equals",
            "neq",
            "diff",
            "unequal",
            "div",
            "idiv",
            "quot",
            "mod",
            "rem",
            "modulo",
        }
        easy_base_ops = {"and", "or", "not"}
        easy_alt_ops = {"both", "either", "flip"}
        sample_prog = """
let r = 7 / 2
let m = 7 % 2
if (true and not false) or (1 == 2) {
    print(r, m, 1 != 2)
}
"""
        for seed in range(200):
            hard = generate_variant(seed, "hard", extra_reserved=all_hard_op_words)
            self.assertEqual(hard.reserved_words() & all_hard_op_words, set())
            self.assertEqual(run_source(render_base_source(sample_prog, hard), hard).stdout, "3 1 true\n")

            easy_no_base = generate_variant(seed, "easy", extra_reserved=easy_base_ops)
            self.assertEqual(easy_no_base.reserved_words() & easy_base_ops, set())
            self.assertEqual(run_source(render_base_source(sample_prog, easy_no_base), easy_no_base).stdout, "3 1 true\n")

            easy_no_alt = generate_variant(seed, "easy", extra_reserved=easy_alt_ops)
            self.assertEqual(easy_no_alt.reserved_words() & easy_alt_ops, set())
            if seed < 20:
                self.assertEqual(run_source(render_base_source(sample_prog, easy_no_alt), easy_no_alt).stdout, "3 1 true\n")


if __name__ == "__main__":
    unittest.main()
