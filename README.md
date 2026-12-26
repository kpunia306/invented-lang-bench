# Invented-Language Reasoning Benchmark

A small local benchmark testing whether a model (`agent-qwen`, built from `qwen3:4b-instruct` with an `8192`-token context via Ollama) can write, fix, and translate short programs in freshly generated languages described by a short specification, rather than relying on memorized syntax. On `Write` and `Fix`, `agent-qwen` did much better in plain Python (`100.0%` and `88.9%`) than in the invented languages.

## Question & Method

- **Question:** For this local `agent-qwen` (`4B`) setup on 26 programming tasks, how do pass rates change when syntax is unseen (`easy` vs `hard` variants), when the specification is omitted (`nospec`), and compared against plain Python 3 and a trivial `dummy` solver?
- **Execution:** A custom pure-Python interpreter runs invented-language programs only (never `exec`/`eval`, `step_limit=10,000`, `1.0s` per-case timeout). Python runs in a `python3 -I` subprocess in a temp directory after manual approval.
- **Variants:** From a seed and difficulty:
  - `easy` randomizes keywords, block mode (`braces` or `indent`), and logical word operators (`and`/`or`/`not` vs `both`/`either`/`flip`), keeping `#` comments, `/`/`%`/`==`/`!=` symbols, built-in names, and `target_first` order fixed.
  - `hard` randomizes comment prefixes (`#`, `//`, `;;`, `%%`), block mode (`braces`, `indent`, or `keywords` from `begin`/`end`, `do`/`done`, or `start`/`stop`), operators, built-in names, and `target_first` vs `value_first` order for assignments and built-in arguments.
- **Frozen Benchmark (`bench-freeze-v1`):** `26` tasks (`9 Write`, `9 Fix`, `8 Translate`) across seeds `0, 1, 2, 3` at `temperature=0.6`, `max_tokens=1024`, plus a constant-`0` `dummy` solver (`8` variants × `26` = `208` evals) and a plain-Python 3 baseline (`3` trials × `26` = `78` evals).
- **Post-Hoc Lenient Re-Grade:** After seeing the results, an exploratory script (`regrade_phase5_posthoc.py`) re-graded the saved invented-language replies under two relaxed rules: (1) fence-free reply -> treat entire reply as code; (2) code on opening fence line -> preserve that line.

## Results (`agent-qwen`, `qwen3:4b-instruct` 8k context)

Pooled frozen results from `regrade_phase5_posthoc.py` are shown first alongside post-hoc lenient scores over the same saved invented-language trials:

| Condition | `n` | Frozen Write | Frozen Fix | Frozen Translate | Frozen Overall | Post-hoc Overall (`Write` / `Fix` / `Translate`) |
|---|---:|---:|---:|---:|---:|---|
| `dummy` (constant `0`) | 208 | 0/72 (0.0%) | 0/72 (0.0%) | 0/64 (0.0%) | **0/208 (0.0%)** | — |
| `python` (plain Python 3) | 78 | 27/27 (100.0%) | 24/27 (88.9%) | 24/24 (100.0%)\* | **75/78 (96.2%)** | — |
| `easy_spec` (with spec, pooled) | 200 | 21/64 (32.8%) | 22/72 (30.6%) | 10/64 (15.6%) | **53/200 (26.5%)** | **66/200 (33.0%)** (`21/64` / `22/72` / `23/64`) |
| `hard_spec` (with spec, pooled) | 208 | 11/72 (15.3%) | 17/72 (23.6%) | 1/64 (1.6%) | **29/208 (13.9%)** | **49/208 (23.6%)** (`16/72` / `19/72` / `14/64`) |
| `easy_nospec` (no spec, pooled) | 208 | 0/72 (0.0%) | 11/72 (15.3%) | 0/64 (0.0%) | **11/208 (5.3%)** | **16/208 (7.7%)** (`0/72` / `16/72` / `0/64`) |
| `hard_nospec` (no spec, pooled) | 208 | 0/72 (0.0%) | 14/72 (19.4%) | 0/64 (0.0%) | **14/208 (6.7%)** | **19/208 (9.1%)** (`0/72` / `19/72` / `0/64`) |

The spec mattered clearly for `Write` and `Translate` (zero without it). For `Fix` the gap was smaller: `30.6%` vs `15.3%` (`easy`), `23.6%` vs `19.4%` (`hard`).

Notes:
- `run_phase5.py --report-only` shows deduplicated numbers (keeping the latest attempt per trial, `n=104` per invented condition): `easy_spec` `24/104 (23.1%)`, `hard_spec` `13/104 (12.5%)`, `easy_nospec` `5/104 (4.8%)`, `hard_nospec` `7/104 (6.7%)`. The pooled frozen column in the table comes from `regrade_phase5_posthoc.py`.
- Across all `824` pooled invented trials (`107/824 -> 150/824`), `41` of the `43` post-hoc gains came from extraction changes and `2` (`f05_div_parts` in `hard_spec`) came from `timeout` rows passing when the unchanged code was re-graded.
- In `python`, `3` trials initially logged as `approval_denied` were retried with `--retry-denied` and approved (`78` unique graded trials; `0` excluded).

## Limitations

- **Single 4B model & 26 small tasks:** Only local `agent-qwen` (`qwen3:4b-instruct`) was tested on 26 introductory problems; these findings describe this single setup only.
- **Two overlapping runs pooled:** Two concurrent `run_phase5.py` runs overlapped at `temperature=0.6` (`416` trials in Run 1, `408` in Run 2, which skipped the first 8 `easy-0` Write tasks already logged), interleaving two attempts per trial, and `2` of the `6` `timeout` rows in `hard_spec` passed when the unchanged code was re-graded. Both runs are kept and pooled rather than selecting one run afterward.
- **Post-hoc analysis chosen after seeing results:** `regrade_phase5_posthoc.py` was written after inspecting why `115` replies hit `no_code_found` and `25` failed on opening-fence code; it is exploratory and does not change the frozen benchmark.
- **Python `Translate` (\*) is not like-for-like:** Invented `Translate` provides working Python code to translate into the target variant, whereas `python` prompts from an English algorithm description. Compare `Write` and `Fix` for direct Python baselines.
- **`Fix` prompts leak syntax:** Showing buggy starter code in `Fix` exposes the variant's keywords and block/assignment conventions, yielding `15.3%–19.4%` (`22.2%–26.4%` post-hoc) on no-spec `Fix`, compared with `0/144` `Write` and `0/128` `Translate` without the spec.

## Authorship

AI wrote the code, tests, tasks and spec. A second AI reviewed the work and recommended controls. I ran the main experiments, approved the Python snippets and accepted the controls. The coding AI ran the smoke tests and dummy check, and a second copy of the main run.

## Setup & Reproducing

- **Requirements:** Python `3.10+` (tested in a fresh `.venv` on `3.13.9`), `httpx`, `python-dotenv`, and Ollama (for live model runs).
- **Install & configure:**
  ```bash
  python3 -m venv .venv
  .venv/bin/pip install httpx python-dotenv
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
  .venv/bin/python -u regrade_phase5_posthoc.py
  ```
