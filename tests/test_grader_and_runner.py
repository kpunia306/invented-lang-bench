"""Phase 4 tests: plain-Python baseline (all 26 tasks), subprocess safety, code extractor, cache, and JSONL logs."""

from dataclasses import asdict
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
from typing import Any

import httpx

from invented_lang import (
    PYTHON_BASELINES,
    TASKS,
    TASKS_BY_ID,
    InteractivePythonApprover,
    LLMConfig,
    block_if_remote,
    build_prompt_messages,
    evaluate_python_solution,
    extract_code_block,
    format_summary_table,
    generate_variant,
    render_base_source,
    render_spec,
    run_benchmark,
    summarize_records,
)
from invented_lang.task_catalog import _PY_T01
from run_bench import main as run_bench_main


def _make_mock_client(handler_fn):
    calls: list[dict[str, Any]] = []

    def _transport(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        calls.append(body)
        status, resp_obj = handler_fn(len(calls), body)
        return httpx.Response(status, json=resp_obj)

    return httpx.Client(transport=httpx.MockTransport(_transport)), calls


class PythonBaselineTests(unittest.TestCase):
    def test_all_26_python_baselines_and_fix_failures(self) -> None:
        self.assertEqual(set(PYTHON_BASELINES), set(TASKS_BY_ID))
        for task in TASKS:
            py_spec = PYTHON_BASELINES[task.task_id]
            with self.subTest(task=task.task_id):
                if task.entry_fn is not None:
                    self.assertIn("Do not add top-level calls", py_spec.prompt)
                else:
                    self.assertNotIn("Do not add top-level calls", py_spec.prompt)
                if task.task_type == "fix":
                    assert py_spec.buggy_python_source is not None
                    self.assertNotIn("#", py_spec.buggy_python_source)
                    buggy_res = evaluate_python_solution(
                        py_spec.buggy_python_source,
                        task,
                        timeout_sec=0.5,
                        allow_unapproved=True,
                    )
                    self.assertFalse(buggy_res.passed, msg=f"Buggy Python passed {task.task_id}")
                if task.task_type == "translate":
                    self.assertNotIn("def bounded_evens", py_spec.prompt)
                    self.assertNotIn("def tag_numbers", py_spec.prompt)

                ref_res = evaluate_python_solution(
                    py_spec.reference_python_source,
                    task,
                    timeout_sec=1.0,
                    allow_unapproved=True,
                )
                self.assertTrue(ref_res.passed, msg=f"{task.task_id}: {ref_res.error_type} {ref_res.detail}")
                self.assertEqual(ref_res.passed_cases, ref_res.total_cases)

        # Ensure Translate prompt English baseline does not copy-paste _PY_T01
        self.assertNotIn(_PY_T01.strip(), PYTHON_BASELINES["t01_bounded_evens"].prompt)

    def test_python_approval_gate_extra_stdout_and_edge_cases(self) -> None:
        w02 = TASKS_BY_ID["w02_sum_positives"]
        t05 = TASKS_BY_ID["t05_is_palindrome"]
        f01 = TASKS_BY_ID["f01_count_matches"]
        w01 = TASKS_BY_ID["w01_first_squares"]

        # Refuses execution unless approved or sandbox-opted-in
        denied = evaluate_python_solution("def sum_pos(xs): return 0\n", w02)
        self.assertFalse(denied.passed)
        self.assertEqual(denied.error_type, "approval_denied")

        interactive_no_tty = InteractivePythonApprover()
        with mock.patch("sys.stdin.isatty", return_value=False):
            denied_tty = evaluate_python_solution(
                "def sum_pos(xs): return 0\n",
                w02,
                approver=interactive_no_tty,
            )
            self.assertEqual(denied_tty.error_type, "approval_denied")

        # Function task grades return value only and captures extra stdout
        extra_src = (
            "print('top-level debug')\n"
            "def sum_pos(xs):\n"
            "    return sum(x for x in xs if x > 0)\n"
        )
        res_extra = evaluate_python_solution(extra_src, w02, approver=lambda _src, _t: True)
        self.assertTrue(res_extra.passed, msg=res_extra.detail)
        self.assertIn("top-level debug", res_extra.extra_stdout)

        # Strict type equality (1 vs True) and cyclic/timeout/exit/syntax checks
        res_bool = evaluate_python_solution("def is_palindrome(s): return 1\n", t05, allow_unapproved=True)
        self.assertFalse(res_bool.passed)
        self.assertEqual(res_bool.error_type, "wrong_output")

        res_int = evaluate_python_solution("def count_matches(xs, target): return True\n", f01, allow_unapproved=True)
        self.assertFalse(res_int.passed)
        self.assertEqual(res_int.error_type, "wrong_output")

        res_cyc = evaluate_python_solution("def is_palindrome(s):\n    x = []\n    x.append(x)\n    return x\n", t05, allow_unapproved=True)
        self.assertEqual(res_cyc.error_type, "wrong_output")
        self.assertIn("cyclic", res_cyc.detail)

        res_to = evaluate_python_solution("def sum_pos(xs):\n    while True:\n        pass\n", w02, timeout_sec=0.2, allow_unapproved=True)
        self.assertEqual(res_to.error_type, "timeout")

        res_exit = evaluate_python_solution("import os\nos._exit(1)\n", w01, timeout_sec=0.5, allow_unapproved=True)
        self.assertEqual(res_exit.error_type, "runtime_error")

        res_syn = evaluate_python_solution("def sum_pos(:\n    pass\n", w02, allow_unapproved=True)
        self.assertEqual(res_syn.error_type, "syntax_error")


class GraderAndRunnerTests(unittest.TestCase):
    def test_extract_code_block_edge_cases(self) -> None:
        self.assertIsNone(extract_code_block("Sorry, I cannot solve this."))
        self.assertIsNone(extract_code_block("```python\ndef f():\n    return 1"))  # unclosed
        self.assertIsNone(extract_code_block("Use `x + 1` in your code."))
        self.assertEqual(extract_code_block("```\nprint(1)\n```"), "print(1)")
        self.assertEqual(extract_code_block("```language=variant-easy-0\nstore n = 1\n```"), "store n = 1")
        self.assertEqual(extract_code_block("```lang: custom [v1] foo=bar\nemit(2)\n```"), "emit(2)")
        self.assertEqual(extract_code_block("```language=python\nprint(3)\n```", mode="python"), "print(3)")
        multi = "First wrong:\n```\nreturn 0\n```\nFixed:\n```python\nreturn 1\n```\n```output\n1\n```"
        self.assertEqual(extract_code_block(multi, mode="python"), "return 1")
        self.assertEqual(extract_code_block("```\nlet x = 1\n```\n```output\n1\n```", mode="invented"), "let x = 1")

    def test_remote_spend_guard(self) -> None:
        with self.assertRaisesRegex(Exception, "remote"):
            block_if_remote("https://api.openai.com/v1", allow_remote=False)
        block_if_remote("https://api.openai.com/v1", allow_remote=True)
        block_if_remote("http://localhost:11434/v1", allow_remote=False)
        block_if_remote("http://127.0.0.1:11434/v1", allow_remote=False)

    def test_multi_trial_runner_cache_and_jsonl_fields(self) -> None:
        cfg = generate_variant(0, "easy")
        expected_spec = render_spec(cfg).rstrip("\n")
        task = TASKS_BY_ID["w02_sum_positives"]
        good_variant_code = render_base_source(task.reference_base_source, cfg)
        extra_variant_code = good_variant_code + "\n" + render_base_source("print(sum_pos([2, -1, 3]))\n", cfg)

        def _handler(call_num: int, _body: dict[str, Any]):
            if call_num == 1:
                reply = f"Here you go:\n```\n{extra_variant_code}```"
            elif call_num == 2:
                reply = "no fenced code here"
            else:
                reply = f"```\n{good_variant_code}```"
            return 200, {
                "choices": [{"message": {"role": "assistant", "content": reply}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 500, "completion_tokens": 40, "total_tokens": 540},
            }

        client, calls = _make_mock_client(_handler)
        with tempfile.TemporaryDirectory() as tmpdir, client:
            tmp = Path(tmpdir)
            llm_cfg = LLMConfig(
                base_url="http://localhost:11434/v1",
                model="fake-qwen",
                api_key="test-secret",
                max_tokens=512,
                timeout_sec=10.0,
                cache_dir=tmp / "cache",
            )
            log_path = tmp / "runs.jsonl"
            records = run_benchmark(
                [task],
                llm_cfg=llm_cfg,
                cfg=cfg,
                seed=0,
                mode="invented",
                trials=3,
                temperature=0.6,
                log_path=log_path,
                client=client,
            )
            self.assertEqual(len(calls), 3)
            self.assertEqual(len(records), 3)

            lines = log_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 3)
            parsed_lines = [json.loads(line) for line in lines]

            for rec in parsed_lines:
                self.assertEqual(rec["model"], "fake-qwen")
                self.assertEqual(rec["temperature"], 0.6)
                self.assertEqual(rec["seed"], 0)
                self.assertEqual(rec["variant"], asdict(cfg))
                self.assertIn(expected_spec, rec["prompt"])
                self.assertIn("Do not add top-level calls", rec["prompt"])
                self.assertNotIn("test-secret", json.dumps(rec))
                self.assertFalse(rec["cache_hit"])

            self.assertTrue(parsed_lines[0]["passed"])
            self.assertEqual(parsed_lines[0]["extra_stdout"], "5\n")
            self.assertFalse(parsed_lines[1]["passed"])
            self.assertEqual(parsed_lines[1]["error_type"], "no_code_found")
            self.assertTrue(parsed_lines[2]["passed"])

            summary = summarize_records(parsed_lines)
            self.assertEqual(summary["total_passed"], 2)
            self.assertEqual(summary["total_trials"], 3)
            table = format_summary_table(parsed_lines)
            self.assertIn("2/3", table)
            self.assertIn("no_code_found=1", table)

            # Second run must hit disk cache with zero new HTTP requests
            records_cached = run_benchmark(
                [task],
                llm_cfg=llm_cfg,
                cfg=cfg,
                seed=0,
                mode="invented",
                trials=3,
                temperature=0.6,
                client=client,
            )
            self.assertEqual(len(calls), 3)
            self.assertTrue(all(r["cache_hit"] for r in records_cached))
            self.assertEqual([r["passed"] for r in records_cached], [True, False, True])

    def test_http_error_logged_with_body_and_cli_blocks_remote(self) -> None:
        def _err_handler(_call_num: int, _body: dict[str, Any]):
            return 500, {"error": "model exploded details"}

        client, _calls = _make_mock_client(_err_handler)
        with tempfile.TemporaryDirectory() as tmpdir, client:
            tmp = Path(tmpdir)
            llm_cfg = LLMConfig(
                base_url="http://localhost:11434/v1",
                model="fake-qwen",
                cache_dir=tmp / "cache",
            )
            records = run_benchmark(
                [TASKS_BY_ID["w01_first_squares"]],
                llm_cfg=llm_cfg,
                cfg=generate_variant(1, "easy"),
                seed=1,
                trials=1,
                log_path=tmp / "err.jsonl",
                client=client,
            )
            self.assertEqual(len(records), 1)
            self.assertFalse(records[0]["passed"])
            self.assertEqual(records[0]["error_type"], "api_error")
            self.assertIn("500", records[0]["detail"])
            self.assertIn("model exploded details", records[0]["detail"])

        # Timeout exception path also logs cleanly
        def _timeout_transport(_request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timed out reading")

        with tempfile.TemporaryDirectory() as tmpdir, httpx.Client(transport=httpx.MockTransport(_timeout_transport)) as to_client:
            tmp = Path(tmpdir)
            llm_cfg = LLMConfig(base_url="http://localhost:11434/v1", model="fake-qwen", cache_dir=tmp / "cache")
            to_recs = run_benchmark(
                [TASKS_BY_ID["w01_first_squares"]],
                llm_cfg=llm_cfg,
                cfg=generate_variant(1, "easy"),
                seed=1,
                trials=1,
                client=to_client,
            )
            self.assertEqual(to_recs[0]["error_type"], "api_error")
            self.assertIn("timed out", to_recs[0]["detail"].lower())

        # CLI blocks remote URL cleanly without ALLOW_REMOTE=1
        err_buf = io.StringIO()
        with contextlib.redirect_stderr(err_buf):
            rc = run_bench_main(["--base-url", "https://api.example.com/v1", "--tasks", "w01_first_squares"])
        self.assertEqual(rc, 2)
        self.assertIn("remote", err_buf.getvalue().lower())

    def test_python_mode_runner_approval_and_logging(self) -> None:
        task = TASKS_BY_ID["w02_sum_positives"]
        py_reply = "```python\nprint('hi')\ndef sum_pos(xs):\n    return sum(x for x in xs if x > 0)\n```"
        client, _calls = _make_mock_client(
            lambda _n, _b: (200, {"choices": [{"message": {"content": py_reply}, "finish_reason": "stop"}], "usage": {}})
        )
        with tempfile.TemporaryDirectory() as tmpdir, client:
            tmp = Path(tmpdir)
            llm_cfg = LLMConfig(base_url="http://localhost:11434/v1", model="fake-qwen", cache_dir=tmp / "cache")
            denied = run_benchmark([task], llm_cfg=llm_cfg, cfg=None, seed=None, mode="python", trials=1, client=client)
            self.assertEqual(denied[0]["error_type"], "approval_denied")
            self.assertIsNone(denied[0]["variant"])

            ok = run_benchmark(
                [task],
                llm_cfg=llm_cfg,
                cfg=None,
                seed=None,
                mode="python",
                trials=2,
                allow_unapproved_python=True,
                client=client,
            )
            self.assertEqual([r["passed"] for r in ok], [True, True])
            self.assertEqual(ok[0]["extra_stdout"], "hi\n")

    def test_invented_prompt_includes_explicit_fence_instructions(self) -> None:
        cfg = generate_variant(0, "easy")
        task = TASKS_BY_ID["t02_count_in_range"]
        for include_spec in (True, False):
            msgs, user_msg = build_prompt_messages(task, cfg, mode="invented", include_spec=include_spec)
            self.assertEqual(msgs[0]["role"], "system")
            self.assertIn("```", msgs[0]["content"])
            self.assertIn("own line", msgs[0]["content"])
            self.assertIn("```", user_msg)
            self.assertIn("Output format:", user_msg)


if __name__ == "__main__":
    unittest.main()
