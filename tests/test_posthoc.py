"""Tests for post-hoc lenient extractor and comparison report (never modifies logs or frozen files)."""

import unittest

from regrade_phase5_posthoc import format_posthoc_report, lenient_extract_code_block


class PosthocLenientTests(unittest.TestCase):
    def test_lenient_extract_rule1_and_rule2(self) -> None:
        # Rule 1: fence-free reply -> treat entire reply as code
        bare = "rule f(x):\n    give x + 1\n"
        self.assertEqual(lenient_extract_code_block(bare), "rule f(x):\n    give x + 1")

        # Rule 2: code on opening fence line -> preserve that line
        hdr_code = "```task sum_pos(xs) {\n    bind total = 0\n    send total\n}\n```"
        self.assertEqual(
            lenient_extract_code_block(hdr_code),
            "task sum_pos(xs) {\n    bind total = 0\n    send total\n}",
        )

        # Normal language tags still get stripped
        self.assertEqual(lenient_extract_code_block("```language=hard-0\nstore x = 1\n```"), "store x = 1")
        self.assertEqual(lenient_extract_code_block("```cpp\nstore x = 1\n```"), "store x = 1")

        # Unclosed fence stays None
        self.assertIsNone(lenient_extract_code_block("```c\ndefn f(x) {\n    store 1 -> y"))

    def test_posthoc_report_labels_and_columns(self) -> None:
        frozen = {
            "easy_spec": [
                {"task_id": "w01_first_squares", "task_type": "write", "seed": 0, "run_id": "r1", "passed": False, "error_type": "no_code_found"},
                {"task_id": "f01_count_matches", "task_type": "fix", "seed": 0, "run_id": "r1", "passed": True, "error_type": "passed"},
                {"task_id": "t01_bounded_evens", "task_type": "translate", "seed": 0, "run_id": "r1", "passed": False, "error_type": "no_code_found"},
            ]
        }
        lenient = {
            "easy_spec": [
                {"task_id": "w01_first_squares", "task_type": "write", "seed": 0, "run_id": "r1", "passed": False, "error_type": "syntax_error", "changed_from_frozen": True},
                {"task_id": "f01_count_matches", "task_type": "fix", "seed": 0, "run_id": "r1", "passed": True, "error_type": "passed", "changed_from_frozen": False},
                {"task_id": "t01_bounded_evens", "task_type": "translate", "seed": 0, "run_id": "r1", "passed": True, "error_type": "passed", "changed_from_frozen": True},
            ]
        }
        out = format_posthoc_report(frozen, lenient)
        self.assertIn("Post-Hoc", out)
        self.assertIn("Write", out)
        self.assertIn("Fix", out)
        self.assertIn("Translate", out)
        self.assertIn("0/1 (0.0%)", out)
        self.assertIn("1/1 (100.0%)", out)


if __name__ == "__main__":
    unittest.main()
