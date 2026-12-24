# Invented Language Specification (Variant {{variant_id}} — {{difficulty}})

Write programs strictly in this language. Do NOT use Python syntax (`def`, `elif`, `True`, `print()` without the exact keyword below, etc.).

## 1. Comments, Lines & Blocks
- Comments: start with `{{comment_prefix}}` and run to the end of the line.
- Statements: one statement per line (newlines end statements; blank lines are ignored; no semicolons required).
- Blocks: {{block_rule}}

## 2. Types & Values
- Integers (`42`, `-7`), Strings (`"text"`, escapes `\" \\ \n \t`), Booleans (`{{kw_true}}`, `{{kw_false}}`), Lists (`[1, 2, 3]`), and `null`.
- Truthiness: `{{kw_false}}`, `0`, `""`, `[]`, and `null` are falsy; all other values are truthy. `bool` is NOT an integer.

## 3. Variables & Assignment
- Every variable creation, variable update, or 1D list-element update (`xs[i]`) must use `{{kw_var}}`:
  - {{assign_rule}}

## 4. Operators (lowest to highest precedence)
1. Logical OR: `{{op_or}}` (short-circuiting)
2. Logical AND: `{{op_and}}` (short-circuiting)
3. Logical NOT: `{{op_not}} <expr>`
4. Comparisons (do NOT chain): `{{op_eq}}` (equal), `{{op_ne}}` (not equal), `<`, `<=`, `>`, `>=`
5. Add / Subtract / String join: `+`, `-` (`+` adds ints or joins two strings; mixed types error)
6. Multiply / Floor-Div / Modulo: `*`, `{{op_div}}` (integer floor division), `{{op_mod}}`
7. Unary minus: `-<expr>`
8. Indexing (0-based, `0 <= i < len(seq)`): `<expr>[<index>]`

## 5. Control Flow & Functions
- `{{if_syntax}}`
- `{{else_syntax}}` (nest an `{{kw_if}}` block inside `{{kw_else}}` for else-if)
- `{{while_syntax}}`
- `{{fn_syntax}}` (calling `name(a1, a2)` evaluates arguments left-to-right; falling off the end returns `null`)
- `{{kw_return}} <expr>` (or bare `{{kw_return}}` to return `null`)

## 6. Built-in Functions
- `{{kw_print}}(a, ...)`: print 0+ values separated by spaces with a trailing newline.
- `len(seq)`: integer length of string or list.
- {{push_rule}}
- {{slice_rule}}
- `str(x)`, `int(s)`: convert value to string; parse decimal string to integer.
- `read_line()`, `read_int()`: read next stdin line as string or integer.

## 7. Quick Example
```
{{rendered_example}}
```
