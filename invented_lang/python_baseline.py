"""Plain-Python 3 baseline tasks (matching the 26 invented-lang tasks) and approval-gated subprocess grader."""

import ast
import copy
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from typing import Any, Callable

try:
    import resource
except ImportError:  # pragma: no cover - non-POSIX fallback
    resource = None  # type: ignore[assignment]

from .errors import LangRuntimeError, SpecLangError
from .interpreter import MAX_COLLECTION_SIZE, MAX_COMPARE_NODES, MAX_INT_BITS, MAX_OUTPUT_CHARS, canonical_eq, format_val
from .tasks import TaskEvalResult, TaskSpec, _format_extra_stdout
from .task_catalog import TASKS_BY_ID


@dataclass(frozen=True)
class PythonBaselineSpec:
    """Plain-Python 3 prompt, optional buggy starter, and reference solution for one TaskSpec."""

    task_id: str
    prompt: str
    reference_python_source: str
    buggy_python_source: str | None = None


PYTHON_BASELINES: dict[str, PythonBaselineSpec] = {
    "w01_first_squares": PythonBaselineSpec(
        task_id="w01_first_squares",
        prompt=(
            "Write a complete Python 3 program that reads one integer `n` using `int(input())`.\n"
            "For each integer `i` from `1` to `n` inclusive, print `i * i` on its own line.\n"
            "If `n <= 0`, print `0` once.\n\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=(
            "n = int(input())\n"
            "if n <= 0:\n"
            "    print(0)\n"
            "else:\n"
            "    for i in range(1, n + 1):\n"
            "        print(i * i)\n"
        ),
    ),
    "w02_sum_positives": PythonBaselineSpec(
        task_id="w02_sum_positives",
        prompt=(
            "Write a Python 3 function `sum_pos(xs)` that returns the sum of all strictly positive "
            "integers (`> 0`) in integer list `xs`.\n"
            "If there are no positive numbers, return `0`.\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=(
            "def sum_pos(xs):\n"
            "    return sum(x for x in xs if x > 0)\n"
        ),
    ),
    "w03_odd_square_even_inc": PythonBaselineSpec(
        task_id="w03_odd_square_even_inc",
        prompt=(
            "Write a complete Python 3 program that reads one integer `n` using `int(input())`.\n"
            "For each integer `i` from `1` to `n` inclusive:\n"
            "- if `i` is odd, print `i * i` on its own line;\n"
            "- if `i` is even, print `i + 1` on its own line.\n"
            "If `n <= 0`, print `0` once.\n\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=(
            "n = int(input())\n"
            "if n <= 0:\n"
            "    print(0)\n"
            "else:\n"
            "    for i in range(1, n + 1):\n"
            "        print(i * i if i % 2 == 1 else i + 1)\n"
        ),
    ),
    "w04_filter_above": PythonBaselineSpec(
        task_id="w04_filter_above",
        prompt=(
            "Write a Python 3 function `keep_above(nums, limit)` that returns a new list containing only "
            "the elements of integer list `nums` that are strictly greater than `limit`, in their original order.\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=(
            "def keep_above(nums, limit):\n"
            "    return [x for x in nums if x > limit]\n"
        ),
    ),
    "w05_reverse_lines": PythonBaselineSpec(
        task_id="w05_reverse_lines",
        prompt=(
            "Write a complete Python 3 program that reads one integer `n` using `int(input())`, then reads "
            "`n` lines using `input()`.\n"
            "Print those `n` lines in reverse order, one per line.\n"
            "If `n <= 0`, read no extra lines and print `empty` once.\n\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=(
            "n = int(input())\n"
            "if n <= 0:\n"
            '    print("empty")\n'
            "else:\n"
            "    lines = [input() for _ in range(n)]\n"
            "    for line in reversed(lines):\n"
            "        print(line)\n"
        ),
    ),
    "w06_gcd_abs": PythonBaselineSpec(
        task_id="w06_gcd_abs",
        prompt=(
            "Write a Python 3 function `gcd_val(a, b)` that returns the non-negative greatest common divisor "
            "of integers `a` and `b` using the Euclidean algorithm.\n"
            "If both `a` and `b` are `0`, return `0`.\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=(
            "def gcd_val(a, b):\n"
            "    a, b = abs(a), abs(b)\n"
            "    while b:\n"
            "        a, b = b, a % b\n"
            "    return a\n"
        ),
    ),
    "w07_rle_compress": PythonBaselineSpec(
        task_id="w07_rle_compress",
        prompt=(
            "Write a Python 3 function `rle_pairs(xs)` that run-length encodes list `xs`, returning a list of "
            "`[value, count]` pairs for each maximal run of adjacent equal elements (values of different types "
            "such as `1` and `\"1\"` are NOT equal).\n"
            "For example, `[1, 1, 2, 1]` yields `[[1, 2], [2, 1], [1, 1]]`, and `[]` yields `[]`.\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=(
            "def rle_pairs(xs):\n"
            "    if not xs:\n"
            "        return []\n"
            "    out = []\n"
            "    cur, cnt = xs[0], 1\n"
            "    for item in xs[1:]:\n"
            "        if item == cur:\n"
            "            cnt += 1\n"
            "        else:\n"
            "            out.append([cur, cnt])\n"
            "            cur, cnt = item, 1\n"
            "    out.append([cur, cnt])\n"
            "    return out\n"
        ),
    ),
    "w08_merge_sorted": PythonBaselineSpec(
        task_id="w08_merge_sorted",
        prompt=(
            "Write a Python 3 function `merge_sorted(xs, ys)` that merges two ascending sorted integer lists "
            "`xs` and `ys` into one ascending sorted list containing all elements from both lists "
            "(keeping duplicates).\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=(
            "def merge_sorted(xs, ys):\n"
            "    return sorted(xs + ys)\n"
        ),
    ),
    "w09_second_largest": PythonBaselineSpec(
        task_id="w09_second_largest",
        prompt=(
            "Write a Python 3 function `second_largest(xs)` that returns the second-largest distinct integer in "
            "integer list `xs`, or `None` if `xs` contains fewer than `2` distinct integers.\n"
            "For example, `[3, 9, 9, 4]` yields `4` and `[5, 5]` yields `None`.\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=(
            "def second_largest(xs):\n"
            "    uniq = sorted(set(xs), reverse=True)\n"
            "    return uniq[1] if len(uniq) >= 2 else None\n"
        ),
    ),
    "f01_count_matches": PythonBaselineSpec(
        task_id="f01_count_matches",
        buggy_python_source=(
            "def count_matches(xs, target):\n"
            "    hits = 0\n"
            "    idx = 1\n"
            "    while idx < len(xs):\n"
            "        if xs[idx] != target:\n"
            "            hits += 1\n"
            "        idx += 1\n"
            "    return hits\n"
        ),
        prompt=(
            "Fix the Python 3 function `count_matches(xs, target)` below without changing its name or parameters.\n"
            "It must return how many elements of list `xs` equal `target` (different types such as `1` and `\"1\"` "
            "are NOT equal).\n\n"
            "```python\n"
            "def count_matches(xs, target):\n"
            "    hits = 0\n"
            "    idx = 1\n"
            "    while idx < len(xs):\n"
            "        if xs[idx] != target:\n"
            "            hits += 1\n"
            "        idx += 1\n"
            "    return hits\n"
            "```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=(
            "def count_matches(xs, target):\n"
            "    return sum(1 for x in xs if x == target)\n"
        ),
    ),
    "f02_max_val": PythonBaselineSpec(
        task_id="f02_max_val",
        buggy_python_source=(
            "def max_val(xs):\n"
            "    if len(xs) == 0:\n"
            "        return None\n"
            "    best = 0\n"
            "    i = 0\n"
            "    while i < len(xs):\n"
            "        if xs[i] < best:\n"
            "            best = xs[i]\n"
            "        i += 1\n"
            "    return best\n"
        ),
        prompt=(
            "Fix the Python 3 function `max_val(xs)` below without changing its name or parameters.\n"
            "For an integer list `xs`, it must return the largest integer in `xs` (which may be negative), "
            "or `None` if `xs` is empty.\n\n"
            "```python\n"
            "def max_val(xs):\n"
            "    if len(xs) == 0:\n"
            "        return None\n"
            "    best = 0\n"
            "    i = 0\n"
            "    while i < len(xs):\n"
            "        if xs[i] < best:\n"
            "            best = xs[i]\n"
            "        i += 1\n"
            "    return best\n"
            "```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=(
            "def max_val(xs):\n"
            "    return max(xs) if xs else None\n"
        ),
    ),
    "f03_range_sum": PythonBaselineSpec(
        task_id="f03_range_sum",
        buggy_python_source=(
            "lo = int(input())\n"
            "hi = int(input())\n"
            "total = 0\n"
            "i = lo\n"
            "while i < hi:\n"
            "    total += i\n"
            "    i += 1\n"
            "print(i)\n"
        ),
        prompt=(
            "Fix the Python 3 program below so that it reads two integers `lo` and `hi` using `int(input())`, "
            "computes the sum of all integers from `lo` to `hi` inclusive (`0` if `lo > hi`), and prints "
            "that sum once.\n\n"
            "```python\n"
            "lo = int(input())\n"
            "hi = int(input())\n"
            "total = 0\n"
            "i = lo\n"
            "while i < hi:\n"
            "    total += i\n"
            "    i += 1\n"
            "print(i)\n"
            "```\n\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=(
            "lo = int(input())\n"
            "hi = int(input())\n"
            "print(sum(range(lo, hi + 1)) if lo <= hi else 0)\n"
        ),
    ),
    "f04_take_prefix": PythonBaselineSpec(
        task_id="f04_take_prefix",
        buggy_python_source=(
            "def take_prefix(xs, k):\n"
            "    if k < 0:\n"
            "        return xs[0:1]\n"
            "    return xs[1:k]\n"
        ),
        prompt=(
            "Fix the Python 3 function `take_prefix(xs, k)` below without changing its name or parameters.\n"
            "It must return a list containing the first `k` elements of `xs`, `[]` if `k <= 0`, "
            "or a list with all elements of `xs` if `k >= len(xs)`.\n\n"
            "```python\n"
            "def take_prefix(xs, k):\n"
            "    if k < 0:\n"
            "        return xs[0:1]\n"
            "    return xs[1:k]\n"
            "```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=(
            "def take_prefix(xs, k):\n"
            "    return [] if k <= 0 else xs[:k]\n"
        ),
    ),
    "f05_div_parts": PythonBaselineSpec(
        task_id="f05_div_parts",
        buggy_python_source=(
            "def div_parts(a, b):\n"
            "    if b == 0:\n"
            "        return 0\n"
            "    q = a % b\n"
            "    r = a // b\n"
            '    return str(q) + " " + str(r)\n'
        ),
        prompt=(
            "Fix the Python 3 function `div_parts(a, b)` below without changing its name or parameters.\n"
            'If `b` is `0`, return `"err"`. Otherwise return `"<q> r <r>"` where `q` is floor division '
            '`a // b` toward negative infinity and `r` is remainder `a % b` '
            '(for example, `div_parts(-7, 2)` returns `"-4 r 1"`).\n\n'
            "```python\n"
            "def div_parts(a, b):\n"
            "    if b == 0:\n"
            "        return 0\n"
            "    q = a % b\n"
            "    r = a // b\n"
            '    return str(q) + " " + str(r)\n'
            "```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=(
            "def div_parts(a, b):\n"
            '    return "err" if b == 0 else f"{a // b} r {a % b}"\n'
        ),
    ),
    "f06_binary_search": PythonBaselineSpec(
        task_id="f06_binary_search",
        buggy_python_source=(
            "def bin_search(xs, target):\n"
            "    lo = 0\n"
            "    hi = len(xs) - 1\n"
            "    while lo < hi:\n"
            "        mid = (lo + hi) // 2\n"
            "        if xs[mid] == target:\n"
            "            return mid\n"
            "        elif xs[mid] < target:\n"
            "            lo = mid\n"
            "        else:\n"
            "            hi = mid - 1\n"
            "    return -1\n"
        ),
        prompt=(
            "Fix the Python 3 function `bin_search(xs, target)` below without changing its name or parameters.\n"
            "Given an ascending sorted integer list `xs` and integer `target`, it must return the 0-based "
            "index of `target` in `xs`, or `-1` if `target` is not present.\n\n"
            "```python\n"
            "def bin_search(xs, target):\n"
            "    lo = 0\n"
            "    hi = len(xs) - 1\n"
            "    while lo < hi:\n"
            "        mid = (lo + hi) // 2\n"
            "        if xs[mid] == target:\n"
            "            return mid\n"
            "        elif xs[mid] < target:\n"
            "            lo = mid\n"
            "        else:\n"
            "            hi = mid - 1\n"
            "    return -1\n"
            "```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=(
            "def bin_search(xs, target):\n"
            "    lo, hi = 0, len(xs) - 1\n"
            "    while lo <= hi:\n"
            "        mid = (lo + hi) // 2\n"
            "        if xs[mid] == target:\n"
            "            return mid\n"
            "        elif xs[mid] < target:\n"
            "            lo = mid + 1\n"
            "        else:\n"
            "            hi = mid - 1\n"
            "    return -1\n"
        ),
    ),
    "f07_reverse_list": PythonBaselineSpec(
        task_id="f07_reverse_list",
        buggy_python_source=(
            "def reverse_list(xs):\n"
            "    left = 0\n"
            "    right = len(xs)\n"
            "    while left < right:\n"
            "        tmp = xs[left]\n"
            "        xs[left] = xs[right]\n"
            "        xs[right] = xs[left]\n"
            "        left += 1\n"
            "        right -= 1\n"
            "    return xs\n"
        ),
        prompt=(
            "Fix the Python 3 function `reverse_list(xs)` below without changing its name or parameters.\n"
            "It must return a list containing all elements of `xs` in reverse order.\n\n"
            "```python\n"
            "def reverse_list(xs):\n"
            "    left = 0\n"
            "    right = len(xs)\n"
            "    while left < right:\n"
            "        tmp = xs[left]\n"
            "        xs[left] = xs[right]\n"
            "        xs[right] = xs[left]\n"
            "        left += 1\n"
            "        right -= 1\n"
            "    return xs\n"
            "```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=(
            "def reverse_list(xs):\n"
            "    return list(reversed(xs))\n"
        ),
    ),
    "f08_unique_items": PythonBaselineSpec(
        task_id="f08_unique_items",
        buggy_python_source=(
            "def contains(arr, val):\n"
            "    i = 0\n"
            "    while i < len(arr):\n"
            "        if arr[i] == val:\n"
            "            return True\n"
            "        else:\n"
            "            return False\n"
            "        i += 1\n"
            "    return False\n\n"
            "def unique_items(xs):\n"
            "    out = []\n"
            "    for item in xs:\n"
            "        if not contains(out, item):\n"
            "            out.append(item)\n"
            "    return out\n"
        ),
        prompt=(
            "Fix the Python 3 code below so that `unique_items(xs)` (keeping its name and parameter) returns a "
            "list containing each distinct element of `xs` once in order of first appearance (different types "
            "such as `1` and `\"1\"` are distinct).\n\n"
            "```python\n"
            "def contains(arr, val):\n"
            "    i = 0\n"
            "    while i < len(arr):\n"
            "        if arr[i] == val:\n"
            "            return True\n"
            "        else:\n"
            "            return False\n"
            "        i += 1\n"
            "    return False\n\n"
            "def unique_items(xs):\n"
            "    out = []\n"
            "    for item in xs:\n"
            "        if not contains(out, item):\n"
            "            out.append(item)\n"
            "    return out\n"
            "```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=(
            "def unique_items(xs):\n"
            "    out = []\n"
            "    for item in xs:\n"
            "        if item not in out:\n"
            "            out.append(item)\n"
            "    return out\n"
        ),
    ),
    "f09_is_sorted": PythonBaselineSpec(
        task_id="f09_is_sorted",
        buggy_python_source=(
            "def is_sorted(xs):\n"
            "    if len(xs) <= 1:\n"
            "        return False\n"
            "    i = 1\n"
            "    while i < len(xs):\n"
            "        if xs[i - 1] >= xs[i]:\n"
            "            return False\n"
            "        i += 1\n"
            "    return True\n"
        ),
        prompt=(
            "Fix the Python 3 function `is_sorted(xs)` below without changing its name or parameters.\n"
            "Given an integer list `xs`, it must return `True` if `xs` is sorted in non-decreasing order "
            "(`xs[i] <= xs[i + 1]` for every adjacent pair, so equal adjacent elements like `[2, 2, 5]` "
            "count as sorted, and lists of length `0` or `1` count as sorted), or `False` otherwise.\n\n"
            "```python\n"
            "def is_sorted(xs):\n"
            "    if len(xs) <= 1:\n"
            "        return False\n"
            "    i = 1\n"
            "    while i < len(xs):\n"
            "        if xs[i - 1] >= xs[i]:\n"
            "            return False\n"
            "        i += 1\n"
            "    return True\n"
            "```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=(
            "def is_sorted(xs):\n"
            "    return all(xs[i] <= xs[i + 1] for i in range(len(xs) - 1))\n"
        ),
    ),
    "t01_bounded_evens": PythonBaselineSpec(
        task_id="t01_bounded_evens",
        prompt=(
            "Write a Python 3 function `bounded_evens(nums, limit)` that returns a list of the even "
            "integers in `nums` that are `<= limit`, in their original order.\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=TASKS_BY_ID["t01_bounded_evens"].python_source or "",
    ),
    "t02_count_in_range": PythonBaselineSpec(
        task_id="t02_count_in_range",
        prompt=(
            "Write a Python 3 function `count_in_range(nums, lo, hi)` that returns how many integers `x` "
            "in list `nums` satisfy `lo <= x <= hi`.\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=TASKS_BY_ID["t02_count_in_range"].python_source or "",
    ),
    "t03_tag_numbers": PythonBaselineSpec(
        task_id="t03_tag_numbers",
        prompt=(
            "Write a Python 3 function `tag_numbers(n)` that returns a list of strings for each integer `i` "
            'from `1` to `n` inclusive: `"six"` if divisible by `6`, else `"two"` if divisible by `2`, '
            'else `"three"` if divisible by `3`, else `str(i)`. If `n <= 0`, return `[]`.\n\n'
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=TASKS_BY_ID["t03_tag_numbers"].python_source or "",
    ),
    "t04_collatz_steps": PythonBaselineSpec(
        task_id="t04_collatz_steps",
        prompt=(
            "Write a Python 3 function `collatz_steps(n)` that returns the number of Collatz steps "
            "(`n // 2` if even, `3 * n + 1` if odd) required to reach `1` from positive integer `n`, "
            "returning `0` if `n <= 1`.\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=TASKS_BY_ID["t04_collatz_steps"].python_source or "",
    ),
    "t05_is_palindrome": PythonBaselineSpec(
        task_id="t05_is_palindrome",
        prompt=(
            "Write a Python 3 function `is_palindrome(s)` that returns `True` if string `s` reads the same "
            "forwards and backwards, or `False` otherwise.\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=TASKS_BY_ID["t05_is_palindrome"].python_source or "",
    ),
    "t06_find_seq": PythonBaselineSpec(
        task_id="t06_find_seq",
        prompt=(
            "Write a Python 3 function `find_seq(xs, pat)` that returns the smallest 0-based index `i` where "
            "list `pat` appears contiguously inside list `xs`, or `-1` if not found (`0` if `pat` is empty).\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=TASKS_BY_ID["t06_find_seq"].python_source or "",
    ),
    "t07_fib_seq": PythonBaselineSpec(
        task_id="t07_fib_seq",
        prompt=(
            "Write a Python 3 function `fib_seq(n)` that returns a list containing the first `n` Fibonacci "
            "numbers starting with `0, 1, 1, 2, ...` (`[]` if `n <= 0`, `[0]` if `n == 1`).\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=TASKS_BY_ID["t07_fib_seq"].python_source or "",
    ),
    "t08_row_pos_sums": PythonBaselineSpec(
        task_id="t08_row_pos_sums",
        prompt=(
            "Write a Python 3 function `row_pos_sums(grid)` that takes a list of integer lists `grid` and "
            "returns a list of the sums of strictly positive (`> 0`) integers in each row.\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single `python` code block."
        ),
        reference_python_source=TASKS_BY_ID["t08_row_pos_sums"].python_source or "",
    ),
}

_FN_HARNESS = f"""\
import contextlib
import importlib.util
import io
import json
import sys

MAX_BITS = {MAX_INT_BITS}
MAX_ITEMS = {MAX_COLLECTION_SIZE}
MAX_NODES = {MAX_COMPARE_NODES}
MAX_OUT = {MAX_OUTPUT_CHARS}


def _encode(val, active, depth, nodes):
    nodes[0] += 1
    if nodes[0] > MAX_NODES:
        raise ValueError(f"return value exceeds {{MAX_NODES}} nodes")
    if depth > 200:
        raise ValueError("return list nesting depth exceeded")
    if val is None:
        return {{"t": "null"}}
    t = type(val)
    if t is bool:
        return {{"t": "bool", "v": val}}
    if t is int:
        if val.bit_length() > MAX_BITS:
            raise ValueError(f"integer exceeds {{MAX_BITS}}-bit limit")
        return {{"t": "int", "v": str(val)}}
    if t is str:
        if len(val) > MAX_OUT:
            raise ValueError("string return value too long")
        return {{"t": "str", "v": val}}
    if t is list:
        if len(val) > MAX_ITEMS:
            raise ValueError("list return value too large")
        vid = id(val)
        if vid in active:
            return {{"t": "cyclic"}}
        active.add(vid)
        try:
            return {{"t": "list", "v": [_encode(x, active, depth + 1, nodes) for x in val]}}
        finally:
            active.remove(vid)
    return {{"t": "other", "v": t.__name__}}


def main():
    cand_path, entry_fn, args_path, res_path = sys.argv[1:5]
    with open(args_path, encoding="utf-8") as fh:
        args = json.loads(fh.read())
    buf = io.StringIO()
    payload = {{"ok": False, "error": "unknown", "extra_stdout": ""}}
    try:
        with contextlib.redirect_stdout(buf):
            spec = importlib.util.spec_from_file_location("candidate", cand_path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            fn = getattr(mod, entry_fn, None)
            if not callable(fn):
                raise NameError(f"undefined function {{entry_fn!r}}")
            val = fn(*args)
        payload = {{
            "ok": True,
            "val": _encode(val, set(), 0, [0]),
            "extra_stdout": buf.getvalue()[:MAX_OUT],
        }}
    except BaseException as exc:
        payload = {{
            "ok": False,
            "error": f"{{type(exc).__name__}}: {{exc}}",
            "extra_stdout": buf.getvalue()[:MAX_OUT],
        }}
    with open(res_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(payload))


if __name__ == "__main__":
    main()
"""


class _CyclicReturnSentinel:
    pass


class _UnsupportedPythonType:
    def __init__(self, type_name: str) -> None:
        self.type_name = type_name


def _decode_encoded(node: dict[str, Any]) -> Any:
    tag = node["t"]
    if tag == "null":
        return None
    if tag == "bool":
        return bool(node["v"])
    if tag == "int":
        return int(node["v"])
    if tag == "str":
        return str(node["v"])
    if tag == "list":
        return [_decode_encoded(x) for x in node["v"]]
    if tag == "cyclic":
        return _CyclicReturnSentinel()
    return _UnsupportedPythonType(str(node.get("v", "unknown")))


def _safe_fmt_decoded(val: Any) -> str:
    if isinstance(val, _CyclicReturnSentinel):
        return "<cyclic-list>"
    if isinstance(val, _UnsupportedPythonType):
        return f"<{val.type_name}>"
    if type(val) is list:
        return "[" + ", ".join(_safe_fmt_decoded(x) for x in val) + "]"
    try:
        return format_val(val)
    except SpecLangError:
        return "<unformattable>"


def _escape_for_terminal(text: str) -> str:
    out: list[str] = []
    for ch in text:
        if ch in "\n\t":
            out.append(ch)
        elif ord(ch) < 32 or ord(ch) == 127:
            out.append(f"\\x{ord(ch):02x}")
        else:
            out.append(ch)
    return "".join(out)


class InteractivePythonApprover:
    """Prompt the user before running any model-written Python in a subprocess."""

    def __init__(self) -> None:
        self.approve_all = False

    def __call__(self, source: str, task: TaskSpec) -> bool:
        if self.approve_all:
            return True
        if not sys.stdin.isatty():
            return False
        print(f"\n[PYTHON APPROVAL REQUIRED] task={task.task_id}")
        print("--- extracted python (runs via python3 -I in temp dir, NOT a full OS sandbox) ---")
        print(_escape_for_terminal(source.rstrip("\n")))
        print("--- end extracted python ---")
        try:
            ans = input("Approve subprocess execution? [y]es / [n]o / [a]ll Python this session: ").strip().lower()
        except EOFError:
            return False
        if ans == "a":
            self.approve_all = True
            return True
        return ans == "y"


def render_python_prompt(task: TaskSpec) -> str:
    """Return the plain-Python 3 baseline prompt for a benchmark task."""
    return PYTHON_BASELINES[task.task_id].prompt


def evaluate_python_solution(
    source: str,
    task: TaskSpec,
    *,
    timeout_sec: float = 1.0,
    approver: Callable[[str, TaskSpec], bool] | None = None,
    allow_unapproved: bool = False,
) -> TaskEvalResult:
    """Run candidate Python 3 code in an isolated subprocess with timeout after approval or sandbox opt-in."""
    total_cases = len(task.test_cases)
    try:
        ast.parse(source)
    except SyntaxError as exc:
        return TaskEvalResult(False, 0, total_cases, "syntax_error", f"line {exc.lineno}: {exc.msg}", 0, 0)

    if not allow_unapproved:
        if approver is None or not approver(source, task):
            return TaskEvalResult(False, 0, total_cases, "approval_denied", "Python subprocess execution not approved", 0, 0)

    cpu_limit = max(1, math.ceil(timeout_sec) + 1)

    def _preexec() -> None:
        if resource is not None:
            resource.setrlimit(resource.RLIMIT_CPU, (cpu_limit, cpu_limit))

    clean_env = {"PYTHONIOENCODING": "utf-8"}
    passed_cases = 0
    extra_entries: list[tuple[int, str]] = []

    with tempfile.TemporaryDirectory(prefix="ilb_py_") as tmpdir:
        cand_path = os.path.join(tmpdir, "candidate.py")
        with open(cand_path, "w", encoding="utf-8") as fh:
            fh.write(source)
        harness_path = os.path.join(tmpdir, "_harness.py")
        if task.entry_fn is not None:
            with open(harness_path, "w", encoding="utf-8") as fh:
                fh.write(_FN_HARNESS)

        for idx, tc in enumerate(task.test_cases):
            try:
                if task.entry_fn is None:
                    stdin_text = "\n".join(tc.stdin_lines) + ("\n" if tc.stdin_lines else "")
                    proc = subprocess.run(
                        [sys.executable, "-I", cand_path],
                        input=stdin_text,
                        capture_output=True,
                        text=True,
                        cwd=tmpdir,
                        env=clean_env,
                        timeout=timeout_sec,
                        preexec_fn=_preexec,
                    )
                    if proc.returncode != 0:
                        err_msg = (proc.stderr or f"exit code {proc.returncode}").strip().splitlines()[-1]
                        return TaskEvalResult(False, passed_cases, total_cases, "runtime_error", f"case {idx}: {err_msg}", 0, 0)
                    if proc.stdout != tc.expected_stdout:
                        return TaskEvalResult(
                            False,
                            passed_cases,
                            total_cases,
                            "wrong_output",
                            f"case {idx}: expected stdout {tc.expected_stdout!r}, got {proc.stdout!r}",
                            0,
                            0,
                        )
                else:
                    args_path = os.path.join(tmpdir, f"args_{idx}.json")
                    res_path = os.path.join(tmpdir, f"res_{idx}.json")
                    with open(args_path, "w", encoding="utf-8") as fh:
                        fh.write(json.dumps(copy.deepcopy(list(tc.call_args))))
                    proc = subprocess.run(
                        [sys.executable, "-I", harness_path, cand_path, task.entry_fn, args_path, res_path],
                        input="",
                        capture_output=True,
                        text=True,
                        cwd=tmpdir,
                        env=clean_env,
                        timeout=timeout_sec,
                        preexec_fn=_preexec,
                    )
                    if not os.path.exists(res_path):
                        err_txt = (proc.stderr or f"exit code {proc.returncode}").strip()
                        return TaskEvalResult(
                            False,
                            passed_cases,
                            total_cases,
                            "runtime_error",
                            f"case {idx}: subprocess exited without result ({err_txt[-200:]})",
                            0,
                            0,
                            _format_extra_stdout(extra_entries),
                        )
                    with open(res_path, encoding="utf-8") as fh:
                        payload = json.loads(fh.read())
                    combined_extra = (payload.get("extra_stdout") or "") + (proc.stdout or "")
                    if combined_extra:
                        extra_entries.append((idx, combined_extra))
                    if not payload.get("ok"):
                        return TaskEvalResult(
                            False,
                            passed_cases,
                            total_cases,
                            "runtime_error",
                            f"case {idx}: {payload.get('error', 'runtime error')}",
                            0,
                            0,
                            _format_extra_stdout(extra_entries),
                        )
                    got_val = _decode_encoded(payload["val"])
                    if isinstance(got_val, (_CyclicReturnSentinel, _UnsupportedPythonType)):
                        return TaskEvalResult(
                            False,
                            passed_cases,
                            total_cases,
                            "wrong_output",
                            f"case {idx}: expected return {format_val(tc.expected_return)}, got {_safe_fmt_decoded(got_val)}",
                            0,
                            0,
                            _format_extra_stdout(extra_entries),
                        )
                    try:
                        matched = canonical_eq(got_val, tc.expected_return)
                    except LangRuntimeError as exc:
                        return TaskEvalResult(
                            False,
                            passed_cases,
                            total_cases,
                            "runtime_error",
                            f"case {idx}: {exc}",
                            0,
                            0,
                            _format_extra_stdout(extra_entries),
                        )
                    if not matched:
                        return TaskEvalResult(
                            False,
                            passed_cases,
                            total_cases,
                            "wrong_output",
                            f"case {idx}: expected return {format_val(tc.expected_return)}, got {_safe_fmt_decoded(got_val)}",
                            0,
                            0,
                            _format_extra_stdout(extra_entries),
                        )
            except subprocess.TimeoutExpired:
                return TaskEvalResult(
                    False,
                    passed_cases,
                    total_cases,
                    "timeout",
                    f"case {idx}: timed out after {timeout_sec:.2f}s",
                    0,
                    0,
                    _format_extra_stdout(extra_entries),
                )
            passed_cases += 1

    return TaskEvalResult(True, passed_cases, total_cases, "passed", "ok", 0, 0, _format_extra_stdout(extra_entries))
