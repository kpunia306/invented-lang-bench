"""Phase 3 tests: 26-task catalog, independent Python oracles, Fix bugs, dummy blockers, reservation, and variant runs."""

import ast
import itertools
import unittest
from typing import Any

from invented_lang import (
    BASE_VARIANT,
    FIX_TASKS,
    HARD_MANUAL_01,
    TASK_RESERVED_NAMES,
    TASKS,
    TASKS_BY_ID,
    TRANSLATE_TASKS,
    WRITE_TASKS,
    collect_all_task_identifiers,
    collect_task_identifiers,
    evaluate_solution,
    generate_variant,
    parse,
    render_base_source,
    render_task_prompt,
    tokenize,
)
from invented_lang.task_catalog import (
    _PY_T01,
    _PY_T02,
    _PY_T03,
    _PY_T04,
    _PY_T05,
    _PY_T06,
    _PY_T07,
    _PY_T08,
)


def _type_tag(val: Any) -> Any:
    if type(val) is list:
        return ("list", tuple(_type_tag(x) for x in val))
    return (type(val).__name__, val)


def _py_w01(n_s: str) -> str:
    n = int(n_s)
    if n <= 0:
        return "0\n"
    return "".join(f"{i * i}\n" for i in range(1, n + 1))


def _py_w02(xs: list[int]) -> int:
    return sum(x for x in xs if x > 0)


def _py_w03(n_s: str) -> str:
    n = int(n_s)
    if n <= 0:
        return "0\n"
    lines = [str(i * i if i % 2 == 1 else i + 1) for i in range(1, n + 1)]
    return "\n".join(lines) + "\n"


def _py_w04(nums: list[int], limit: int) -> list[int]:
    return [x for x in nums if x > limit]


def _py_w05(*lines: str) -> str:
    n = int(lines[0])
    if n <= 0:
        return "empty\n"
    items = list(lines[1 : 1 + n])
    return "\n".join(reversed(items)) + "\n"


def _py_w06(a: int, b: int) -> int:
    a, b = abs(a), abs(b)
    while b:
        a, b = b, a % b
    return a


def _py_w07(xs: list[Any]) -> list[list[Any]]:
    if not xs:
        return []
    out: list[list[Any]] = []
    cur = xs[0]
    cnt = 1
    for item in xs[1:]:
        if type(item) is type(cur) and item == cur:
            cnt += 1
        else:
            out.append([cur, cnt])
            cur = item
            cnt = 1
    out.append([cur, cnt])
    return out


def _py_w08(xs: list[int], ys: list[int]) -> list[int]:
    return sorted(xs + ys)


def _py_w09(xs: list[int]) -> int | None:
    vals = sorted(set(xs), reverse=True)
    return vals[1] if len(vals) >= 2 else None


def _py_f01(xs: list[Any], target: Any) -> int:
    return sum(1 for x in xs if type(x) is type(target) and x == target)


def _py_f02(xs: list[int]) -> int | None:
    return max(xs) if xs else None


def _py_f03(lo_s: str, hi_s: str) -> str:
    lo, hi = int(lo_s), int(hi_s)
    return f"{sum(range(lo, hi + 1)) if lo <= hi else 0}\n"


def _py_f04(xs: list[Any], k: int) -> list[Any]:
    return [] if k <= 0 else xs[:k]


def _py_f05(a: int, b: int) -> str:
    if b == 0:
        return "err"
    return f"{a // b} r {a % b}"


def _py_f06(xs: list[int], target: int) -> int:
    return xs.index(target) if target in xs else -1


def _py_f07(xs: list[Any]) -> list[Any]:
    return list(reversed(xs))


def _py_f08(xs: list[Any]) -> list[Any]:
    out: list[Any] = []
    for x in xs:
        if not any(type(x) is type(y) and x == y for y in out):
            out.append(x)
    return out


def _py_f09(xs: list[int]) -> bool:
    return all(xs[i] <= xs[i + 1] for i in range(len(xs) - 1))


def _exec_py_fn(code: str, fn_name: str):
    ns: dict[str, Any] = {}
    exec(compile(code, f"<{fn_name}>", "exec"), ns)
    return ns[fn_name]


PY_SNIPPETS = {
    "t01_bounded_evens": _PY_T01,
    "t02_count_in_range": _PY_T02,
    "t03_tag_numbers": _PY_T03,
    "t04_collatz_steps": _PY_T04,
    "t05_is_palindrome": _PY_T05,
    "t06_find_seq": _PY_T06,
    "t07_fib_seq": _PY_T07,
    "t08_row_pos_sums": _PY_T08,
}


PY_ORACLES = {
    "w01_first_squares": _py_w01,
    "w02_sum_positives": _py_w02,
    "w03_odd_square_even_inc": _py_w03,
    "w04_filter_above": _py_w04,
    "w05_reverse_lines": _py_w05,
    "w06_gcd_abs": _py_w06,
    "w07_rle_compress": _py_w07,
    "w08_merge_sorted": _py_w08,
    "w09_second_largest": _py_w09,
    "f01_count_matches": _py_f01,
    "f02_max_val": _py_f02,
    "f03_range_sum": _py_f03,
    "f04_take_prefix": _py_f04,
    "f05_div_parts": _py_f05,
    "f06_binary_search": _py_f06,
    "f07_reverse_list": _py_f07,
    "f08_unique_items": _py_f08,
    "f09_is_sorted": _py_f09,
}


def _arity_for(task) -> int:
    assert task.test_cases
    return len(task.test_cases[0].call_args)


class TaskCatalogTests(unittest.TestCase):
    def test_catalog_structure_and_metadata(self) -> None:
        self.assertEqual(len(WRITE_TASKS), 9)
        self.assertEqual(len(FIX_TASKS), 9)
        self.assertEqual(len(TRANSLATE_TASKS), 8)
        self.assertEqual(len(TASKS), 26)
        self.assertEqual(len(TASKS_BY_ID), 26)

        diff_counts = {"easy": 0, "medium": 0, "hard": 0}
        for task in TASKS:
            diff_counts[task.difficulty] += 1
            self.assertTrue(task.title.strip())
            self.assertTrue(task.reference_base_source.strip())
            if task.task_type == "fix":
                self.assertIsNotNone(task.buggy_base_source)
                self.assertNotIn("#", task.buggy_base_source or "", msg=f"{task.task_id} has comment hints")
                self.assertIn("{{buggy_code}}", task.prompt_template)
                self.assertIsNone(task.python_source)
            elif task.task_type == "translate":
                self.assertIsNotNone(task.python_source)
                ast.parse(task.python_source or "")
                self.assertIsNone(task.buggy_base_source)
            else:
                self.assertIsNone(task.buggy_base_source)
                self.assertIsNone(task.python_source)
        self.assertEqual(diff_counts, {"easy": 8, "medium": 9, "hard": 9})

        def _has_bool(v: Any) -> bool:
            if type(v) is bool:
                return True
            return type(v) is list and any(_has_bool(x) for x in v)

        for tid in ("w07_rle_compress", "f01_count_matches", "f08_unique_items"):
            t = TASKS_BY_ID[tid]
            self.assertNotIn("kw_true", t.prompt_template)
            self.assertIn('"1"', t.prompt_template)
            all_vals = [v for tc in t.test_cases for v in (*tc.call_args, tc.expected_return)]
            self.assertFalse(any(_has_bool(v) for v in all_vals), msg=f"{tid} still contains bool in test cases")
            self.assertTrue(any(type(v) is list and "1" in v and 1 in v for tc in t.test_cases for v in tc.call_args))

    def test_expected_outputs_match_independent_python_oracles(self) -> None:
        self.assertEqual(set(PY_ORACLES) | set(PY_SNIPPETS), set(TASKS_BY_ID))
        for task in TASKS:
            if task.task_type == "translate":
                snippet = PY_SNIPPETS[task.task_id]
                self.assertEqual(task.python_source, snippet)
                assert task.entry_fn is not None
                oracle = _exec_py_fn(snippet, task.entry_fn)
            else:
                oracle = PY_ORACLES[task.task_id]
            with self.subTest(task=task.task_id):
                for idx, tc in enumerate(task.test_cases):
                    if task.entry_fn is None:
                        got_out = oracle(*tc.stdin_lines)
                        self.assertEqual(got_out, tc.expected_stdout, msg=f"{task.task_id} case {idx}")
                        self.assertIsNone(tc.expected_return)
                    else:
                        got_ret = oracle(*tc.call_args)
                        self.assertEqual(_type_tag(got_ret), _type_tag(tc.expected_return), msg=f"{task.task_id} case {idx}")
                        self.assertEqual(tc.expected_stdout, "")

    def test_fix_tasks_buggy_code_fails_hidden_tests(self) -> None:
        variants = [BASE_VARIANT, HARD_MANUAL_01, generate_variant(0, "easy"), generate_variant(0, "hard")]
        for task in FIX_TASKS:
            assert task.buggy_base_source is not None
            for cfg in variants:
                with self.subTest(task=task.task_id, variant=cfg.variant_id):
                    buggy_src = render_base_source(task.buggy_base_source, cfg)
                    res = evaluate_solution(buggy_src, task, cfg, step_limit=10_000, timeout_sec=1.0)
                    self.assertFalse(res.passed, msg=f"Buggy code unexpectedly passed {task.task_id} on {cfg.variant_id}")
                    self.assertIn(res.error_type, {"wrong_output", "runtime_error", "step_limit"})

        # Document Pilot 2 lesson: [1, 2] with target=1 passes count_matches buggy code, whereas hidden tests catch it.
        f01 = TASKS_BY_ID["f01_count_matches"]
        assert f01.buggy_base_source is not None
        weak_clone = type(f01)(
            **{
                **f01.__dict__,
                "test_cases": (type(f01.test_cases[0])(call_args=([1, 2], 1), expected_return=1),),
            }
        )
        self.assertTrue(evaluate_solution(f01.buggy_base_source, weak_clone, BASE_VARIANT).passed)

    def test_do_nothing_and_constant_solutions_fail_every_task(self) -> None:
        for task in TASKS:
            with self.subTest(task=task.task_id):
                self.assertGreaterEqual(len(task.test_cases), 3)
                distinct = {(tc.expected_stdout, _type_tag(tc.expected_return)) for tc in task.test_cases}
                self.assertGreaterEqual(len(distinct), 2, msg=f"{task.task_id} lacks distinct expected outcomes")

        dummy_constants = [
            "null",
            "0",
            "1",
            "-1",
            "true",
            "false",
            '""',
            '"err"',
            '"empty"',
            '"0"',
            "[]",
            "[0]",
        ]
        for cfg in (BASE_VARIANT, HARD_MANUAL_01):
            for task in TASKS:
                with self.subTest(task=task.task_id, variant=cfg.variant_id):
                    # Do-nothing empty program
                    self.assertFalse(evaluate_solution("", task, cfg).passed)
                    if task.entry_fn is None:
                        for expr in ('""', "0", "1", '"empty"', "true", "false", "[]"):
                            prog = render_base_source(f"print({expr})\n", cfg)
                            self.assertFalse(evaluate_solution(prog, task, cfg).passed)
                    else:
                        params = ", ".join(f"p{i}" for i in range(_arity_for(task)))
                        for expr in dummy_constants:
                            prog = render_base_source(f"fn {task.entry_fn}({params}) {{\n    return {expr}\n}}\n", cfg)
                            self.assertFalse(evaluate_solution(prog, task, cfg).passed)
                        bare = render_base_source(f"fn {task.entry_fn}({params}) {{\n    return\n}}\n", cfg)
                        self.assertFalse(evaluate_solution(bare, task, cfg).passed)

    def test_global_task_identifiers_reserved_together(self) -> None:
        all_task_ids = collect_all_task_identifiers(TASKS)
        self.assertTrue(
            all_task_ids.issubset(TASK_RESERVED_NAMES),
            msg=f"Missing from TASK_RESERVED_NAMES: {sorted(all_task_ids - TASK_RESERVED_NAMES)}",
        )
        self.assertEqual(BASE_VARIANT.reserved_words() & all_task_ids, set())
        self.assertEqual(HARD_MANUAL_01.reserved_words() & all_task_ids, set())

        for diff in ("easy", "hard"):
            for seed in range(100):
                cfg = generate_variant(seed, diff)
                self.assertEqual(cfg.reserved_words() & all_task_ids, set(), msg=f"seed={seed} diff={diff}")
                # Same seed always gives the exact same language across all tasks
                for task in TASKS[:3]:
                    _ = collect_task_identifiers(task)
                    self.assertEqual(generate_variant(seed, diff), cfg)

    def test_all_references_pass_all_variants_and_under_step_limit(self) -> None:
        variants = [BASE_VARIANT, HARD_MANUAL_01]
        variants.extend(generate_variant(s, "easy") for s in range(5))
        variants.extend(generate_variant(s, "hard") for s in range(5))
        # Cover all 24 combinations of block_mode x assign_order x builtin_arg_order x word/symbol ops
        op_sets = {
            "words": {"op_and": "both", "op_or": "either", "op_not": "flip", "op_eq": "eq", "op_ne": "neq", "op_div": "div", "op_mod": "mod"},
            "symbols": {"op_and": "&&", "op_or": "||", "op_not": "!", "op_eq": "===", "op_ne": "<>", "op_div": "/", "op_mod": "%"},
        }
        for idx, (block_mode, assign_order, builtin_order, op_kind) in enumerate(
            itertools.product(("braces", "indent", "keywords"), ("target_first", "value_first"), ("target_first", "value_first"), ("words", "symbols"))
        ):
            overrides = {
                "block_mode": block_mode,
                "assign_order": assign_order,
                "builtin_arg_order": builtin_order,
                **op_sets[op_kind],
            }
            if block_mode == "keywords":
                overrides["block_open"], overrides["block_close"] = ("begin", "end") if idx % 2 == 0 else ("do", "done")
            variants.append(generate_variant(500 + idx, "hard", overrides=overrides))

        observed_max_steps = 0
        for cfg in variants:
            for task in TASKS:
                with self.subTest(task=task.task_id, variant=cfg.variant_id):
                    rendered = render_base_source(task.reference_base_source, cfg)
                    res = evaluate_solution(rendered, task, cfg, step_limit=10_000, timeout_sec=1.0)
                    self.assertTrue(res.passed, msg=f"{task.task_id} on {cfg.variant_id}: {res.error_type} {res.detail}\n{rendered}")
                    self.assertEqual(res.passed_cases, res.total_cases)
                    self.assertLess(res.max_steps, 2500, msg=f"{task.task_id} used {res.max_steps} steps")
                    observed_max_steps = max(observed_max_steps, res.max_steps)

        self.assertGreater(observed_max_steps, 0)
        self.assertLess(observed_max_steps, 2500)

    def test_prompt_rendering_and_canonical_eq_grading(self) -> None:
        cfgs = [BASE_VARIANT, HARD_MANUAL_01, generate_variant(3, "easy"), generate_variant(3, "hard")]
        for cfg in cfgs:
            for task in TASKS:
                with self.subTest(task=task.task_id, variant=cfg.variant_id):
                    prompt = render_task_prompt(task, cfg)
                    self.assertNotIn("{{", prompt)
                    self.assertNotIn("}}", prompt)
                    if task.entry_fn is not None:
                        self.assertIn("Do not add top-level calls", prompt)
                    else:
                        self.assertNotIn("Do not add top-level calls", prompt)
                    if task.buggy_base_source is not None:
                        code = prompt.split("```\n", 1)[1].split("\n```", 1)[0]
                        parse(tokenize(code, cfg), cfg)

        # Function tasks grade return value only and log any extra stdout
        w02 = TASKS_BY_ID["w02_sum_positives"]
        with_extra_print = render_base_source(w02.reference_base_source + "\nprint(sum_pos([1, -2, 3]))\n", HARD_MANUAL_01)
        res_extra = evaluate_solution(with_extra_print, w02, HARD_MANUAL_01)
        self.assertTrue(res_extra.passed, msg=res_extra.detail)
        self.assertEqual(res_extra.extra_stdout, "4\n")

        # Ensure grader uses canonical_eq rather than Python == (1 vs true, [] cycle safety)
        t_bool = TASKS_BY_ID["t05_is_palindrome"]
        int_instead_of_bool = "fn is_palindrome(s) {\n    return 1\n}\n"
        res_bool = evaluate_solution(int_instead_of_bool, t_bool, BASE_VARIANT)
        self.assertFalse(res_bool.passed)
        self.assertEqual(res_bool.error_type, "wrong_output")

        f01 = TASKS_BY_ID["f01_count_matches"]
        bool_instead_of_int = "fn count_matches(xs, target) {\n    return true\n}\n"
        res_int = evaluate_solution(bool_instead_of_int, f01, BASE_VARIANT)
        self.assertFalse(res_int.passed)
        self.assertEqual(res_int.error_type, "wrong_output")

        # Ensure cyclic/oversized returns don't crash error reporting, and runtime/step/syntax errors classify properly.
        cyclic_src = "fn is_palindrome(s) {\n    let xs = []\n    push(xs, xs)\n    return xs\n}\n"
        res_cyc = evaluate_solution(cyclic_src, t_bool, BASE_VARIANT)
        self.assertFalse(res_cyc.passed)
        self.assertEqual(res_cyc.error_type, "wrong_output")
        self.assertIn("<unformattable>", res_cyc.detail)

        res_rt = evaluate_solution("fn is_palindrome(s) {\n    return 1 / 0\n}\n", t_bool, BASE_VARIANT)
        self.assertEqual(res_rt.error_type, "runtime_error")

        res_step = evaluate_solution("fn is_palindrome(s) {\n    while true {\n        let x = 1\n    }\n}\n", t_bool, BASE_VARIANT, step_limit=50)
        self.assertEqual(res_step.error_type, "step_limit")
        self.assertEqual(res_step.max_steps, 50)
        self.assertEqual(res_step.total_steps, 50)

        res_syn = evaluate_solution("def is_palindrome(s):\n    return True\n", t_bool, BASE_VARIANT)
        self.assertEqual(res_syn.error_type, "syntax_error")


if __name__ == "__main__":
    unittest.main()
