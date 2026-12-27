# Invented-Language Reasoning Benchmark

A small local benchmark testing whether a model (`agent-qwen`, built from `qwen3:4b-instruct` with an `8192`-token context via Ollama) can write, fix, and translate short programs in freshly generated languages described by a short specification, rather than relying on memorized syntax. Even after fixing prompt formatting in `v2`, `agent-qwen` performed much better on `Write` and `Fix` in plain Python (`100.0%` and `88.9%`) than in the invented languages (`22.2%` and `55.6%` on `easy_spec`).

## Question & Method

- **Question:** For this local `agent-qwen` (`4B`) setup on 26 programming tasks, how do pass rates change when syntax is unseen (`easy` vs `hard` variants), when the specification is omitted (`nospec`), and compared against plain Python 3 and a trivial `dummy` solver?
- **Execution:** A custom pure-Python interpreter runs invented-language programs only (never `exec`/`eval`, `step_limit=10,000`, `1.0s` per-case timeout). Python runs in a `python3 -I` subprocess in a temp directory after manual approval.
- **Variants:** From a seed and difficulty:
  - `easy` randomizes keywords, block mode (`braces` or `indent`), and logical word operators (`and`/`or`/`not` vs `both`/`either`/`flip`), keeping `#` comments, `/`/`%`/`==`/`!=` symbols, built-in names, and `target_first` order fixed.
  - `hard` randomizes comment prefixes (`#`, `//`, `;;`, `%%`), block mode (`braces`, `indent`, or `keywords` from `begin`/`end`, `do`/`done`, or `start`/`stop`), operators, built-in names, and `target_first` vs `value_first` order for assignments and built-in arguments.
- **Prompt Versions (`v1` vs `v2`):**
  - **`v1 prompt` (`bench-freeze-v1`, logs in `runs/phase5/`):** `26` tasks (`9 Write`, `9 Fix`, `8 Translate`) across seeds `0, 1, 2, 3` (`temperature=0.6`, `max_tokens=1024`), plus a constant-`0` `dummy` solver (`208` evals) and plain Python 3 (`3` trials × `26` = `78` evals). The `v1` invented prompts did not show literal triple backticks (` ``` `), while the Python prompt explicitly showed ```` ```python ````, so **`v1` invented-vs-Python gaps (and `v1` extraction failures) are confounded by prompt formatting**.
  - **`v2 prompt` (`bench-freeze-v2`, logs in `runs/phase5_v2/`):** Updated only [`build_prompt_messages`](invented_lang/grader.py) in `invented` mode to require ` ``` ` on its own opening and closing lines; tasks, variant specs, interpreter, and `extract_code_block` are unchanged. Reran all four invented conditions serially with `--no-cache` (`1` trial × `4` seeds × `26` tasks = `104` per condition, `416` calls total, `0` Ollama overlaps in live `agent_obs` traces). `dummy` and `python` were not rerun. The `25`-trial before/after serial control logs on the `5` affected `easy_spec` `Translate` tasks (`no_code_found` `23/25 -> 0/25`, passes `0/25 -> 10/25`, all `10` new passes from `t04_collatz_steps` `5/5` and `t05_is_palindrome` `5/5`) are saved in `runs/phase7_before/easy_spec.jsonl` and `runs/phase7_after/easy_spec.jsonl`.

## Results (`agent-qwen`, `qwen3:4b-instruct` 8k context)

### `v2 prompt` (`bench-freeze-v2`, serial, `--no-cache`) vs `v1 prompt` (`bench-freeze-v1`)

| Condition | `v1` Dedup Pass (`n=104`) | `v1` Dedup `no_code_found` | `v1` Pooled Pass (`runs/phase5/`) | `v2` Pass (`n=104`) | `v2` `Write` / `Fix` / `Translate` | `v2` `no_code_found` |
|---|---:|---:|---:|---:|---|---:|
| `dummy` (`v1`, constant `0`) | — | — | **0/208 (0.0%)** | — | — | — |
| `python` (`v1`, plain Python 3) | — | — | **75/78 (96.2%)** | — | (`27/27` / `24/27` / `24/24`\*) | — |
| `easy_spec` | 24/104 (23.1%) | 21/104 (20.2%) | 53/200 (26.5%) | **39/104 (37.5%)** | `8/36` / `20/36` / `11/32` | **0/104 (0.0%)** |
| `hard_spec` | 13/104 (12.5%) | 37/104 (35.6%) | 29/208 (13.9%) | **24/104 (23.1%)** | `5/36` / `12/36` / `7/32` | **0/104 (0.0%)** |
| `easy_nospec` | 5/104 (4.8%) | 0/104 (0.0%) | 11/208 (5.3%) | **17/104 (16.3%)** | `0/36` / `17/36` / `0/32` | **0/104 (0.0%)** |
| `hard_nospec` | 7/104 (6.7%) | 0/104 (0.0%) | 14/208 (6.7%) | **13/104 (12.5%)** | `0/36` / `13/36` / `0/32` | **0/104 (0.0%)** |
| **Combined invented** | **49/416 (11.8%)** | **58/416 (13.9%)** | **107/824 (13.0%)** | **93/416 (22.4%)** | `13/144` / `62/144` / `18/128` | **0/416 (0.0%)** |

#### `v2` Pass Rate by Task Type: With Spec vs No Spec

*Found after the run (exploratory breakdown observed after inspecting `v2` results, not predicted before running):*

| Task Type | With Spec (`easy_spec` + `hard_spec`) | No Spec (`easy_nospec` + `hard_nospec`) | Spec Gap |
|---|---:|---:|---:|
| `Write` | 13/72 (18.1%) | 0/72 (0.0%) | +18.1 pp |
| `Fix` | 32/72 (44.4%) | 30/72 (41.7%) | +2.8 pp |
| `Translate` | 18/64 (28.1%) | 0/64 (0.0%) | +28.1 pp |
| **Total (`v2`)** | **63/208 (30.3%)** | **30/208 (14.4%)** | **+15.9 pp** |

- **Extraction impact:** `no_code_found` fell from `58/416 (13.9%)` (`v1` dedup; `115/824` pooled) to **`0/416 (0.0%)`** in `v2`, and post-hoc extraction deltas on `v2` dropped to `+1` (`93/416 -> 94/416`, `f06_binary_search` in `hard_nospec`) vs `+43` on `v1` (`107/824 -> 150/824`: `easy_spec 66/200`, `hard_spec 49/208`, `easy_nospec 16/208`, `hard_nospec 19/208`).
- **Task-level `v1` (dedup) vs `v2` (`26` tasks, `4` seeds per condition):** Combined across all 4 conditions (`16` evals/task), **`15` tasks improved, `7` stayed the same (`4` at `0/16`), and `4` got worse** (notably `w01_first_squares` `5/16 -> 1/16`, where `v1` never hit `no_code_found` and `v2` lost 4 spec trials to generation/logic bugs at `temperature=0.6`: top-level `give`/`yield`, `loopwhile i = 1 to n:`, omitted loop initialization, and hardcoding `store 0 -> n`). Per condition (`26` tasks each): `easy_spec` (`12` improved / `9` same / `5` worse), `hard_spec` (`8` / `15` / `3`), `easy_nospec` (`5` / `21` / `0`), `hard_nospec` (`4` / `22` / `0`).
- **Spec vs `nospec`:** With `v2`, the spec still mattered clearly for `Write` (`13/72` with spec vs `0/72` without) and `Translate` (`18/64` vs `0/64`). For `Fix`, explicit bare-fence instructions also stopped Python-fence drift and opening-fence syntax errors (e.g., `easy_nospec` `f07_reverse_list` went `0/4 -> 4/4`), raising `Fix` to `55.6%` vs `47.2%` (`easy`) and `33.3%` vs `36.1%` (`hard`).
- In `v1` `python`, `3` trials initially logged as `approval_denied` were retried with `--retry-denied` (`78` graded trials, `0` excluded).

## Limitations

- **Single 4B model & 26 small tasks:** Only local `agent-qwen` (`qwen3:4b-instruct`) was tested on 26 introductory problems; these findings describe this single setup only.
- **`v1` prompt formatting confound:** Because `v1` invented prompts did not show literal ` ``` ` backticks while the Python prompt explicitly showed ```` ```python ````, **`v1` invented-vs-Python gaps are confounded** (alongside `v1`'s `115` `no_code_found` replies and `25` opening-fence syntax failures). `v2` removes `no_code_found` (`0/416`) while keeping tasks, specs, and grading identical.
- **`v1` overlapping runs vs `v2` serial run:** In `v1`, two concurrent `run_phase5.py` runs overlapped at `temperature=0.6` (`416` + `408` trials, causing `6` `hard_spec` timeouts of which `2` `f05_div_parts` trials passed on recheck); `run_phase5.py --report-only` deduplicates to `n=104`, while `regrade_phase5_posthoc.py` pools both runs (`n=200`/`208`). `v2` ran once strictly serially (`--no-cache`, `0` overlaps, `0` timeouts, `0` excluded).
- **Post-hoc analysis chosen after seeing `v1` results:** `regrade_phase5_posthoc.py` was written after inspecting `v1` logs and is exploratory.
- **Python `Translate` (\*) is not like-for-like:** Invented `Translate` gives working Python code to translate, whereas `python` prompts from an English algorithm description.
- **`Fix` prompts leak syntax:** Buggy starter code in `Fix` exposes variant keywords, blocks, and assignment order (`47.2%` `easy_nospec` Fix and `36.1%` `hard_nospec` Fix in `v2`, vs `0/144` `Write` and `0/128` `Translate` without the spec).

## Authorship

AI wrote the code, tests, tasks, specs, and `v2` prompt update. A second AI reviewed the work and recommended controls. I ran the `v1` main experiments, approved the Python snippets, and accepted the controls. The coding AI ran the `v1` smoke/dummy checks, a second overlapped copy of `v1`, and the `v2` serial rerun.

## Setup & Reproducing

- **Requirements:** Python `3.10+` (tested in `.venv` on `3.13.9`), `httpx>=0.27,<1.0` and `python-dotenv>=1.0,<2.0` (`requirements.txt`), and Ollama (for live model runs).
- **Install & configure:**
  ```bash
  python3 -m venv .venv
  .venv/bin/pip install -r requirements.txt
  cp .env.example .env
  ```
- **Create `agent-qwen` in Ollama:**
  ```bash
  ollama pull qwen3:4b-instruct
  printf 'FROM qwen3:4b-instruct\nPARAMETER num_ctx 8192\n' > /tmp/agent-qwen.Modelfile
  ollama create agent-qwen -f /tmp/agent-qwen.Modelfile
  ```
- **Run tests & saved-log reports (`0` model calls):**
  ```bash
  .venv/bin/python -m unittest discover -s tests -t .
  .venv/bin/python -u run_phase5.py --report-only
  .venv/bin/python -u run_phase5.py --report-only --output-dir runs/phase5_v2 --conditions easy_spec hard_spec easy_nospec hard_nospec
  .venv/bin/python -u regrade_phase5_posthoc.py
  ```
