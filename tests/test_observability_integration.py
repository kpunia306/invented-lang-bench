"""Tests for optional agent_obs tracing in invented-lang-bench live trials."""

from __future__ import annotations

import http.server
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

try:
    import agent_obs
except ImportError:
    agent_obs = None  # type: ignore[assignment]
import invented_lang.grader as grader
from invented_lang import generate_variant, load_llm_config, TASKS_BY_ID


class TestProject2Observability(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.db_path = self.tmp / "p2_obs.db"
        self.cache_dir = self.tmp / "cache"
        self.log_path = self.tmp / "p2_runs.jsonl"

    def tearDown(self) -> None:
        if agent_obs is not None:
            agent_obs.shutdown(timeout=1.0)
        self._tmp.cleanup()

    def test_trial_runs_cleanly_when_agent_obs_unavailable(self) -> None:
        task = TASKS_BY_ID["w01_first_squares"]
        cfg = generate_variant(0, "easy")
        with patch.dict(sys.modules, {"agent_obs": None}):
            import importlib

            importlib.reload(grader)
            self.assertIsNone(grader.agent_obs)
            rec = grader.run_trial(
                task,
                llm_cfg=load_llm_config(base_url="http://127.0.0.1:9/v1", timeout_sec=0.2, cache_dir=self.cache_dir),
                cfg=cfg,
                seed=0,
                condition="easy_spec",
                use_cache=False,
            )
            self.assertEqual(rec["error_type"], "api_error")
            self.assertNotIn("obs_run_id", rec)
        import importlib

        importlib.reload(grader)

    @unittest.skipIf(agent_obs is None, "agent_obs package not installed")
    def test_live_and_cached_trials_trace_task_seed_model_condition_pass_fail_cache_hit(self) -> None:
        task = TASKS_BY_ID["w01_first_squares"]
        cfg = generate_variant(2, "easy")
        from invented_lang.renderer import render_base_source

        valid_reply = "```txt\n" + render_base_source(task.reference_base_source, cfg) + "\n```"
        bad_reply = "```txt\nbad code ???\n```"

        replies = [
            (200, {"choices": [{"finish_reason": "stop", "message": {"content": valid_reply}}], "usage": {"prompt_tokens": 210, "completion_tokens": 45, "total_tokens": 255}}),
            (200, {"choices": [{"finish_reason": "stop", "message": {"content": bad_reply}}], "usage": {"prompt_tokens": 210, "completion_tokens": 10, "total_tokens": 220}}),
            (500, {"error": "upstream boom"}),
        ]
        idx = {"i": 0}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                n = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(n)
                code, body = replies[idx["i"]]
                idx["i"] += 1
                raw = json.dumps(body).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *args: object) -> None:
                return

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            llm_cfg = load_llm_config(
                base_url=f"http://127.0.0.1:{srv.server_address[1]}/v1",
                model="test-qwen",
                max_tokens=256,
                timeout_sec=5.0,
                cache_dir=self.cache_dir,
            )
            env_patch = {
                "OBS_ENABLED": "1",
                "OBS_DB_PATH": str(self.db_path),
                "OBS_STORE_CONTENT": "1",
            }
            with patch.dict(os.environ, env_patch):
                # 1. Live miss -> PASS (cache_hit=False)
                r1 = grader.run_trial(task, llm_cfg=llm_cfg, cfg=cfg, seed=2, trial=0, condition="easy_spec", use_cache=True)
                # 2. Same request with cache -> HIT (cache_hit=True, no HTTP call consumed)
                r2 = grader.run_trial(task, llm_cfg=llm_cfg, cfg=cfg, seed=2, trial=0, condition="easy_spec", use_cache=True)
                # 3. Different trial -> FAIL eval
                r3 = grader.run_trial(task, llm_cfg=llm_cfg, cfg=cfg, seed=2, trial=1, condition="easy_spec", use_cache=True)
                # 4. API HTTP 500 -> api_error
                r4 = grader.run_trial(task, llm_cfg=llm_cfg, cfg=cfg, seed=2, trial=2, condition="easy_spec", use_cache=True)
                agent_obs.flush(timeout=2.0)
        finally:
            srv.shutdown()
            srv.server_close()

        self.assertTrue(r1["passed"])
        self.assertFalse(r1["cache_hit"])
        self.assertTrue(r2["passed"])
        self.assertTrue(r2["cache_hit"])
        self.assertFalse(r3["passed"])
        self.assertEqual(r4["error_type"], "api_error")

        for r in (r1, r2, r3, r4):
            r["condition"] = "easy_spec"
        self.log_path.write_text("\n".join(json.dumps(r) for r in (r1, r2, r3, r4)) + "\n", encoding="utf-8")

        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            runs = conn.execute("SELECT * FROM runs ORDER BY started_at ASC").fetchall()
            self.assertEqual(len(runs), 4)
            self.assertEqual([r["status"] for r in runs], ["completed", "completed", "failed", "error"])
            for r in runs:
                self.assertEqual(r["source"], "invented-lang-bench")
                self.assertEqual(r["model"], "test-qwen")
                self.assertEqual(r["name"], "w01_first_squares")
                tags = json.loads(r["tags_json"])
                self.assertEqual(tags["task_id"], "w01_first_squares")
                self.assertEqual(tags["seed"], 2)
                self.assertEqual(tags["condition"], "easy_spec")

            llm_steps = conn.execute(
                "SELECT run_id, status, cache_hit, prompt_tokens FROM steps WHERE step_type = 'llm' ORDER BY rowid ASC"
            ).fetchall()
            self.assertEqual([s["cache_hit"] for s in llm_steps], [0, 1, 0, 0])
            self.assertEqual([s["status"] for s in llm_steps], ["ok", "cache_hit", "ok", "error"])

            scores = conn.execute(
                "SELECT s.value, s.label FROM scores s JOIN runs r ON r.id = s.run_id WHERE s.name = 'eval_pass' ORDER BY r.started_at ASC"
            ).fetchall()
            self.assertEqual([(sc["value"], sc["label"]) for sc in scores], [(1.0, "passed"), (1.0, "passed"), (0.0, "syntax_error"), (0.0, "api_error")])
        finally:
            conn.close()

        # Re-importing JSONL with obs_run_id skips all 4 live-traced runs
        imp = agent_obs.import_jsonl(self.db_path, self.log_path)
        self.assertEqual(imp["imported"], 0)
        self.assertEqual(imp["skipped"], 4)
        self.assertEqual(imp["failed"], 0)

    def test_tracing_disabled_writes_no_rows(self) -> None:
        task = TASKS_BY_ID["w01_first_squares"]
        cfg = generate_variant(0, "easy")
        with patch.dict(os.environ, {"OBS_ENABLED": "0", "OBS_DB_PATH": str(self.db_path)}):
            rec = grader.run_trial(
                task,
                llm_cfg=load_llm_config(base_url="http://127.0.0.1:9/v1", timeout_sec=0.2, cache_dir=self.cache_dir),
                cfg=cfg,
                seed=0,
                condition="easy_spec",
                use_cache=False,
            )
        self.assertNotIn("obs_run_id", rec)
        self.assertFalse(self.db_path.exists())


if __name__ == "__main__":
    unittest.main()
