# Language Specification (Variant hard-manual-01 — hard)

## 1. Comments, Lines & Blocks
- Comments: start with `;;` and run to the end of the line.
- Statements: one statement per line (newlines end statements; blank lines are ignored).
- Blocks: open with `begin` at the end of the header line and close with `end` on its own line; for `otherwise`, close the `when` block and open `otherwise` with `end otherwise begin` (or `end` on one line and `otherwise begin` on the next).

## 2. Types, Truthiness & Formatting
- Types: `int` (`42`, `-7`, bounded integer size), `str` (`"text"`, escapes `\" \\ \n \t`), `bool` (`verity`, `falsity`), `list` (`[1, 2, 3]`), and `null`.
- Truthiness: `falsity`, `0`, `""`, `[]`, and `null` are falsy; all other values are truthy. `bool` is NOT an `int`.
- Canonical `totext` / `emit` output (identical in every variant):
  - `int` -> decimal digits (`-7`), `bool` -> `"true"` or `"false"`, `null` -> `"null"`, `str` -> raw text (no outer quotes).
  - `list` -> `[elem1, elem2]` (`[]` if empty); inside lists, strings are double-quoted with `\" \\ \n \t` escaped, and nested values format recursively (example: `[1, "hi", true, null]`).

## 3. Variables & Assignment
- Every variable creation, variable update, or 1D list-element update (`xs[i]`) must use `stow`:
  - `stow <expr> -> <name>` and `stow <expr> -> <name>[<index>]` (value first, then `->`, then target).
- Scope: top-level variables are global; assignments inside functions create or update locals only.

## 4. Operators (lowest to highest precedence)
1. Logical OR: `||` (short-circuiting, returns `verity`/`falsity`)
2. Logical AND: `&&` (short-circuiting, returns `verity`/`falsity`)
3. Logical NOT: `! <expr>` (returns `verity`/`falsity`)
4. Comparisons (do NOT chain): `eq` (equal), `<>` (not equal), `<`, `<=`, `>`, `>=`. Cross-type `eq` returns `falsity` and `<>` returns `verity` (e.g. `1 eq verity` and `"1" eq 1` are `falsity`); lists compare recursively. Ordering (`<`, `<=`, `>`, `>=`) allows only two `int`s or two `str`s and errors otherwise.
5. Add / Subtract / String join: `+`, `-` (`+` adds two `int`s or joins two `str`s; mixed types error).
6. Multiply / Floor-Div / Modulo: `*`, `div` (floor division toward -infinity: `7 div 2` is `3`, `-7 div 2` is `-4`), `mod` (`-7 mod 2` is `1`; zero divisor raises a runtime error).
7. Unary minus: `-<expr>`
8. Indexing (0-based, `0 <= i < extent(seq)`): `<expr>[<index>]`

## 5. Control Flow, Functions & Unsupported Features
```
when <cond> begin
    <stmt>
end otherwise begin
    <stmt>
end

whilst <cond> begin
    <stmt>
end

proc name(p1, p2) begin
    <stmt>
end
```
- `yield <expr>` (or bare `yield` for `null`; only inside `proc`). Calls evaluate args left-to-right; falling off returns `null`.
- Not supported: `for`, `elif`/`else if` (nest `when` in `otherwise`), `break`, `continue`, `+=`/`-=`, dot/method syntax (`xs.append(...)`), nested functions, or floats.

## 6. Built-in Functions
- `emit(a, ...)`: print 0+ values separated by `" "` with trailing `\n` (using canonical formatting above).
- `extent(seq)`: integer length of `str` or `list`.
- `tack(item, list)`: append `item` to `list` in place and return `null` (item first, list second; do NOT assign its return value back to `list`).
- `crop(start, end, seq)`: return new substring or sublist for indices `0 <= start <= end` (clamped to `extent(seq)`).
- `totext(x)`, `tonum(s)`: format value using canonical rules; parse decimal `str` to `int`.
- `pull_line()`, `pull_num()`: read next input line as `str` or decimal `int`.

## 7. Quick Example
```
;; Quick example: trace steps until 1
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
```
