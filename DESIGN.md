# Phase 0 Design: Invented-Language Reasoning Benchmark

## 1. Goal & Motivation
Build a pure-Python standard-library language (`Base` syntax + deterministic variant generator + safe AST interpreter) to measure whether an LLM can **read a one-page spec and solve coding tasks in a language it has never seen**, rather than recalling memorized Python/JS solutions.

- Primary local model (verified installed): `agent-qwen` (`qwen3:4b-instruct`, 2.5 GB, `8192`-token context via Ollama `0.31.2` at `http://localhost:11434/v1`, `$0` cost).
- Minimal HTTP dependency (`httpx` + `python-dotenv`, same pattern as Project 1) ONLY for the OpenAI-compatible client; the interpreter, variant generator, task renderer, and grader use **Python stdlib only**.
- Every LLM response is cached on disk (`RESPONSE_CACHE_DIR`) so reruns cost `$0` and seconds.
- Model-generated code is **never** passed to Python `exec`/`eval`; it runs solely inside our bounded AST interpreter.

---

## 2. Base Language (`Base` / Canonical Reference Syntax)
Reference solutions in Phase 3 are written once in the fixed canonical **Base** syntax and parsed into an AST, then automatically rendered into any generated variant.

### Base Syntax Summary
- **Comments:** `# to end of line`
- **Blocks:** Braces `{ ... }` with newline-terminated statements.
- **Types:** `int` (Python arbitrary-precision int), `str` (double-quoted with `\"`, `\\`, `\n`, `\t`), `bool` (`true`, `false` — strictly distinct from `int` in arithmetic and equality), `list` (`[e1, e2, ...]`), and `null`.
- **Variables & Scoping:** Global scope for top-level bindings; function-local scope inside `fn` (can read globals, cannot silently mutate globals; assignment creates/updates a local binding). All assignments require `let`:
  - `let x = 10`
  - `let xs[0] = 99`
- **Control Flow:**
  - `if cond { ... }` / `else { ... }` (no `elif`; nest `if` inside `else`)
  - `while cond { ... }`
  - `fn name(p1, p2) { ... }`
  - `return expr` / `return`
- **Built-ins:** `print(...)` (keyword-aliasable via `kw_print`), `len(seq)`, `push(list, val)` (mutates in place, returns `null`), `slice(seq, start, end)` (non-negative clamped `[start:end]`), `str(x)`, `int(s)`, `read_line()`, `read_int()`.

---

## 3. Variant Space & Easy vs. Hard Presets
A deterministic RNG `random.Random(seed)` produces a `VariantConfig` JSON + a rendered 1-page markdown spec (~45 lines, < 2,500 chars) from [SPEC_TEMPLATE.md](./SPEC_TEMPLATE.md).

### What Can Vary
| Dimension | Easy Variant | Hard Variant | Collision Guarantees |
| --- | --- | --- | --- |
| **Keywords** (`kw_var`, `kw_fn`, `kw_return`, `kw_if`, `kw_else`, `kw_while`, `kw_print`, `kw_true`, `kw_false`) | Sampled uniquely from clean pools (e.g. `bind`/`make`/`keep`, `func`/`proc`, `give`/`ret`, `when`/`check`, `otherwise`/`alt`, `spin`/`whilst`, `emit`/`show`, `yes`/`no`) | Same randomized keyword sampling across a wider pool | Disjoint across all roles; never matches builtin names (`len`, `push`, `slice`, `str`, `int`, `read_line`, `read_int`) or task identifiers |
| **Logical ops** (`op_and`, `op_or`, `op_not`) | Word keywords (`and`/`or`/`not` or randomized words like `both`/`either`/`flip`) | Word or symbolic (`&&`/`||`/`!`) | Never collides with keywords or arithmetic symbols |
| **Comparison & arithmetic ops** (`op_eq`, `op_ne`, `op_div`, `op_mod`) | Fixed symbols (`==`, `!=`, `/`, `%`) | Randomized from `eq`/`===`/`==`, `<>`/`neq`/`!=`, `div`/`/`, `mod`/`%` | Word ops (`eq`, `neq`, `div`, `mod`) reserved from identifier/keyword pools |
| **Comment style** | `#` | Randomized from `#`, `//`, `;;`, `%%` | Never `--` (avoids `- -x` clashes); `//` never used for division |
| **Block syntax** | `braces` (`{` ... `}`) or `indent` (`:` + 4-space indent) | Randomized across `braces`, `indent`, and `keywords` (`begin`/`end` or `do`/`done`) | Exact line/indent stack in lexer; `block_open`/`block_close` reserved |
| **Argument & assignment order** | `target_first` (`kw_var x = expr`; `push(list, val)`, `slice(seq, a, b)`) | Can flip `assign_order` (`value_first`: `kw_var expr -> x` / `expr -> xs[i]`) and/or `builtin_arg_order` (`value_first`: `push(val, list)`, `slice(a, b, seq)`) | `->` is unused elsewhere in expressions |

> [!NOTE]
> Why we vary `assign_order` and `builtin_arg_order` instead of reversing `(p1, p2)` vs `fn(a2, a1)` on user functions: flipping user-call argument order relative to the header would create unnatural bugs even for human readers, whereas `value -> var`, `push(val, list)`, and `slice(start, end, seq)` are common across real languages and directly catch Python memorization without obscuring algorithm logic.

---

## 4. Safety & Determinism Guardrails
- **Interpreter Sandbox (Phase 1):** No `exec`, `eval`, file I/O, or OS access. Enforces:
  - `STEP_LIMIT` (default `10,000` node evaluations per test run)
  - `EVAL_TIMEOUT_SEC` (default `1.0` s wall-clock deadline checked inside evaluator loop)
  - `MAX_CALL_DEPTH` (`200` stack frames)
  - `MAX_OUTPUT_CHARS` (`64,000` chars) and `MAX_COLLECTION_SIZE` (`10,000` elements/chars)
- **AST-Driven Variant Rendering (Phase 2/3):** Reference solutions are parsed into ASTs and pretty-printed from ASTs into each variant, guaranteeing `parse(render(ast, cfg), cfg)` equivalence and preventing string-replacement bugs inside comments or string literals.
- **Test Isolation (Phase 3/4):** Each hidden test case runs in a fresh interpreter instance (fresh global state, fresh `stdin_lines`, fresh argument lists). For function-based tasks, the grader executes top-level definitions and invokes `interpreter.call(entry_fn, args)` directly.

---

## 5. Evaluation & Project 1 Integration Plan (Phases 4–6)
- **Task Suite (Phase 3):** 24 tasks (8 Write, 8 Fix, 8 Translate), split across `easy`, `medium`, and `hard` difficulties, with hidden test cases + AST-rendered reference solutions verified across variants.
- **Direct Solver Loop (Phase 4):** Prompt = rendered 1-page spec + task text -> extract code fence -> run interpreter on hidden tests -> classify error (`passed`, `no_code_found`, `syntax_error`, `runtime_error`, `timeout`, `step_limit`, `wrong_output`). Log full JSONL + cache responses.
- **Controls (Phase 5):**
  1. Spec vs. **no spec** (detects lucky guessing)
  2. **Easy vs. hard** variants (measures syntax adaptation vs. keyword renaming)
  3. **Dummy solver** (always returns a trivial constant/print; verifies grader pass rate ~0%)
  4. **Plain Python tasks** (separates algorithmic ability on a 4B model from invented-language comprehension)
- **Project 1 Agent Integration (Phase 6):** Invoke Project 1 (`../cli-coding-agent/agent.py`) inside a temporary workspace containing `SPEC.md`, `TASK.md`, starter code (for Fix tasks), and a small `test_task.py` `unittest` harness that invokes our read-only interpreter with `--eval` (allowing `agent.py`'s `EvalApprover` to run `python3 -m unittest` safely without modifying Project 1). Final grading still runs hidden test cases separately outside the agent's workspace.
