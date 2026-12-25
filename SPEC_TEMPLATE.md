# Language Specification (Variant {{variant_id}} — {{difficulty}})

## 1. Comments, Lines & Blocks
- Comments: start with `{{comment_prefix}}` and run to the end of the line.
- Statements: one statement per line (newlines end statements; blank lines are ignored). Top-level statements run directly from top to bottom; no `main` function is called automatically.
- Blocks: {{block_rule}}

## 2. Types, Truthiness & Formatting
- Types: `int` (`42`, `-7`, bounded integer size), `str` (`"text"`, escapes `\" \\ \n \t`), `bool` (`{{kw_true}}` = boolean true, `{{kw_false}}` = boolean false), `list` (`[1, 2, 3]`), and `null`.
- Truthiness: `{{kw_false}}`, `0`, `""`, `[]`, and `null` are falsy; all other values are truthy. `bool` is NOT an `int`.
- Canonical `{{fn_str}}` / `{{kw_print}}` output (identical in every variant):
  - `int` -> decimal digits (`-7`), `bool` -> `"true"` or `"false"`, `null` -> `"null"`, `str` -> raw text (no outer quotes).
  - `list` -> `[elem1, elem2]` (`[]` if empty); inside lists, strings are double-quoted with `\" \\ \n \t` escaped, and nested values format recursively (example: `[1, "hi", true, null]`).

## 3. Variables & Assignment
- Every variable declaration or assignment (creating a variable, updating a variable, or updating a 1D list element `xs[i]`) must use `{{kw_var}}`:
  - {{assign_rule}}
- Scope: top-level variables are global; assignments inside functions create or update locals only.

## 4. Operators (lowest to highest precedence)
1. Logical OR: `{{op_or}}` (short-circuiting, returns `bool`)
2. Logical AND: `{{op_and}}` (short-circuiting, returns `bool`)
3. Logical NOT: `{{op_not}} <expr>` (returns `bool`)
4. Comparisons (do NOT chain): `{{op_eq}}` (equal), `{{op_ne}}` (not equal), `<`, `<=`, `>`, `>=`. Cross-type `{{op_eq}}` returns `{{kw_false}}` and `{{op_ne}}` returns `{{kw_true}}` (e.g. `1 {{op_eq}} {{kw_true}}` and `"1" {{op_eq}} 1` are `{{kw_false}}`); lists compare recursively. Ordering (`<`, `<=`, `>`, `>=`) allows only two `int`s or two `str`s and errors otherwise.
5. Add / Subtract / String join: `+`, `-` (`+` adds two `int`s or joins two `str`s; mixed types error).
6. Multiply / Floor-Div / Modulo: `*`, `{{op_div}}` (floor division toward -infinity: `7 {{op_div}} 2` is `3`, `-7 {{op_div}} 2` is `-4`), `{{op_mod}}` (`-7 {{op_mod}} 2` is `1`; zero divisor raises a runtime error).
7. Unary minus: `-<expr>`
8. Indexing (0-based, `0 <= i < {{fn_len}}(seq)`): `<expr>[<index>]`

## 5. Control Flow, Functions & Unsupported Features
- Keywords: `{{kw_if}}` = conditional `if` branch, `{{kw_else}}` = `else` branch (runs when condition is falsy), `{{kw_while}}` = `while` loop, `{{kw_fn}}` = function definition, `{{kw_return}}` = return from a function.
```
{{control_flow_syntax}}
```
- `{{kw_return}} <expr>` returns a value from inside `{{kw_fn}}` (or bare `{{kw_return}}` for `null`). Calls evaluate args left-to-right; falling off returns `null`.
- Not supported: `for`, `elif`/`else if` (nest `{{kw_if}}` inside `{{kw_else}}`), `break`, `continue`, `+=`/`-=`, dot/method syntax (`xs.append(...)`), nested functions, or floats.

## 6. Built-in Functions
- `{{kw_print}}(a, ...)`: print/output 0+ values separated by `" "` with trailing `\n` (using canonical formatting above).
- `{{fn_len}}(seq)`: integer length of `str` or `list`.
- {{push_rule}}
- {{slice_rule}}
- `{{fn_str}}(x)`, `{{fn_int}}(s)`: format value using canonical rules; parse decimal `str` to `int`.
- `{{fn_read_line}}()`, `{{fn_read_int}}()`: read next input line as `str` or decimal `int`.

## 7. Quick Example
```
{{rendered_example}}
```
