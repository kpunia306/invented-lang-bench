# Manual Try Tasks (with `examples/hard_manual_spec.md` for `agent-qwen`)

Send the contents of `examples/hard_manual_spec.md` followed by one task below to `agent-qwen` (e.g. in `ollama run agent-qwen`) and see if it obeys every rule.

---

## Task 1 — Easy Write
Read one integer `n` using `pull_num()`.
For each integer `i` from `1` to `n` inclusive:
- if `i` is odd, print `i * i` on its own line;
- if `i` is even, print `i + 1` on its own line.
If `n <= 0`, print `0` once.

Return only a single code block in the specified language.

---

## Task 2 — Easy Fix
The function `count_matches(xs, target)` below should return how many elements in list `xs` equal `target` (treating different types like `1` and `verity` as NOT equal). Fix the bugs without changing its signature, and return only the corrected code block:

```
proc count_matches(xs, target) begin
    stow 0 -> hits
    stow 1 -> idx
    whilst idx < extent(xs) begin
        when xs[idx] <> target begin
            stow hits + 1 -> hits
        end
        stow idx + 1 -> idx
    end
    yield hits
end
```

---

## Task 3 — Easy Translate
Translate this Python function into the specified language. Return only a single code block:

```python
def bounded_evens(nums: list[int], limit: int) -> list[int]:
    out = []
    for x in nums:
        if x % 2 == 0 and x <= limit:
            out.append(x)
    return out
```
