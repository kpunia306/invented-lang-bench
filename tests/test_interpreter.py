"""Unit tests for Phase 1 lexer, parser, variant config, and AST interpreter."""

from dataclasses import replace
import unittest

from invented_lang import (
    BASE_VARIANT,
    HARD_MANUAL_01,
    LangRuntimeError,
    LangSyntaxError,
    LangTimeoutError,
    StepLimitError,
    canonical_eq,
    format_val,
    run_source,
)


INDENT_VARIANT = replace(
    BASE_VARIANT,
    variant_id="indent-test",
    difficulty="easy",
    block_mode="indent",
    comment_prefix="//",
    kw_print="show",
)


class VariantValidationTests(unittest.TestCase):
    def test_valid_presets(self) -> None:
        self.assertIn("null", BASE_VARIANT.reserved_words())
        self.assertIn("verity", HARD_MANUAL_01.reserved_words())

    def test_rejects_keyword_and_builtin_collisions(self) -> None:
        with self.assertRaises(ValueError):
            replace(BASE_VARIANT, kw_if="while")
        with self.assertRaises(ValueError):
            replace(BASE_VARIANT, kw_var="len")
        with self.assertRaises(ValueError):
            replace(BASE_VARIANT, kw_true="null")
        with self.assertRaises(ValueError):
            replace(HARD_MANUAL_01, block_open="when")


class CoreSemanticsTests(unittest.TestCase):
    def test_arithmetic_and_floor_division(self) -> None:
        src = """
print(7 / 2, -7 / 2, -7 % 2)
print(-2 * 3 + 4, -(2 + 3))
"""
        res = run_source(src, BASE_VARIANT)
        self.assertEqual(res.stdout, "3 -4 1\n-2 -5\n")

    def test_types_equality_and_canonical_formatting(self) -> None:
        src = r"""
let xs = [1, "a\"b\nc", true, false, null, []]
print(str(xs))
print(xs)
print(1 == true, "1" == 1, [] == false, null == 0)
print([1, [2, "x"]] == [1, [2, "x"]], [1] != [true])
print("apple" < "banana", "z" >= "a")
"""
        res = run_source(src, BASE_VARIANT)
        lines = res.stdout.splitlines()
        self.assertEqual(lines[0], r'[1, "a\"b\nc", true, false, null, []]')
        self.assertEqual(lines[1], r'[1, "a\"b\nc", true, false, null, []]')
        self.assertEqual(lines[2], "false false false false")
        self.assertEqual(lines[3], "true true")
        self.assertEqual(lines[4], "true true")

    def test_bool_is_strictly_not_int(self) -> None:
        self.assertFalse(canonical_eq(True, 1))
        self.assertEqual(format_val([True, None, "hi"]), '[true, null, "hi"]')
        with self.assertRaises(LangRuntimeError):
            run_source("let x = true + 1", BASE_VARIANT)
        with self.assertRaises(LangRuntimeError):
            run_source("let x = true < false", BASE_VARIANT)
        with self.assertRaises(LangRuntimeError):
            run_source("let x = [true][false]", BASE_VARIANT)

    def test_short_circuit_and_precedence(self) -> None:
        src = """
fn boom() {
    return 1 / 0
}
print(false and boom() == 1)
print(true or boom() == 1)
print(not 1 == 2, not (1 == 1))
"""
        res = run_source(src, BASE_VARIANT)
        self.assertEqual(res.stdout, "false\ntrue\ntrue false\n")

    def test_scoping_and_functions(self) -> None:
        src = """
let g = 100
fn f(a, b) {
    let g = a + b
    return g
}
fn nothing() {
    let tmp = 1
}
print(f(2, 3), g, nothing())
"""
        res = run_source(src, BASE_VARIANT)
        self.assertEqual(res.stdout, "5 100 null\n")

    def test_lists_mutations_strings_and_builtins(self) -> None:
        src = """
let xs = [10, 20, 30]
let r = push(xs, 40)
let xs[1] = 99
let grid = [[1, 2], [3, 4]]
let grid[0][1] = 77
let s = "abcdef"
print(r, xs, grid, len(s), slice(s, 1, 9), slice(xs, 1, 3), s[2])
"""
        res = run_source(src, BASE_VARIANT)
        self.assertEqual(res.stdout, "null [10, 99, 30, 40] [[1, 77], [3, 4]] 6 bcdef [99, 30] c\n")

    def test_stdin_and_conversions(self) -> None:
        src = """
let name = read_line()
let n = read_int()
print(name, n + 1, int("-12") + 2)
"""
        res = run_source(src, BASE_VARIANT, stdin_lines=["alice", " -5 \n"])
        self.assertEqual(res.stdout, "alice -4 -10\n")

    def test_entry_fn_invocation(self) -> None:
        src = """
fn add_evens(xs) {
    let total = 0
    let i = 0
    while i < len(xs) {
        if xs[i] % 2 == 0 {
            let total = total + xs[i]
        }
        let i = i + 1
    }
    return total
}
"""
        res = run_source(src, BASE_VARIANT, entry_fn="add_evens", call_args=[[1, 2, 3, 4, 6]])
        self.assertEqual(res.return_value, 12)


class VariantSyntaxModesTests(unittest.TestCase):
    def test_indent_block_mode_and_multiline_lists(self) -> None:
        src = """
// comment in indent mode
fn classify(n):
    let xs = [
        1,
        2
    ]
    if n > 0:
        show("pos", xs)
    else:
        if n == 0:
            show("zero")
        else:
            show("neg")
    return len(xs)

show(classify(0), classify(-3))
"""
        res = run_source(src, INDENT_VARIANT)
        self.assertEqual(res.stdout, "zero\nneg\n2 2\n")

    def test_hard_manual_01_example_and_canonical_bools(self) -> None:
        src = """
;; Quick example from examples/hard_manual_spec.md
proc step_trace(k) begin
    stow [] -> seen
    whilst k > 0 && !(k eq 99) begin
        tack(k, seen)
        when k mod 2 eq 0 begin
            stow k div 2 -> k
        end otherwise begin
            stow k - 1 -> k
        end
    end
    emit("done", extent(seen), crop(0, 2, seen))
    yield seen
end

emit(verity, falsity, null, [verity, "hi"])
emit(7 div 2, -7 div 2, -7 mod 2, 1 eq verity, 1 <> verity)
emit(step_trace(6))
"""
        res = run_source(src, HARD_MANUAL_01)
        lines = res.stdout.splitlines()
        self.assertEqual(lines[0], 'true false null [true, "hi"]')
        self.assertEqual(lines[1], "3 -4 1 false true")
        self.assertEqual(lines[2], "done 4 [6, 3]")
        self.assertEqual(lines[3], "[6, 3, 2, 1]")

    def test_hard_manual_01_multiline_else(self) -> None:
        src = """
stow 5 -> x
when x < 3 begin
    emit("small")
end
otherwise begin
    emit("big")
end
"""
        res = run_source(src, HARD_MANUAL_01)
        self.assertEqual(res.stdout, "big\n")


class SyntaxAndRuntimeErrorTests(unittest.TestCase):
    def test_unsupported_constructs_raise_syntax_error(self) -> None:
        bad_cases = [
            ("let x = 1.5", BASE_VARIANT),
            ("let x = 1\nlet x += 2", BASE_VARIANT),
            ("let xs = [1]\nxs.append(2)", BASE_VARIANT),
            ("if 1 < 2 < 3 {\n print(1)\n}", BASE_VARIANT),
            ("if true {\n print(1)\n} else if false {\n print(2)\n}", BASE_VARIANT),
            ("return 1", BASE_VARIANT),
            ("fn outer() {\n fn inner() {\n }\n}", BASE_VARIANT),
            ("fn f() {\n}\nfn f() {\n}", BASE_VARIANT),
            ("let x = 1 let y = 2", BASE_VARIANT),
            ("x = 1", BASE_VARIANT),
            ("when 1 == 1 begin\n emit(1)\nend", HARD_MANUAL_01),
            ("when 1 != 2 begin\n emit(1)\nend", HARD_MANUAL_01),
            ("stow 1 -> emit", HARD_MANUAL_01),
            ("fn bad():\n\tshow(1)", INDENT_VARIANT),
            ("fn bad():\n    show(1)\n  show(2)", INDENT_VARIANT),
        ]
        for code, cfg in bad_cases:
            with self.subTest(code=code):
                with self.assertRaises(LangSyntaxError):
                    run_source(code, cfg)

    def test_runtime_errors(self) -> None:
        err_cases = [
            ("print(1 / 0)", ()),
            ("print(1 % 0)", ()),
            ("print(missing_var)", ()),
            ("print([1, 2][2])", ()),
            ("print([1, 2][-1])", ()),
            ('let s = "abc"\nlet s[0] = "z"', ()),
            ('print("a" + 1)', ()),
            ('print(int("12a"))', ()),
            ("print(read_int())", ()),
            ("print(slice([1, 2, 3], 2, 1))", ()),
        ]
        for code, stdin in err_cases:
            with self.subTest(code=code):
                with self.assertRaises(LangRuntimeError):
                    run_source(code, BASE_VARIANT, stdin_lines=stdin)

    def test_step_limit_timeout_and_call_depth(self) -> None:
        with self.assertRaises(StepLimitError) as step_ctx:
            run_source("while true {\n let x = 1\n}", BASE_VARIANT, step_limit=100)
        self.assertEqual(step_ctx.exception.kind, "step_limit")

        with self.assertRaises(LangTimeoutError) as time_ctx:
            run_source("while true {\n let x = 1\n}", BASE_VARIANT, step_limit=10_000_000, timeout_sec=0.01)
        self.assertEqual(time_ctx.exception.kind, "timeout")

        with self.assertRaises(LangRuntimeError):
            run_source("fn rec(n) {\n return rec(n + 1)\n}\nprint(rec(0))", BASE_VARIANT, step_limit=50_000, max_call_depth=15)

    def test_cyclic_list_errors_and_dag_ok(self) -> None:
        res = run_source("let a = [1]\nlet b = [a, a]\nprint(b, b == [[1], [1]])", BASE_VARIANT)
        self.assertEqual(res.stdout, "[[1], [1]] true\n")
        with self.assertRaises(LangRuntimeError):
            run_source("let a = [1]\npush(a, a)\nprint(a)", BASE_VARIANT)
        with self.assertRaises(LangRuntimeError):
            run_source("let a = [1]\nlet b = [1]\npush(a, a)\npush(b, b)\nprint(a == b)", BASE_VARIANT)

    def test_recursion_and_pilot2_weak_test_case(self) -> None:
        buggy = """
proc count_matches(xs, target) begin
    stow 0 -> hits
    stow 0 -> idx
    whilst idx < extent(xs) begin
        when xs[idx] <> target begin
            stow hits + 1 -> hits
        end
        stow idx + 1 -> idx
    end
    yield hits
end
"""
        self.assertEqual(run_source(buggy, HARD_MANUAL_01, entry_fn="count_matches", call_args=[[1, True], 1]).return_value, 1)
        self.assertEqual(run_source(buggy, HARD_MANUAL_01, entry_fn="count_matches", call_args=[[1, True, True], 1]).return_value, 2)
        fixed = buggy.replace("<>", "eq")
        self.assertEqual(run_source(fixed, HARD_MANUAL_01, entry_fn="count_matches", call_args=[[1, True, True], 1]).return_value, 1)
        fact = """
fn fact(n) {
    if n <= 1 {
        return 1
    }
    return n * fact(n - 1)
}
"""
        self.assertEqual(run_source(fact, BASE_VARIANT, entry_fn="fact", call_args=[5]).return_value, 120)


if __name__ == "__main__":
    unittest.main()
