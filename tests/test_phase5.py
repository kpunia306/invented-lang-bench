"""Phase 5 unit tests: condition matrix, isolated cache, crash/resume deduplication, and excluded-error reporting."""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

import httpx

import run_phase5
from invented_lang import LLMClientError, LLMConfig, TASKS, generate_variant, render_base_source
from invented_lang.phase5 import (
    PHASE5_DEFAULT_CACHE_DIR,
    PHASE5_SEEDS,
    PHASE5_SMOKE_CACHE_DIR,
    build_phase5_conditions,
    condition_cache_dir,
    count_cached_responses,
    deduplicate_records,
    format_phase5_report,
    load_jsonl_records,
    load_phase5_logs,
    run_phase5_condition,
    summarize_condition,
    validate_phase5_cache_dir,
)


def _mock_client(handler_fn):
    calls: list[dict] = []

    def _transport(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        calls.append(body)
        status, resp_obj = handler_fn(len(calls), body)
        return httpx.Response(status, json=resp_obj)

    return httpx.Client(transport=httpx.MockTransport(_transport)), calls


class Phase5Tests(unittest.TestCase):
    def test_condition_schedule_and_call_counts_option_a_4_seeds(self) -> None:
        conds = build_phase5_conditions(seeds=PHASE5_SEEDS, trials_invented=1, trials_python=3)
        self.assertEqual(tuple(conds), ("dummy", "python", "easy_spec", "hard_spec", "easy_nospec", "hard_nospec"))
        self.assertEqual(conds["dummy"].scheduled_calls(len(TASKS)), 208)
        self.assertEqual(conds["dummy"].scheduled_llm_calls(len(TASKS)), 0)
        self.assertEqual(conds["python"].scheduled_llm_calls(len(TASKS)), 78)
        for name in ("easy_spec", "hard_spec", "easy_nospec", "hard_nospec"):
            self.assertEqual(conds[name].scheduled_llm_calls(len(TASKS)), 104)
        self.assertEqual(sum(c.scheduled_llm_calls(len(TASKS)) for c in conds.values()), 494)

    def test_dummy_condition_scores_zero_on_all_208_evaluations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "runs"
            cond = build_phase5_conditions(seeds=(0, 1, 2, 3))["dummy"]
            llm_cfg = LLMConfig(cache_dir=Path(tmp) / "cache_unused")
            records = run_phase5_condition(cond, llm_cfg=llm_cfg, output_dir=out_dir)

            self.assertEqual(len(records), 208)
            s = summarize_condition(records, condition_name="dummy")
            self.assertEqual(s["overall"]["total_records"], 208)
            self.assertEqual(s["overall"]["scored"], 208)
            self.assertEqual(s["overall"]["passed"], 0)
            self.assertEqual(s["overall"]["excluded"], 0)
            self.assertEqual(s["by_type"]["write"]["scored"], 72)
            self.assertEqual(s["by_type"]["fix"]["scored"], 72)
            self.assertEqual(s["by_type"]["translate"]["scored"], 64)
            self.assertEqual(s["by_type"]["write"]["passed"], 0)
            self.assertEqual(s["by_type"]["fix"]["passed"], 0)
            self.assertEqual(s["by_type"]["translate"]["passed"], 0)

    def test_isolated_empty_cache_rejects_smoke_cache_and_resumes_without_double_counting(self) -> None:
        with self.assertRaisesRegex(LLMClientError, "smoke cache"):
            validate_phase5_cache_dir(PHASE5_SMOKE_CACHE_DIR)
        validate_phase5_cache_dir(PHASE5_DEFAULT_CACHE_DIR)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Even if a Phase 4 smoke cache dir has poisoned entries, Phase 5 uses its own fresh empty cache.
            smoke_cache = root / "llm_responses"
            smoke_cache.mkdir()
            (smoke_cache / "dummy.json").write_text('{"content": "stale"}', encoding="utf-8")

            fresh_cache = root / "phase5_v1"
            out_dir = root / "runs"
            subset = [t for t in TASKS if t.task_id in {"w02_sum_positives", "f09_is_sorted"}]
            cond = build_phase5_conditions(seeds=(0, 1))["easy_spec"]

            cfg0 = generate_variant(0, "easy")
            cfg1 = generate_variant(1, "easy")
            w02_src_0 = "```\n" + render_base_source(subset[0].reference_base_source, cfg0) + "```"
            w02_src_1 = "```\n" + render_base_source(subset[0].reference_base_source, cfg1) + "```"
            f09_src_0 = "```\n" + render_base_source(subset[1].reference_base_source, cfg0) + "```"
            f09_src_1 = "```\n" + render_base_source(subset[1].reference_base_source, cfg1) + "```"

            # Run 1: w02 on seed 0 succeeds; f09 on seed 0 hits HTTP 500 (api_error); aborts before seed 1.
            def _fail_on_second(n: int, _body: dict) -> tuple[int, dict]:
                if n == 1:
                    return 200, {"choices": [{"message": {"content": w02_src_0}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}}
                return 500, {"error": "temporary failure"}

            client1, calls1 = _mock_client(_fail_on_second)
            llm_cfg = LLMConfig(base_url="http://localhost:11434/v1", model="agent-qwen", cache_dir=fresh_cache)
            with client1:
                with self.assertRaisesRegex(LLMClientError, "consecutive api_error"):
                    run_phase5_condition(
                        cond,
                        llm_cfg=llm_cfg,
                        tasks=subset,
                        output_dir=out_dir,
                        max_consecutive_api_errors=1,
                        client=client1,
                    )
            self.assertEqual(len(calls1), 2)
            raw_after_run1 = load_jsonl_records(out_dir / "easy_spec.jsonl")
            self.assertEqual(len(raw_after_run1), 2)
            self.assertEqual(raw_after_run1[1]["error_type"], "api_error")
            seed0_cache = condition_cache_dir(fresh_cache, "easy_spec", variant_difficulty="easy", seed=0)
            self.assertEqual(len(list(seed0_cache.glob("*.json"))), 1)  # Only successful call cached
            self.assertEqual(count_cached_responses(fresh_cache), 1)

            # Run 2 (resume): skips w02 seed 0 (NO HTTP call, NO duplicate row), retries f09 seed 0, completes seed 1.
            def _complete_remaining(n: int, body: dict) -> tuple[int, dict]:
                prompt_text = body["messages"][1]["content"]
                if "easy-0" in prompt_text and "is_sorted" in prompt_text:
                    reply = f09_src_0
                elif "easy-1" in prompt_text and "sum_pos" in prompt_text:
                    reply = w02_src_1
                else:
                    reply = f09_src_1
                return 200, {
                    "choices": [{"message": {"content": reply}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
                }

            client2, calls2 = _mock_client(_complete_remaining)
            with client2:
                resumed = run_phase5_condition(
                    cond,
                    llm_cfg=llm_cfg,
                    tasks=subset,
                    output_dir=out_dir,
                    max_consecutive_api_errors=5,
                    client=client2,
                )
            # Only 3 remaining trials hit the server (f09 seed 0 + w02 seed 1 + f09 seed 1); w02 seed 0 was skipped.
            self.assertEqual(len(calls2), 3)
            self.assertEqual(len(resumed), 4)
            s = summarize_condition(resumed, condition_name="easy_spec")
            self.assertEqual(s["overall"]["total_records"], 4)
            self.assertEqual(s["overall"]["scored"], 4)
            self.assertEqual(s["overall"]["passed"], 4)
            self.assertEqual(s["overall"]["api_error"], 0)

            # On disk there are 5 lines (initial passed + old api_error + 3 resumed); deduplication drops old api_error.
            disk_lines = load_jsonl_records(out_dir / "easy_spec.jsonl")
            self.assertEqual(len(disk_lines), 5)
            self.assertEqual(len(deduplicate_records(disk_lines)), 4)

            # If JSONL is wiped while keeping fresh_cache, a rerun fills all 4 from disk cache with 0 HTTP requests.
            (out_dir / "easy_spec.jsonl").unlink()
            client3, calls3 = _mock_client(lambda *_a: (500, {}))
            with client3:
                recached = run_phase5_condition(cond, llm_cfg=llm_cfg, tasks=subset, output_dir=out_dir, client=client3)
            self.assertEqual(len(calls3), 0)
            self.assertEqual(len(recached), 4)
            self.assertTrue(all(r["cache_hit"] for r in recached))

    def test_api_error_and_approval_denied_logged_separately_and_excluded_from_pass_rates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache_dir = root / "phase5_cache"
            out_dir = root / "runs"
            subset = [t for t in TASKS if t.task_id in {"w02_sum_positives", "f09_is_sorted"}]
            cond = build_phase5_conditions(trials_python=2)["python"]

            # 4 trials:
            # 1: w02 t=0 -> valid passed
            # 2: w02 t=1 -> HTTP 502 (api_error)
            # 3: f09 t=0 -> valid code, denied by approver (approval_denied)
            # 4: f09 t=1 -> buggy code, approved (wrong_output)
            def _handler(n: int, _body: dict) -> tuple[int, dict]:
                if n == 1:
                    code = "```python\ndef sum_pos(xs):\n    return sum(x for x in xs if x > 0)\n```"
                    return 200, {"choices": [{"message": {"content": code}, "finish_reason": "stop"}], "usage": {}}
                if n == 2:
                    return 502, {"error": "bad gateway"}
                if n == 3:
                    code = "```python\ndef is_sorted(xs):\n    return True\n```"
                    return 200, {"choices": [{"message": {"content": code}, "finish_reason": "stop"}], "usage": {}}
                code = "```python\ndef is_sorted(xs):\n    return False\n```"
                return 200, {"choices": [{"message": {"content": code}, "finish_reason": "stop"}], "usage": {}}

            approver_calls: list[str] = []

            def _approver(_src: str, task) -> bool:
                approver_calls.append(task.task_id)
                return len(approver_calls) != 2  # deny f09 t=0, approve w02 t=0 and f09 t=1

            client, _ = _mock_client(_handler)
            llm_cfg = LLMConfig(base_url="http://localhost:11434/v1", model="agent-qwen", cache_dir=cache_dir)
            with client:
                records = run_phase5_condition(
                    cond,
                    llm_cfg=llm_cfg,
                    tasks=subset,
                    output_dir=out_dir,
                    max_consecutive_api_errors=5,
                    client=client,
                    python_approver=_approver,
                )

            self.assertEqual(len(records), 4)
            self.assertEqual(len(load_jsonl_records(out_dir / "python.jsonl")), 4)

            summary = summarize_condition(records, condition_name="python")
            ov = summary["overall"]
            self.assertEqual(ov["total_records"], 4)
            self.assertEqual(ov["api_error"], 1)
            self.assertEqual(ov["approval_denied"], 1)
            self.assertEqual(ov["excluded"], 2)
            self.assertEqual(ov["scored"], 2)
            self.assertEqual(ov["passed"], 1)
            self.assertAlmostEqual(ov["pass_rate"], 0.5)

            # By type also excludes api_error (from write) and approval_denied (from fix)
            self.assertEqual(summary["by_type"]["write"]["scored"], 1)
            self.assertEqual(summary["by_type"]["write"]["passed"], 1)
            self.assertEqual(summary["by_type"]["write"]["api_error"], 1)
            self.assertEqual(summary["by_type"]["fix"]["scored"], 1)
            self.assertEqual(summary["by_type"]["fix"]["passed"], 0)
            self.assertEqual(summary["by_type"]["fix"]["approval_denied"], 1)
            self.assertEqual(summary["excluded_errors"], {"api_error": 1, "approval_denied": 1})
            self.assertEqual(summary["graded_errors"], {"wrong_output": 1})

            report = format_phase5_report({"python": records}, cache_dir=cache_dir)
            self.assertIn("1/2 (50.0%)", report)
            self.assertIn("2 (1/1)", report)
            self.assertIn("NOT a like-for-like comparison", report)
            self.assertIn("1/1 (100.0%)", report)
            self.assertIn("0/1 (0.0%)", report)

            # All excluded yields N/A (0/0) without ZeroDivisionError
            only_excl = summarize_condition([r for r in records if r["error_type"] in {"api_error", "approval_denied"}])
            self.assertIsNone(only_excl["overall"]["pass_rate"])
            self.assertIn("N/A (0/0)", format_phase5_report({"python": [r for r in records if r["error_type"] in {"api_error", "approval_denied"}]}))

    def test_cli_dummy_and_report_only_and_smoke_cache_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out_dir = root / "runs"
            cache_dir = root / "phase5_v1"

            # Rejects smoke cache by default
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                rc_bad = run_phase5.main(
                    [
                        "--output-dir", str(out_dir),
                        "--cache-dir", str(PHASE5_SMOKE_CACHE_DIR),
                        "--conditions", "dummy",
                    ]
                )
            self.assertEqual(rc_bad, 2)
            self.assertIn("smoke cache", err_buf.getvalue())

            # Runs dummy condition offline via CLI and reports without error
            out_buf = io.StringIO()
            with contextlib.redirect_stdout(out_buf):
                rc_ok = run_phase5.main(
                    [
                        "--output-dir", str(out_dir),
                        "--cache-dir", str(cache_dir),
                        "--conditions", "dummy",
                        "--seeds", "0", "1",
                        "--tasks", "w01_first_squares", "f09_is_sorted", "t01_bounded_evens",
                    ]
                )
            self.assertEqual(rc_ok, 0)
            self.assertIn("0/4 (0.0%)", out_buf.getvalue())
            self.assertIn("dummy", load_phase5_logs(out_dir, ("dummy",)))

            # --report-only reads existing log with 0 model calls
            rep_buf = io.StringIO()
            with contextlib.redirect_stdout(rep_buf):
                rc_rep = run_phase5.main(
                    [
                        "--output-dir", str(out_dir),
                        "--cache-dir", str(cache_dir),
                        "--conditions", "dummy",
                        "--report-only",
                    ]
                )
            self.assertEqual(rc_rep, 0)
            self.assertIn("0/12 (0.0%)", rep_buf.getvalue())

            # Subfolder cache counting and --reset-cache clear nested condition/seed cache files
            sub1 = condition_cache_dir(cache_dir, "easy_nospec", variant_difficulty="easy", seed=0)
            sub2 = condition_cache_dir(cache_dir, "easy_nospec", variant_difficulty="easy", seed=1)
            sub1.mkdir(parents=True, exist_ok=True)
            sub2.mkdir(parents=True, exist_ok=True)
            (sub1 / "a.json").write_text("{}", encoding="utf-8")
            (sub2 / "b.json").write_text("{}", encoding="utf-8")
            self.assertEqual(count_cached_responses(cache_dir), 2)

            reset_buf = io.StringIO()
            with contextlib.redirect_stdout(reset_buf):
                rc_reset = run_phase5.main(
                    [
                        "--output-dir", str(out_dir),
                        "--cache-dir", str(cache_dir),
                        "--conditions", "dummy",
                        "--seeds", "0", "1",
                        "--tasks", "w01_first_squares", "f09_is_sorted", "t01_bounded_evens",
                        "--reset-cache",
                    ]
                )
            self.assertEqual(rc_reset, 0)
            self.assertIn("Cleared 2 cached response file(s)", reset_buf.getvalue())
            self.assertEqual(count_cached_responses(cache_dir), 0)

    def test_identical_nospec_prompts_across_two_seeds_make_two_calls_and_resume_makes_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache_dir = root / "phase5_v1"
            out_dir = root / "runs"
            subset = [t for t in TASKS if t.task_id == "w02_sum_positives"]
            cond = build_phase5_conditions(seeds=(0, 1))["easy_nospec"]

            cfg0 = generate_variant(0, "easy")
            cfg1 = generate_variant(1, "easy")
            reply0 = "```\n" + render_base_source(subset[0].reference_base_source, cfg0) + "```"
            reply1 = "```\n" + render_base_source(subset[0].reference_base_source, cfg1) + "```"

            def _handler(n: int, _body: dict) -> tuple[int, dict]:
                reply = reply0 if n == 1 else reply1
                return 200, {
                    "choices": [{"message": {"content": reply}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 50, "completion_tokens": 25, "total_tokens": 75},
                }

            client1, calls1 = _mock_client(_handler)
            llm_cfg = LLMConfig(base_url="http://localhost:11434/v1", model="agent-qwen", cache_dir=cache_dir)
            with client1:
                recs1 = run_phase5_condition(cond, llm_cfg=llm_cfg, tasks=subset, output_dir=out_dir, client=client1)

            self.assertEqual(len(calls1), 2)
            self.assertEqual(calls1[0]["messages"], calls1[1]["messages"])
            self.assertEqual(len(recs1), 2)
            self.assertTrue(all(r["passed"] for r in recs1))
            self.assertEqual(count_cached_responses(cache_dir), 2)
            self.assertEqual(len(list(condition_cache_dir(cache_dir, "easy_nospec", variant_difficulty="easy", seed=0).glob("*.json"))), 1)
            self.assertEqual(len(list(condition_cache_dir(cache_dir, "easy_nospec", variant_difficulty="easy", seed=1).glob("*.json"))), 1)

            # Resuming with existing log makes 0 model calls
            client2, calls2 = _mock_client(lambda *_a: (500, {}))
            with client2:
                recs2 = run_phase5_condition(cond, llm_cfg=llm_cfg, tasks=subset, output_dir=out_dir, client=client2)
            self.assertEqual(len(calls2), 0)
            self.assertEqual(len(recs2), 2)

            # Rebuilding from the two separate per-seed cache folders also hits both caches with 0 model calls
            (out_dir / "easy_nospec.jsonl").unlink()
            client3, calls3 = _mock_client(lambda *_a: (500, {}))
            with client3:
                recs3 = run_phase5_condition(cond, llm_cfg=llm_cfg, tasks=subset, output_dir=out_dir, client=client3)
            self.assertEqual(len(calls3), 0)
            self.assertEqual(len(recs3), 2)
            self.assertTrue(all(r["cache_hit"] and r["passed"] for r in recs3))

    def test_resume_rejects_mismatched_model_temperature_or_max_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache_dir = root / "phase5_v1"
            out_dir = root / "runs"
            subset = [t for t in TASKS if t.task_id in {"w02_sum_positives", "f09_is_sorted"}]
            cond = build_phase5_conditions(seeds=(0,))["easy_spec"]

            cfg0 = generate_variant(0, "easy")
            w02_reply = "```\n" + render_base_source(subset[0].reference_base_source, cfg0) + "```"
            client1, _ = _mock_client(
                lambda *_a: (200, {"choices": [{"message": {"content": w02_reply}, "finish_reason": "stop"}], "usage": {}})
            )
            base_cfg = LLMConfig(base_url="http://localhost:11434/v1", model="agent-qwen", max_tokens=1024, cache_dir=cache_dir)
            with client1:
                run_phase5_condition(cond, llm_cfg=base_cfg, tasks=subset[:1], output_dir=out_dir, temperature=0.6, client=client1)

            # Direct runner must reject mismatches in model, temperature, or max_tokens with 0 HTTP calls
            for bad_kwargs, expected_field in (
                ({"llm_cfg": LLMConfig(base_url="http://localhost:11434/v1", model="other-model", max_tokens=1024, cache_dir=cache_dir), "temperature": 0.6}, "model"),
                ({"llm_cfg": base_cfg, "temperature": 0.2}, "temperature"),
                ({"llm_cfg": LLMConfig(base_url="http://localhost:11434/v1", model="agent-qwen", max_tokens=512, cache_dir=cache_dir), "temperature": 0.6}, "max_tokens"),
            ):
                bad_client, bad_calls = _mock_client(lambda *_a: (500, {}))
                with bad_client:
                    with self.assertRaisesRegex(LLMClientError, expected_field):
                        run_phase5_condition(cond, tasks=subset, output_dir=out_dir, client=bad_client, **bad_kwargs)
                self.assertEqual(len(bad_calls), 0)

            # CLI must also refuse mismatched settings before touching --reset-cache
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                rc_mismatch = run_phase5.main(
                    [
                        "--output-dir", str(out_dir),
                        "--cache-dir", str(cache_dir),
                        "--conditions", "easy_spec",
                        "--seeds", "0",
                        "--model", "agent-qwen",
                        "--temperature", "0.1",
                        "--max-tokens", "1024",
                        "--reset-cache",
                    ]
                )
            self.assertEqual(rc_mismatch, 2)
            self.assertIn("temperature", err_buf.getvalue())
            self.assertEqual(count_cached_responses(cache_dir), 1)  # cache was NOT wiped on aborted mismatch

            # Matching settings resume cleanly and finish the second task
            f09_reply = "```\n" + render_base_source(subset[1].reference_base_source, cfg0) + "```"
            client_ok, calls_ok = _mock_client(
                lambda *_a: (200, {"choices": [{"message": {"content": f09_reply}, "finish_reason": "stop"}], "usage": {}})
            )
            with client_ok:
                finished = run_phase5_condition(cond, llm_cfg=base_cfg, tasks=subset, output_dir=out_dir, temperature=0.6, client=client_ok)
            self.assertEqual(len(calls_ok), 1)
            self.assertEqual(len(finished), 2)
            self.assertTrue(all(r["passed"] for r in finished))


if __name__ == "__main__":
    unittest.main()
