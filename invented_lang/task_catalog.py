"""Catalog of 26 Phase 3 benchmark tasks (9 Write, 9 Fix, 8 Translate) in Base form."""

from .tasks import HiddenTest, TaskSpec

WRITE_TASKS: tuple[TaskSpec, ...] = (
    TaskSpec(
        task_id="w01_first_squares",
        task_type="write",
        difficulty="easy",
        title="First N Squares",
        prompt_template=(
            "Write a complete program that reads one integer `n` using `{{fn_read_int}}()`.\n"
            "For each integer `i` from `1` to `n` inclusive, output `i * i` on its own line.\n"
            "If `n <= 0`, output `0` once.\n\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn=None,
        reference_base_source="""\
let n = read_int()
if n <= 0 {
    print(0)
} else {
    let i = 1
    while i <= n {
        print(i * i)
        let i = i + 1
    }
}
""",
        test_cases=(
            HiddenTest(stdin_lines=("10",), expected_stdout="1\n4\n9\n16\n25\n36\n49\n64\n81\n100\n"),
            HiddenTest(stdin_lines=("1",), expected_stdout="1\n"),
            HiddenTest(stdin_lines=("4",), expected_stdout="1\n4\n9\n16\n"),
            HiddenTest(stdin_lines=("0",), expected_stdout="0\n"),
            HiddenTest(stdin_lines=("-5",), expected_stdout="0\n"),
        ),
    ),
    TaskSpec(
        task_id="w02_sum_positives",
        task_type="write",
        difficulty="easy",
        title="Sum Strictly Positive Integers",
        prompt_template=(
            "Write a function `sum_pos(xs)` that returns the sum of all strictly positive integers (`> 0`) "
            "in integer list `xs`.\n"
            "If there are no positive numbers, return `0`.\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="sum_pos",
        reference_base_source="""\
fn sum_pos(xs) {
    let total = 0
    let i = 0
    while i < len(xs) {
        if xs[i] > 0 {
            let total = total + xs[i]
        }
        let i = i + 1
    }
    return total
}
""",
        test_cases=(
            HiddenTest(call_args=([3, -2, 0, 5, -1, 4],), expected_return=12),
            HiddenTest(call_args=([-5, 0, -1],), expected_return=0),
            HiddenTest(call_args=([],), expected_return=0),
            HiddenTest(call_args=([7],), expected_return=7),
        ),
    ),
    TaskSpec(
        task_id="w03_odd_square_even_inc",
        task_type="write",
        difficulty="easy",
        title="Odd Square Even Increment",
        prompt_template=(
            "Write a complete program that reads one integer `n` using `{{fn_read_int}}()`.\n"
            "For each integer `i` from `1` to `n` inclusive:\n"
            "- if `i` is odd, output `i * i` on its own line;\n"
            "- if `i` is even, output `i + 1` on its own line.\n"
            "If `n <= 0`, output `0` once.\n\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn=None,
        reference_base_source="""\
let n = read_int()
if n <= 0 {
    print(0)
} else {
    let i = 1
    while i <= n {
        if i % 2 == 1 {
            print(i * i)
        } else {
            print(i + 1)
        }
        let i = i + 1
    }
}
""",
        test_cases=(
            HiddenTest(stdin_lines=("5",), expected_stdout="1\n3\n9\n5\n25\n"),
            HiddenTest(stdin_lines=("2",), expected_stdout="1\n3\n"),
            HiddenTest(stdin_lines=("0",), expected_stdout="0\n"),
            HiddenTest(stdin_lines=("-3",), expected_stdout="0\n"),
        ),
    ),
    TaskSpec(
        task_id="w04_filter_above",
        task_type="write",
        difficulty="medium",
        title="Filter Strictly Above Limit",
        prompt_template=(
            "Write a function `keep_above(nums, limit)` that returns a new list containing only the "
            "elements of integer list `nums` that are strictly greater than `limit`, in their original order.\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="keep_above",
        reference_base_source="""\
fn keep_above(nums, limit) {
    let out = []
    let i = 0
    while i < len(nums) {
        if nums[i] > limit {
            push(out, nums[i])
        }
        let i = i + 1
    }
    return out
}
""",
        test_cases=(
            HiddenTest(call_args=([1, 5, 3, 8, 5], 4), expected_return=[5, 8, 5]),
            HiddenTest(call_args=([4, 4, 2], 4), expected_return=[]),
            HiddenTest(call_args=([-10, -3, -5, 0], -6), expected_return=[-3, -5, 0]),
            HiddenTest(call_args=([], 0), expected_return=[]),
        ),
    ),
    TaskSpec(
        task_id="w05_reverse_lines",
        task_type="write",
        difficulty="medium",
        title="Reverse Input Lines",
        prompt_template=(
            "Write a complete program that reads one integer `n` using `{{fn_read_int}}()`, then reads "
            "`n` text lines using `{{fn_read_line}}()`.\n"
            "Output those `n` lines in reverse order, one per line.\n"
            "If `n <= 0`, read no extra lines and output `empty` once.\n\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn=None,
        reference_base_source="""\
let n = read_int()
if n <= 0 {
    print("empty")
} else {
    let lines = []
    let i = 0
    while i < n {
        push(lines, read_line())
        let i = i + 1
    }
    let i = n - 1
    while i >= 0 {
        print(lines[i])
        let i = i - 1
    }
}
""",
        test_cases=(
            HiddenTest(stdin_lines=("3", "alpha", "beta", "gamma"), expected_stdout="gamma\nbeta\nalpha\n"),
            HiddenTest(stdin_lines=("1", "only"), expected_stdout="only\n"),
            HiddenTest(stdin_lines=("2", "line one", ""), expected_stdout="\nline one\n"),
            HiddenTest(stdin_lines=("0", "ignored"), expected_stdout="empty\n"),
            HiddenTest(stdin_lines=("-2",), expected_stdout="empty\n"),
        ),
    ),
    TaskSpec(
        task_id="w06_gcd_abs",
        task_type="write",
        difficulty="medium",
        title="Greatest Common Divisor",
        prompt_template=(
            "Write a function `gcd_val(a, b)` that returns the non-negative greatest common divisor "
            "of integers `a` and `b` using the Euclidean algorithm.\n"
            "If both `a` and `b` are `0`, return `0`.\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="gcd_val",
        reference_base_source="""\
fn gcd_val(a, b) {
    if a < 0 {
        let a = -a
    }
    if b < 0 {
        let b = -b
    }
    while b != 0 {
        let tmp = a % b
        let a = b
        let b = tmp
    }
    return a
}
""",
        test_cases=(
            HiddenTest(call_args=(54, 24), expected_return=6),
            HiddenTest(call_args=(-48, 18), expected_return=6),
            HiddenTest(call_args=(0, -7), expected_return=7),
            HiddenTest(call_args=(17, 13), expected_return=1),
            HiddenTest(call_args=(0, 0), expected_return=0),
        ),
    ),
    TaskSpec(
        task_id="w07_rle_compress",
        task_type="write",
        difficulty="hard",
        title="Run-Length Encoding",
        prompt_template=(
            "Write a function `rle_pairs(xs)` that run-length encodes list `xs`, returning a list of "
            "`[value, count]` pairs for each maximal run of adjacent equal elements (remember values of "
            "different types such as `1` and `\"1\"` are NOT equal).\n"
            "For example, `[1, 1, 2, 1]` yields `[[1, 2], [2, 1], [1, 1]]`, and `[]` yields `[]`.\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="rle_pairs",
        reference_base_source="""\
fn rle_pairs(xs) {
    if len(xs) == 0 {
        return []
    }
    let out = []
    let cur = xs[0]
    let cnt = 1
    let i = 1
    while i < len(xs) {
        if xs[i] == cur {
            let cnt = cnt + 1
        } else {
            push(out, [cur, cnt])
            let cur = xs[i]
            let cnt = 1
        }
        let i = i + 1
    }
    push(out, [cur, cnt])
    return out
}
""",
        test_cases=(
            HiddenTest(call_args=([1, 1, 2, 1],), expected_return=[[1, 2], [2, 1], [1, 1]]),
            HiddenTest(call_args=([],), expected_return=[]),
            HiddenTest(call_args=(["a", "a", "a"],), expected_return=[["a", 3]]),
            HiddenTest(
                call_args=([1, "1", "1", 1, None, None],),
                expected_return=[[1, 1], ["1", 2], [1, 1], [None, 2]],
            ),
        ),
    ),
    TaskSpec(
        task_id="w08_merge_sorted",
        task_type="write",
        difficulty="hard",
        title="Merge Sorted Integer Lists",
        prompt_template=(
            "Write a function `merge_sorted(xs, ys)` that merges two ascending sorted integer lists "
            "`xs` and `ys` into one ascending sorted list containing all elements from both lists "
            "(keeping duplicates).\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="merge_sorted",
        reference_base_source="""\
fn merge_sorted(xs, ys) {
    let out = []
    let i = 0
    let j = 0
    while i < len(xs) and j < len(ys) {
        if xs[i] <= ys[j] {
            push(out, xs[i])
            let i = i + 1
        } else {
            push(out, ys[j])
            let j = j + 1
        }
    }
    while i < len(xs) {
        push(out, xs[i])
        let i = i + 1
    }
    while j < len(ys) {
        push(out, ys[j])
        let j = j + 1
    }
    return out
}
""",
        test_cases=(
            HiddenTest(call_args=([1, 3, 5], [2, 4, 6]), expected_return=[1, 2, 3, 4, 5, 6]),
            HiddenTest(call_args=([1, 2, 2], [2, 3]), expected_return=[1, 2, 2, 2, 3]),
            HiddenTest(call_args=([], [5, 9]), expected_return=[5, 9]),
            HiddenTest(call_args=([-4, 0, 7], []), expected_return=[-4, 0, 7]),
            HiddenTest(call_args=([], []), expected_return=[]),
        ),
    ),
    TaskSpec(
        task_id="w09_second_largest",
        task_type="write",
        difficulty="hard",
        title="Second Largest Distinct Integer",
        prompt_template=(
            "Write a function `second_largest(xs)` that returns the second-largest distinct integer in "
            "integer list `xs`, or `null` if `xs` contains fewer than `2` distinct integers.\n"
            "For example, `[3, 9, 9, 4]` yields `4` and `[5, 5]` yields `null`.\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="second_largest",
        reference_base_source="""\
fn second_largest(xs) {
    let best = null
    let second = null
    let i = 0
    while i < len(xs) {
        let val = xs[i]
        if best == null or val > best {
            if best != null {
                let second = best
            }
            let best = val
        } else {
            if val < best {
                if second == null or val > second {
                    let second = val
                }
            }
        }
        let i = i + 1
    }
    return second
}
""",
        test_cases=(
            HiddenTest(call_args=([3, 9, 9, 4],), expected_return=4),
            HiddenTest(call_args=([9, 9, 3],), expected_return=3),
            HiddenTest(call_args=([-10, -3, -9, -3],), expected_return=-9),
            HiddenTest(call_args=([5, 5],), expected_return=None),
            HiddenTest(call_args=([7],), expected_return=None),
            HiddenTest(call_args=([],), expected_return=None),
        ),
    ),
)

FIX_TASKS: tuple[TaskSpec, ...] = (
    TaskSpec(
        task_id="f01_count_matches",
        task_type="fix",
        difficulty="easy",
        title="Count Matching Elements",
        prompt_template=(
            "Fix the function `count_matches(xs, target)` below without changing its name or parameters.\n"
            "It must return how many elements of list `xs` equal `target` (different types such as `1` and "
            "`\"1\"` are NOT equal).\n\n"
            "```\n{{buggy_code}}\n```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="count_matches",
        buggy_base_source="""\
fn count_matches(xs, target) {
    let hits = 0
    let idx = 1
    while idx < len(xs) {
        if xs[idx] != target {
            let hits = hits + 1
        }
        let idx = idx + 1
    }
    return hits
}
""",
        reference_base_source="""\
fn count_matches(xs, target) {
    let hits = 0
    let idx = 0
    while idx < len(xs) {
        if xs[idx] == target {
            let hits = hits + 1
        }
        let idx = idx + 1
    }
    return hits
}
""",
        test_cases=(
            HiddenTest(call_args=([1, 1, 2], 1), expected_return=2),
            HiddenTest(call_args=([5, 5, 5], 5), expected_return=3),
            HiddenTest(call_args=([1, "1", 0, 1, "0"], 1), expected_return=2),
            HiddenTest(call_args=([], 3), expected_return=0),
        ),
    ),
    TaskSpec(
        task_id="f02_max_val",
        task_type="fix",
        difficulty="easy",
        title="Maximum Integer in List",
        prompt_template=(
            "Fix the function `max_val(xs)` below without changing its name or parameters.\n"
            "For an integer list `xs`, it must return the largest integer in `xs` (which may be negative), "
            "or `null` if `xs` is empty.\n\n"
            "```\n{{buggy_code}}\n```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="max_val",
        buggy_base_source="""\
fn max_val(xs) {
    if len(xs) == 0 {
        return null
    }
    let best = 0
    let i = 0
    while i < len(xs) {
        if xs[i] < best {
            let best = xs[i]
        }
        let i = i + 1
    }
    return best
}
""",
        reference_base_source="""\
fn max_val(xs) {
    if len(xs) == 0 {
        return null
    }
    let best = xs[0]
    let i = 1
    while i < len(xs) {
        if xs[i] > best {
            let best = xs[i]
        }
        let i = i + 1
    }
    return best
}
""",
        test_cases=(
            HiddenTest(call_args=([-10, -3, -9],), expected_return=-3),
            HiddenTest(call_args=([3, 9, 4],), expected_return=9),
            HiddenTest(call_args=([5],), expected_return=5),
            HiddenTest(call_args=([],), expected_return=None),
        ),
    ),
    TaskSpec(
        task_id="f03_range_sum",
        task_type="fix",
        difficulty="easy",
        title="Inclusive Range Sum",
        prompt_template=(
            "Fix the program below so that it reads two integers `lo` and `hi` using `{{fn_read_int}}()`, "
            "computes the sum of all integers from `lo` to `hi` inclusive (`0` if `lo > hi`), and outputs "
            "that sum once.\n\n"
            "```\n{{buggy_code}}\n```\n\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn=None,
        buggy_base_source="""\
let lo = read_int()
let hi = read_int()
let total = 0
let i = lo
while i < hi {
    let total = total + i
    let i = i + 1
}
print(i)
""",
        reference_base_source="""\
let lo = read_int()
let hi = read_int()
let total = 0
let i = lo
while i <= hi {
    let total = total + i
    let i = i + 1
}
print(total)
""",
        test_cases=(
            HiddenTest(stdin_lines=("1", "4"), expected_stdout="10\n"),
            HiddenTest(stdin_lines=("3", "3"), expected_stdout="3\n"),
            HiddenTest(stdin_lines=("-2", "2"), expected_stdout="0\n"),
            HiddenTest(stdin_lines=("5", "2"), expected_stdout="0\n"),
        ),
    ),
    TaskSpec(
        task_id="f04_take_prefix",
        task_type="fix",
        difficulty="medium",
        title="Take Prefix of List",
        prompt_template=(
            "Fix the function `take_prefix(xs, k)` below without changing its name or parameters.\n"
            "It must return a list containing the first `k` elements of `xs`, `[]` if `k <= 0`, "
            "or a list with all elements of `xs` if `k >= {{fn_len}}(xs)`.\n\n"
            "```\n{{buggy_code}}\n```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="take_prefix",
        buggy_base_source="""\
fn take_prefix(xs, k) {
    if k < 0 {
        return slice(xs, 0, 1)
    }
    return slice(xs, 1, k)
}
""",
        reference_base_source="""\
fn take_prefix(xs, k) {
    if k <= 0 {
        return []
    }
    return slice(xs, 0, k)
}
""",
        test_cases=(
            HiddenTest(call_args=([10, 20, 30, 40], 2), expected_return=[10, 20]),
            HiddenTest(call_args=([1, 2, 3], 5), expected_return=[1, 2, 3]),
            HiddenTest(call_args=([10, 20], 0), expected_return=[]),
            HiddenTest(call_args=([10, 20], -3), expected_return=[]),
            HiddenTest(call_args=([], 3), expected_return=[]),
        ),
    ),
    TaskSpec(
        task_id="f05_div_parts",
        task_type="fix",
        difficulty="medium",
        title="Format Floor Division and Remainder",
        prompt_template=(
            "Fix the function `div_parts(a, b)` below without changing its name or parameters.\n"
            "If `b` is `0`, return `\"err\"`. Otherwise return `\"<q> r <r>\"` where `q` is floor division "
            "`a {{op_div}} b` toward negative infinity and `r` is remainder `a {{op_mod}} b` "
            "(for example, `div_parts(-7, 2)` returns `\"-4 r 1\"`).\n\n"
            "```\n{{buggy_code}}\n```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="div_parts",
        buggy_base_source="""\
fn div_parts(a, b) {
    if b == 0 {
        return 0
    }
    let q = a % b
    let r = a / b
    return str(q) + " " + str(r)
}
""",
        reference_base_source="""\
fn div_parts(a, b) {
    if b == 0 {
        return "err"
    }
    let q = a / b
    let r = a % b
    return str(q) + " r " + str(r)
}
""",
        test_cases=(
            HiddenTest(call_args=(-7, 2), expected_return="-4 r 1"),
            HiddenTest(call_args=(7, 2), expected_return="3 r 1"),
            HiddenTest(call_args=(-6, 3), expected_return="-2 r 0"),
            HiddenTest(call_args=(5, 0), expected_return="err"),
        ),
    ),
    TaskSpec(
        task_id="f06_binary_search",
        task_type="fix",
        difficulty="hard",
        title="Binary Search",
        prompt_template=(
            "Fix the function `bin_search(xs, target)` below without changing its name or parameters.\n"
            "Given an ascending sorted integer list `xs` and integer `target`, it must return the 0-based "
            "index of `target` in `xs`, or `-1` if `target` is not present.\n\n"
            "```\n{{buggy_code}}\n```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="bin_search",
        buggy_base_source="""\
fn bin_search(xs, target) {
    let lo = 0
    let hi = len(xs) - 1
    while lo < hi {
        let mid = (lo + hi) / 2
        if xs[mid] == target {
            return mid
        } else {
            if xs[mid] < target {
                let lo = mid
            } else {
                let hi = mid - 1
            }
        }
    }
    return -1
}
""",
        reference_base_source="""\
fn bin_search(xs, target) {
    let lo = 0
    let hi = len(xs) - 1
    while lo <= hi {
        let mid = (lo + hi) / 2
        if xs[mid] == target {
            return mid
        } else {
            if xs[mid] < target {
                let lo = mid + 1
            } else {
                let hi = mid - 1
            }
        }
    }
    return -1
}
""",
        test_cases=(
            HiddenTest(call_args=([2, 5, 8, 12, 16], 16), expected_return=4),
            HiddenTest(call_args=([2, 5, 8, 12, 16], 5), expected_return=1),
            HiddenTest(call_args=([7], 7), expected_return=0),
            HiddenTest(call_args=([7], 3), expected_return=-1),
            HiddenTest(call_args=([], 1), expected_return=-1),
        ),
    ),
    TaskSpec(
        task_id="f07_reverse_list",
        task_type="fix",
        difficulty="hard",
        title="Reverse List",
        prompt_template=(
            "Fix the function `reverse_list(xs)` below without changing its name or parameters.\n"
            "It must return a list containing all elements of `xs` in reverse order.\n\n"
            "```\n{{buggy_code}}\n```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="reverse_list",
        buggy_base_source="""\
fn reverse_list(xs) {
    let left = 0
    let right = len(xs)
    while left < right {
        let tmp = xs[left]
        let xs[left] = xs[right]
        let xs[right] = xs[left]
        let left = left + 1
        let right = right - 1
    }
    return xs
}
""",
        reference_base_source="""\
fn reverse_list(xs) {
    let left = 0
    let right = len(xs) - 1
    while left < right {
        let tmp = xs[left]
        let xs[left] = xs[right]
        let xs[right] = tmp
        let left = left + 1
        let right = right - 1
    }
    return xs
}
""",
        test_cases=(
            HiddenTest(call_args=([1, 2, 3, 4],), expected_return=[4, 3, 2, 1]),
            HiddenTest(call_args=([10, 20, 30],), expected_return=[30, 20, 10]),
            HiddenTest(call_args=(["a"],), expected_return=["a"]),
            HiddenTest(call_args=([],), expected_return=[]),
        ),
    ),
    TaskSpec(
        task_id="f08_unique_items",
        task_type="fix",
        difficulty="hard",
        title="Deduplicate Preserving Order",
        prompt_template=(
            "Fix the code below so that `unique_items(xs)` (keeping its name and parameter) returns a "
            "list containing each distinct element of `xs` once in order of first appearance (different "
            "types such as `1` and `\"1\"` are distinct).\n\n"
            "```\n{{buggy_code}}\n```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="unique_items",
        buggy_base_source="""\
fn contains(arr, val) {
    let i = 0
    while i < len(arr) {
        if arr[i] == val {
            return true
        } else {
            return false
        }
        let i = i + 1
    }
    return false
}

fn unique_items(xs) {
    let out = []
    let i = 0
    while i < len(xs) {
        if not contains(out, xs[i]) {
            push(out, xs[i])
        }
        let i = i + 1
    }
    return out
}
""",
        reference_base_source="""\
fn contains(arr, val) {
    let i = 0
    while i < len(arr) {
        if arr[i] == val {
            return true
        }
        let i = i + 1
    }
    return false
}

fn unique_items(xs) {
    let out = []
    let i = 0
    while i < len(xs) {
        if not contains(out, xs[i]) {
            push(out, xs[i])
        }
        let i = i + 1
    }
    return out
}
""",
        test_cases=(
            HiddenTest(call_args=([1, 2, 2, 3, 2],), expected_return=[1, 2, 3]),
            HiddenTest(call_args=([1, "1", 1, "1", 2],), expected_return=[1, "1", 2]),
            HiddenTest(call_args=([4, 4, 4],), expected_return=[4]),
            HiddenTest(call_args=([],), expected_return=[]),
        ),
    ),
    TaskSpec(
        task_id="f09_is_sorted",
        task_type="fix",
        difficulty="medium",
        title="Non-Decreasing List Check",
        prompt_template=(
            "Fix the function `is_sorted(xs)` below without changing its name or parameters.\n"
            "Given an integer list `xs`, it must return `{{kw_true}}` if `xs` is sorted in "
            "non-decreasing order (`xs[i] <= xs[i + 1]` for every adjacent pair, so equal adjacent "
            "elements like `[2, 2, 5]` count as sorted, and lists of length `0` or `1` count as sorted), "
            "or `{{kw_false}}` otherwise.\n\n"
            "```\n{{buggy_code}}\n```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="is_sorted",
        buggy_base_source="""\
fn is_sorted(xs) {
    if len(xs) <= 1 {
        return false
    }
    let i = 1
    while i < len(xs) {
        if xs[i - 1] >= xs[i] {
            return false
        }
        let i = i + 1
    }
    return true
}
""",
        reference_base_source="""\
fn is_sorted(xs) {
    let i = 1
    while i < len(xs) {
        if xs[i - 1] > xs[i] {
            return false
        }
        let i = i + 1
    }
    return true
}
""",
        test_cases=(
            HiddenTest(call_args=([1, 2, 2, 5],), expected_return=True),
            HiddenTest(call_args=([3, 2, 4],), expected_return=False),
            HiddenTest(call_args=([-5, -5, -1, 0],), expected_return=True),
            HiddenTest(call_args=([1, 3, 2],), expected_return=False),
            HiddenTest(call_args=([42],), expected_return=True),
            HiddenTest(call_args=([],), expected_return=True),
        ),
    ),
)

_PY_T01 = """\
def bounded_evens(nums: list[int], limit: int) -> list[int]:
    out = []
    for x in nums:
        if x % 2 == 0 and x <= limit:
            out.append(x)
    return out
"""

_PY_T02 = """\
def count_in_range(nums: list[int], lo: int, hi: int) -> int:
    count = 0
    for x in nums:
        if lo <= x <= hi:
            count += 1
    return count
"""

_PY_T03 = """\
def tag_numbers(n: int) -> list[str]:
    out = []
    for i in range(1, n + 1):
        if i % 6 == 0:
            out.append("six")
        elif i % 2 == 0:
            out.append("two")
        elif i % 3 == 0:
            out.append("three")
        else:
            out.append(str(i))
    return out
"""

_PY_T04 = """\
def collatz_steps(n: int) -> int:
    steps = 0
    while n > 1:
        if n % 2 == 0:
            n = n // 2
        else:
            n = 3 * n + 1
        steps += 1
    return steps
"""

_PY_T05 = """\
def is_palindrome(s: str) -> bool:
    left = 0
    right = len(s) - 1
    while left < right:
        if s[left] != s[right]:
            return False
        left += 1
        right -= 1
    return True
"""

_PY_T06 = """\
def find_seq(xs: list[int], pat: list[int]) -> int:
    if len(pat) == 0:
        return 0
    i = 0
    while i + len(pat) <= len(xs):
        if xs[i : i + len(pat)] == pat:
            return i
        i += 1
    return -1
"""

_PY_T07 = """\
def fib_seq(n: int) -> list[int]:
    if n <= 0:
        return []
    if n == 1:
        return [0]
    out = [0, 1]
    while len(out) < n:
        k = len(out)
        out.append(out[k - 1] + out[k - 2])
    return out
"""

_PY_T08 = """\
def row_pos_sums(grid: list[list[int]]) -> list[int]:
    out = []
    for row in grid:
        s = 0
        for val in row:
            if val > 0:
                s += val
        out.append(s)
    return out
"""

TRANSLATE_TASKS: tuple[TaskSpec, ...] = (
    TaskSpec(
        task_id="t01_bounded_evens",
        task_type="translate",
        difficulty="easy",
        title="Translate Bounded Evens",
        prompt_template=(
            "Translate this Python function into the specified language without changing its name or parameters.\n\n"
            f"```python\n{_PY_T01.rstrip()}\n```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="bounded_evens",
        python_source=_PY_T01,
        reference_base_source="""\
fn bounded_evens(nums, limit) {
    let out = []
    let i = 0
    while i < len(nums) {
        let x = nums[i]
        if x % 2 == 0 and x <= limit {
            push(out, x)
        }
        let i = i + 1
    }
    return out
}
""",
        test_cases=(
            HiddenTest(call_args=([1, 2, 4, 6, 3, 8], 5), expected_return=[2, 4]),
            HiddenTest(call_args=([-4, -3, -2, 0, 2], -2), expected_return=[-4, -2]),
            HiddenTest(call_args=([1, 3, 5], 10), expected_return=[]),
            HiddenTest(call_args=([], 0), expected_return=[]),
        ),
    ),
    TaskSpec(
        task_id="t02_count_in_range",
        task_type="translate",
        difficulty="easy",
        title="Translate Count in Range",
        prompt_template=(
            "Translate this Python function into the specified language without changing its name or parameters.\n\n"
            f"```python\n{_PY_T02.rstrip()}\n```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="count_in_range",
        python_source=_PY_T02,
        reference_base_source="""\
fn count_in_range(nums, lo, hi) {
    let count = 0
    let i = 0
    while i < len(nums) {
        let x = nums[i]
        if lo <= x and x <= hi {
            let count = count + 1
        }
        let i = i + 1
    }
    return count
}
""",
        test_cases=(
            HiddenTest(call_args=([1, 5, 3, 10, 4], 3, 5), expected_return=3),
            HiddenTest(call_args=([-5, -1, 0, 2], -2, 0), expected_return=2),
            HiddenTest(call_args=([1, 2, 3], 5, 2), expected_return=0),
            HiddenTest(call_args=([], 0, 10), expected_return=0),
        ),
    ),
    TaskSpec(
        task_id="t03_tag_numbers",
        task_type="translate",
        difficulty="medium",
        title="Translate Divisibility Labels",
        prompt_template=(
            "Translate this Python function into the specified language without changing its name or parameters.\n\n"
            f"```python\n{_PY_T03.rstrip()}\n```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="tag_numbers",
        python_source=_PY_T03,
        reference_base_source="""\
fn tag_numbers(n) {
    let out = []
    let i = 1
    while i <= n {
        if i % 6 == 0 {
            push(out, "six")
        } else {
            if i % 2 == 0 {
                push(out, "two")
            } else {
                if i % 3 == 0 {
                    push(out, "three")
                } else {
                    push(out, str(i))
                }
            }
        }
        let i = i + 1
    }
    return out
}
""",
        test_cases=(
            HiddenTest(call_args=(7,), expected_return=["1", "two", "three", "two", "5", "six", "7"]),
            HiddenTest(call_args=(2,), expected_return=["1", "two"]),
            HiddenTest(call_args=(0,), expected_return=[]),
            HiddenTest(call_args=(-3,), expected_return=[]),
        ),
    ),
    TaskSpec(
        task_id="t04_collatz_steps",
        task_type="translate",
        difficulty="medium",
        title="Translate Collatz Step Count",
        prompt_template=(
            "Translate this Python function into the specified language without changing its name or parameters.\n\n"
            f"```python\n{_PY_T04.rstrip()}\n```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="collatz_steps",
        python_source=_PY_T04,
        reference_base_source="""\
fn collatz_steps(n) {
    let steps = 0
    while n > 1 {
        if n % 2 == 0 {
            let n = n / 2
        } else {
            let n = 3 * n + 1
        }
        let steps = steps + 1
    }
    return steps
}
""",
        test_cases=(
            HiddenTest(call_args=(1,), expected_return=0),
            HiddenTest(call_args=(6,), expected_return=8),
            HiddenTest(call_args=(9,), expected_return=19),
            HiddenTest(call_args=(0,), expected_return=0),
        ),
    ),
    TaskSpec(
        task_id="t05_is_palindrome",
        task_type="translate",
        difficulty="medium",
        title="Translate String Palindrome Check",
        prompt_template=(
            "Translate this Python function into the specified language without changing its name or parameters.\n\n"
            f"```python\n{_PY_T05.rstrip()}\n```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="is_palindrome",
        python_source=_PY_T05,
        reference_base_source="""\
fn is_palindrome(s) {
    let left = 0
    let right = len(s) - 1
    while left < right {
        if s[left] != s[right] {
            return false
        }
        let left = left + 1
        let right = right - 1
    }
    return true
}
""",
        test_cases=(
            HiddenTest(call_args=("racecar",), expected_return=True),
            HiddenTest(call_args=("abba",), expected_return=True),
            HiddenTest(call_args=("abca",), expected_return=False),
            HiddenTest(call_args=("",), expected_return=True),
            HiddenTest(call_args=("a",), expected_return=True),
        ),
    ),
    TaskSpec(
        task_id="t06_find_seq",
        task_type="translate",
        difficulty="hard",
        title="Translate Sublist Search",
        prompt_template=(
            "Translate this Python function into the specified language without changing its name or parameters.\n\n"
            f"```python\n{_PY_T06.rstrip()}\n```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="find_seq",
        python_source=_PY_T06,
        reference_base_source="""\
fn find_seq(xs, pat) {
    if len(pat) == 0 {
        return 0
    }
    let i = 0
    while i + len(pat) <= len(xs) {
        if slice(xs, i, i + len(pat)) == pat {
            return i
        }
        let i = i + 1
    }
    return -1
}
""",
        test_cases=(
            HiddenTest(call_args=([1, 2, 3, 2, 3, 4], [2, 3, 4]), expected_return=3),
            HiddenTest(call_args=([5, 5, 6], [5, 6]), expected_return=1),
            HiddenTest(call_args=([1, 2, 3], [2, 4]), expected_return=-1),
            HiddenTest(call_args=([1, 2], [1, 2, 3]), expected_return=-1),
            HiddenTest(call_args=([9, 8], []), expected_return=0),
        ),
    ),
    TaskSpec(
        task_id="t07_fib_seq",
        task_type="translate",
        difficulty="hard",
        title="Translate Fibonacci Sequence List",
        prompt_template=(
            "Translate this Python function into the specified language without changing its name or parameters.\n\n"
            f"```python\n{_PY_T07.rstrip()}\n```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="fib_seq",
        python_source=_PY_T07,
        reference_base_source="""\
fn fib_seq(n) {
    if n <= 0 {
        return []
    }
    if n == 1 {
        return [0]
    }
    let out = [0, 1]
    while len(out) < n {
        let k = len(out)
        push(out, out[k - 1] + out[k - 2])
    }
    return out
}
""",
        test_cases=(
            HiddenTest(call_args=(7,), expected_return=[0, 1, 1, 2, 3, 5, 8]),
            HiddenTest(call_args=(1,), expected_return=[0]),
            HiddenTest(call_args=(2,), expected_return=[0, 1]),
            HiddenTest(call_args=(0,), expected_return=[]),
            HiddenTest(call_args=(-4,), expected_return=[]),
        ),
    ),
    TaskSpec(
        task_id="t08_row_pos_sums",
        task_type="translate",
        difficulty="hard",
        title="Translate 2D Row Positive Sums",
        prompt_template=(
            "Translate this Python function into the specified language without changing its name or parameters.\n\n"
            f"```python\n{_PY_T08.rstrip()}\n```\n\n"
            "Do not add top-level calls or example prints.\n"
            "Return only a single code block in the specified language."
        ),
        entry_fn="row_pos_sums",
        python_source=_PY_T08,
        reference_base_source="""\
fn row_pos_sums(grid) {
    let out = []
    let i = 0
    while i < len(grid) {
        let row = grid[i]
        let s = 0
        let j = 0
        while j < len(row) {
            if row[j] > 0 {
                let s = s + row[j]
            }
            let j = j + 1
        }
        push(out, s)
        let i = i + 1
    }
    return out
}
""",
        test_cases=(
            HiddenTest(call_args=([[1, -2, 3], [], [-5, 4], [0]],), expected_return=[4, 0, 4, 0]),
            HiddenTest(call_args=([[-1, -2], [10]],), expected_return=[0, 10]),
            HiddenTest(call_args=([],), expected_return=[]),
        ),
    ),
)

TASKS: tuple[TaskSpec, ...] = WRITE_TASKS + FIX_TASKS + TRANSLATE_TASKS
TASKS_BY_ID: dict[str, TaskSpec] = {t.task_id: t for t in TASKS}
