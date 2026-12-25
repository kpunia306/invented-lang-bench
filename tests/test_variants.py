"""Phase 2 tests: variant determinism, collision safety, spec rendering, and combination fuzzing."""

import itertools
import unittest

from invented_lang import (
    BASE_VARIANT,
    HARD_MANUAL_01,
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


if __name__ == "__main__":
    unittest.main()
