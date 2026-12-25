# Phase 0 Design (Revised): Invented-Language Reasoning Benchmark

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
- **Types:** `int` (bounded to `3322` bits / `1000` digits in literals and `int()`; floor division `/` toward -infinity so `-7 / 2 == -4` and `-7 % 2 == 1`), `str` (double-quoted with `\"`, `\\`, `\n`, `\t`), `bool` (`true`, `false` — strictly distinct from `int`), `list` (`[e1, e2, ...]`), and `null`.
- **Canonical Runtime Formatting (`str()` and `print()`):** Identical across **all** variants regardless of keyword aliases:
  - `int` -> decimal digits (`-7`), `bool` -> `"true"` / `"false"`, `null` -> `"null"`, `str` -> raw string without outer quotes.
  - `list` -> `[elem1, elem2]` (`[]` if empty), with `str` elements double-quoted (`"..."` escaping `\" \\ \n \t`) and nested values formatted recursively (`[1, "hi", true, null]`). `print(a, ...)` joins formatted arguments with `" "` and appends `\n`.
- **Type & Equality Semantics:**
  - `==` and `!=` accept any types: values of different types are never equal (`1 == true` is `false`, `"1" == 1` is `false`, `[] == false` is `false`), and lists compare recursively element-by-element.
  - `<`, `<=`, `>`, `>=` require two `int`s or two `str`s (other/mixed types raise a runtime error) and do not chain.
- **Variables & Scoping:** Top-level bindings are global; assignments inside functions create or update locals only (preventing global leakage across test calls). All assignments require `let`:
  - `let x = 10`
  - `let xs[0] = 99`
- **Control Flow & Unsupported Constructs:** `if cond { ... }` / `else { ... }` (multi-line blocks), `while cond { ... }`, top-level `fn name(p1, p2) { ... }`, `return expr` / `return` (inside functions only). Explicitly unsupported: `for`, `elif`/`else if`, `break`, `continue`, `+=`/`-=` compound assignments, dot/method syntax, nested functions, and floats.
- **Built-ins:** `print(...)` (keyword-aliasable via `kw_print`), `len(seq)`, `push(list, val)` (mutates in place, returns `null`), `slice(seq, start, end)` (non-negative clamped `[start:end]`), `str(x)`, `int(s)`, `read_line()`, `read_int()`.

---

## 3. Variant Space, Collision Guardrails & Easy vs. Hard Presets
A deterministic RNG `random.Random(seed)` produces a `VariantConfig` + a rendered 1-page markdown spec (~55 lines, `< 4,200` chars / `< 1,100` tokens) from [SPEC_TEMPLATE.md](./SPEC_TEMPLATE.md).

### Easy vs. Hard Presets
| Dimension | Easy Variant | Hard Variant |
| --- | --- | --- |
| **Keywords** (`kw_var`, `kw_fn`, `kw_return`, `kw_if`, `kw_else`, `kw_while`, `kw_print`, `kw_true`, `kw_false`) | Sampled without collision from keyword pools (e.g. `bind`/`make`/`keep`, `func`/`proc`, `give`/`yield`, `when`/`check`, `otherwise`/`alt`, `spin`/`whilst`, `emit`/`show`, `verity`/`falsity`) | Same randomized keyword sampling across pools |
| **Built-in helper names** (`fn_len`, `fn_push`, `fn_slice`, `fn_str`, `fn_int`, `fn_read_line`, `fn_read_int`) | **Fixed** (`len`, `push`, `slice`, `str`, `int`, `read_line`, `read_int`) | **Varied** uniquely from alias pools (e.g. `extent`/`size`, `tack`/`append_val`, `crop`/`subseq`, `totext`/`as_str`, `tonum`/`parse_int`, `pull_line`/`next_line`, `pull_num`/`next_int`) |
| **Logical ops** (`op_and`, `op_or`, `op_not`) | Word keywords (`and`/`or`/`not` or randomized words like `both`/`either`/`flip`) | Word or symbolic (`&&`/`||`/`!`) |
| **Comparison & arithmetic ops** (`op_eq`, `op_ne`, `op_div`, `op_mod`) | Fixed symbols (`==`, `!=`, `/`, `%`) | Randomized from `eq`/`===`/`==`, `<>`/`neq`/`!=`, `div`/`/`, `mod`/`%` |
| **Comment style** | `#` | Randomized from `#`, `//`, `;;`, `%%` (never `--`; `//` never used for division) |
| **Block syntax** | `braces` (`{` ... `}`) or `indent` (`:` + 4-space indent) | Randomized across `braces`, `indent`, and `keywords` (`begin`/`end` or `do`/`done`) |
| **Argument & assignment order** | `target_first` (`kw_var x = expr`; `push(list, val)`, `slice(seq, a, b)`) | Can flip `assign_order` (`value_first`: `kw_var expr -> x` / `expr -> xs[i]`) and/or `builtin_arg_order` (`value_first`: `fn_push(val, list)`, `fn_slice(a, b, seq)`) |

### Strict Collision Prevention Rules
1. Every word token across `keywords`, `word operators`, `block delimiters`, and `built-in aliases` in a variant is sampled strictly without replacement (pairwise disjoint, never `"null"`).
2. All generator pools exclude common variable/function names, **and** the generator filters every candidate token against `TASK_RESERVED_NAMES` (the exact set of all identifiers appearing in task prompts, starter code, and reference ASTs, plus common defaults `i`, `j`, `k`, `n`, `m`, `x`, `y`, `a`, `b`, `c`, `s`, `xs`, `res`, `out`, `ans`, `total`, `count`, `idx`, `arr`, `lst`, `item`, `val`, `flag`, `found`, `ok`, `solve`, `main`). Phase 2/3 tests assert zero collisions across generated variants.

> [!NOTE]
> Why we vary `assign_order` and built-in argument order instead of reversing `(p1, p2)` vs `fn(a2, a1)` on user functions: flipping call arguments relative to parameter declarations would distort recursive algorithms for human readers, whereas `expr -> var`, `push(val, list)`, and `slice(start, end, seq)` match real language differences and catch Python memorization without obscuring problem logic.

---

## 4. Safety & Determinism Guardrails
- **Interpreter Sandbox (Phase 1):** No `exec`, `eval`, file I/O, or OS access. Entry points (`run`, `call`, `run_source`) raise only `SpecLangError` subclasses (catching `ValueError`, `RecursionError`, `MemoryError`). Enforces:
  - `STEP_LIMIT` (default `10,000` node evaluations per test run)
  - `EVAL_TIMEOUT_SEC` (default `1.0` s wall-clock deadline checked inside evaluator, formatting, and equality loops)
  - `MAX_PARSE_DEPTH` (`50` parser nesting levels) and `MAX_CALL_DEPTH` (`200` stack frames)
  - `MAX_INT_BITS` (`3322` bits / `MAX_INT_DIGITS = 1000`) in arithmetic, literals, `int()`, and `read_int()`
  - `MAX_OUTPUT_CHARS` (`64,000` chars), `MAX_COLLECTION_SIZE` (`10,000` elements/chars), and `MAX_COMPARE_NODES` (`50,000` nodes for `==`/`!=`, bounding shared DAG expansion)
  - Defensive copying of list arguments in `call()`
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
