"""Curated versioned interview question bank and idempotent SQLite seeder (P9.02)."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from app.core.helpers import utc_now_iso
from app.db import DatabaseManager

CURATED_BANK_ITEMS: tuple[dict[str, Any], ...] = (
    # ---------------- DSA ----------------
    {
        "question_key": "dsa_two_sum_hash_tradeoff",
        "version_number": 1,
        "category": "dsa",
        "topic": "Arrays & Hashing",
        "canonical_skill_key": "data_structures_algorithms",
        "difficulty": "beginner",
        "question_type": "coding",
        "expected_answer_format": "code_dsa",
        "question_text": (
            "Given an integer array `nums` and a target integer `target`, return indices of the two distinct elements "
            "whose sum equals `target`. Explain the brute-force baseline, implement the optimal single-pass hash map "
            "solution, and state exact time and auxiliary space complexity."
        ),
        "constraints_text": "Return indices (not values); same element cannot be used twice; assume 2 <= len(nums) <= 10^5.",
        "key_concepts": [
            "complement lookup (target - num)",
            "check map before inserting current index to avoid reusing same element",
            "O(n) average time and O(n) space",
            "O(n^2) time vs O(1) space brute-force trade-off",
            "sorting breaks original indices unless paired with original positions",
        ],
        "common_mistakes": [
            "Pre-populating map cleanly without handling duplicate values such as [3, 3] -> target 6",
            "Using sorting directly and losing original array indices",
            "Returning values instead of indices",
        ],
        "ideal_answer_payload": {
            "summary": "Trade O(n^2) time for O(n) time by storing seen value -> index mappings and querying `target - x` before inserting.",
            "structure": [
                "1. State brute force: nested loop O(n^2) time, O(1) space.",
                "2. Show complement invariant: at index i, check if `target - nums[i]` is already in `seen`.",
                "3. Handle duplicates: checking before inserting handles `[3, 3]` cleanly without self-matching.",
                "4. Complexity: O(n) expected time, O(n) auxiliary space.",
            ],
            "reference_code": (
                "def two_sum(nums: list[int], target: int) -> list[int]:\n"
                "    seen: dict[int, int] = {}\n"
                "    for idx, val in enumerate(nums):\n"
                "        need = target - val\n"
                "        if need in seen:\n"
                "            return [seen[need], idx]\n"
                "        seen[val] = idx\n"
                "    return []"
            ),
            "edge_cases": ["Duplicate elements like [3, 3] for target 6", "Negative numbers and zero"],
        },
        "skill_tags": ["arrays", "hashing", "complexity"],
    },
    {
        "question_key": "dsa_valid_parentheses_stack",
        "version_number": 1,
        "category": "dsa",
        "topic": "Stacks & Strings",
        "canonical_skill_key": "data_structures_algorithms",
        "difficulty": "beginner",
        "question_type": "coding",
        "expected_answer_format": "code_dsa",
        "question_text": (
            "Write a function that determines whether an input string containing `()`, `[]`, and `{}` brackets "
            "is validly balanced and properly nested. Explain why a simple counter fails and how a stack enforces LIFO nesting."
        ),
        "constraints_text": "Consider empty strings, odd lengths, closing bracket before opening, and leftover unclosed openers.",
        "key_concepts": [
            "LIFO stack tracks unmatched opening brackets",
            "mapping closing -> expected opening bracket",
            "counter alone cannot detect misnested pairs like `([)]`",
            "final check `not stack` catches unclosed opening brackets",
            "O(n) time and O(n) worst-case space",
        ],
        "common_mistakes": [
            "Using integer counters per bracket type instead of order-preserving stack (`([)]` fails)",
            "Popping from an empty stack without guarding `if not stack`",
            "Forgetting to verify the stack is empty after loop completion",
        ],
        "ideal_answer_payload": {
            "summary": "Use a stack so every closing delimiter must match the most recent unmatched opening delimiter (LIFO).",
            "structure": [
                "1. Explain why counts fail: `([)]` has equal counts but invalid cross-nesting.",
                "2. Push openers; on closer verify stack non-empty and top matches expected opener.",
                "3. Return `not stack` at the end; O(n) time and O(n) space.",
            ],
            "reference_code": (
                "def is_valid_brackets(s: str) -> bool:\n"
                "    pairs = {')': '(', ']': '[', '}': '{'}\n"
                "    stack: list[str] = []\n"
                "    for ch in s:\n"
                "        if ch in pairs:\n"
                "            if not stack or stack.pop() != pairs[ch]:\n"
                "                return False\n"
                "        else:\n"
                "            stack.append(ch)\n"
                "    return not stack"
            ),
            "edge_cases": ["Empty string returns True", "Single closer `]` does not raise IndexError"],
        },
        "skill_tags": ["stack", "strings", "lifo"],
    },
    {
        "question_key": "dsa_sliding_window_unique_substring",
        "version_number": 1,
        "category": "dsa",
        "topic": "Sliding Window & Strings",
        "canonical_skill_key": "data_structures_algorithms",
        "difficulty": "intermediate",
        "question_type": "coding",
        "expected_answer_format": "code_dsa",
        "question_text": (
            "Given a string `s`, find the length of the longest contiguous substring without repeating characters. "
            "Pay special attention to keeping the left pointer monotonic so you never move `left` backward."
        ),
        "constraints_text": "0 <= len(s) <= 10^5; ASCII/Unicode characters; aim for single-pass O(n) time.",
        "key_concepts": [
            "sliding window invariant: substring [left..right] contains strictly unique chars",
            "last_seen map stores most recent index of each char",
            "monotonic left update: left = max(left, last_seen[ch] + 1)",
            "O(n) time and O(min(n, charset)) space",
        ],
        "common_mistakes": [
            "Doing `left = last_seen[ch] + 1` without `max(left, ...)`, regressing `left` on strings like `'abba'`",
            "Confusing subsequence with contiguous substring",
        ],
        "ideal_answer_payload": {
            "summary": "Maintain a half-open or closed unique window `[left..right]` with `left = max(left, last_seen[ch] + 1)`.",
            "structure": [
                "1. Define window invariant: zero duplicates inside `[left, right]`.",
                "2. Store last index; when char repeats inside window (`last_seen[ch] >= left`), jump `left` safely forward via `max`.",
                "3. Trace `'abba'` carefully to prove monotonicity.",
            ],
            "reference_code": (
                "def length_of_longest_unique(s: str) -> int:\n"
                "    last_seen: dict[str, int] = {}\n"
                "    left = 0\n"
                "    best = 0\n"
                "    for right, ch in enumerate(s):\n"
                "        if ch in last_seen and last_seen[ch] >= left:\n"
                "            left = last_seen[ch] + 1\n"
                "        last_seen[ch] = right\n"
                "        best = max(best, right - left + 1)\n"
                "    return best"
            ),
            "edge_cases": ["`'abba'` backtracking trap", "Empty string returns 0"],
        },
        "skill_tags": ["sliding_window", "strings", "two_pointers"],
    },
    {
        "question_key": "dsa_bfs_vs_dfs_trees_graphs",
        "version_number": 1,
        "category": "dsa",
        "topic": "Trees & Graphs",
        "canonical_skill_key": "data_structures_algorithms",
        "difficulty": "intermediate",
        "question_type": "conceptual",
        "expected_answer_format": "text",
        "question_text": (
            "Compare Breadth-First Search (BFS) and Depth-First Search (DFS) in graph and tree problems: "
            "compare time/space complexity, when each guarantees shortest paths, cycle handling, and recursion depth risks."
        ),
        "constraints_text": "Address unweighted vs weighted graphs and stack overflow / visited-set timing.",
        "key_concepts": [
            "both visit all reachable nodes in O(V + E) time",
            "BFS uses a queue and guarantees minimum edges (shortest path) in unweighted graphs",
            "BFS space is O(width/frontier), which can be high on dense wide trees; DFS space is O(height/depth)",
            "visited set must be updated on enqueue (BFS) to avoid duplicate queue entries",
            "weighted graphs require Dijkstra/Bellman-Ford instead of plain BFS",
        ],
        "common_mistakes": [
            "Marking visited only after dequeue in BFS, causing exponential duplicate pushes",
            "Claiming BFS finds shortest paths in weighted graphs",
            "Ignoring Python default recursion limit (~1000 frames) for deep recursive DFS",
        ],
        "ideal_answer_payload": {
            "summary": "BFS explores level-by-level via queue for unweighted shortest paths; DFS explores branch-first via stack/recursion for connectivity, cycles, or topological ordering.",
            "structure": [
                "1. Time: O(V + E) for adjacency lists in both.",
                "2. Space: BFS O(max frontier width) vs DFS O(max path depth).",
                "3. Shortest path: BFS wins on unweighted graphs; weighted needs Dijkstra.",
                "4. Reliability: mark visited on enqueue in BFS; convert recursive DFS to explicit stack on deep graphs.",
            ],
        },
        "skill_tags": ["graphs", "trees", "bfs", "dfs"],
    },
    {
        "question_key": "dsa_binary_search_boundary_and_answer_space",
        "version_number": 1,
        "category": "dsa",
        "topic": "Sorting & Binary Search",
        "canonical_skill_key": "data_structures_algorithms",
        "difficulty": "intermediate",
        "question_type": "coding",
        "expected_answer_format": "code_dsa",
        "question_text": (
            "Explain how to design a bug-free lower-bound binary search and extend the same monotonic predicate idea "
            "to binary searching over an answer space (e.g., minimum capacity to ship packages within D days)."
        ),
        "constraints_text": "Be explicit about half-open vs closed intervals and termination guarantees.",
        "key_concepts": [
            "monotonic boolean predicate F..F T..T",
            "clear invariant on lo and hi (`while lo < hi:` with `mid = lo + (hi - lo) // 2`)",
            "if predicate(mid) is true -> shrink right: `hi = mid`; else `lo = mid + 1`",
            "O(N log(range)) time when checking feasibility takes O(N)",
        ],
        "common_mistakes": [
            "Off-by-one infinite loops when setting `lo = mid` with floor midpoint",
            "Applying binary search without verifying predicate monotonicity",
        ],
        "ideal_answer_payload": {
            "summary": "Frame binary search as finding the first index where a monotonic predicate turns True, using `while lo < hi:` and `hi = mid` vs `lo = mid + 1`.",
            "structure": [
                "1. Identify lower/upper bounds `[lo, hi]`.",
                "2. Define `feasible(x)` monotonic function (if `x` works, every `y > x` works).",
                "3. Use `mid = (lo + hi) // 2`; on True keep `mid` via `hi = mid`, else `lo = mid + 1`.",
            ],
            "reference_code": (
                "def min_feasible(lo: int, hi: int, feasible) -> int:\n"
                "    while lo < hi:\n"
                "        mid = lo + (hi - lo) // 2\n"
                "        if feasible(mid):\n"
                "            hi = mid\n"
                "        else:\n"
                "            lo = mid + 1\n"
                "    return lo"
            ),
        },
        "skill_tags": ["binary_search", "sorting", "invariants"],
    },
    {
        "question_key": "dsa_lru_cache_design",
        "version_number": 1,
        "category": "dsa",
        "topic": "Linked Lists & Cache Design",
        "canonical_skill_key": "data_structures_algorithms",
        "difficulty": "advanced",
        "question_type": "system_design",
        "expected_answer_format": "code_dsa",
        "question_text": (
            "Design an `LRUCache` supporting `get(key)` and `put(key, value)` in strict O(1) time. "
            "Explain why neither a hash map alone nor a singly linked list alone achieves O(1) eviction and recency updates."
        ),
        "constraints_text": "Handle capacity >= 1, updating existing keys, and sentinel head/tail dummy nodes cleanly.",
        "key_concepts": [
            "hash map (key -> doubly-linked node) + doubly linked list (recency order)",
            "why doubly linked: removing arbitrary interior node on cache hit requires `prev` pointer in O(1)",
            "dummy head and tail sentinel nodes eliminate null-pointer edge cases",
            "put on existing key updates value and moves node to MRU without inflating size",
        ],
        "common_mistakes": [
            "Using a singly linked list (O(n) node removal) or OrderedDict without explaining mechanics",
            "Evicting before checking whether `put` key already exists in cache",
        ],
        "ideal_answer_payload": {
            "summary": "Combine a hash map (`key -> Node`) for O(1) lookup with a sentinel doubly linked list for O(1) node promotion and LRU tail eviction.",
            "structure": [
                "1. Data structures: `dict[key, Node]` + doubly linked list between `head` and `tail` sentinels.",
                "2. `get`: lookup node, detach + insert at MRU front, return value.",
                "3. `put`: if key exists update value & move to front; else insert new node and evict `tail.prev` if over capacity.",
            ],
        },
        "skill_tags": ["linked_list", "hashing", "design"],
    },
    {
        "question_key": "dsa_topological_sort_cycles",
        "version_number": 1,
        "category": "dsa",
        "topic": "Graphs & Topological Sort",
        "canonical_skill_key": "data_structures_algorithms",
        "difficulty": "advanced",
        "question_type": "coding",
        "expected_answer_format": "code_dsa",
        "question_text": (
            "Given `num_tasks` and prerequisite edges `[a, b]` meaning `b` must run before `a`, return a valid build order "
            "or detect if a cycle prevents completion. Compare Kahn's BFS in-degree algorithm vs 3-color DFS."
        ),
        "constraints_text": "Disconnected components, multiple valid orders, and explicit cycle detection must all work in O(V + E).",
        "key_concepts": [
            "DAG requirement (directed acyclic graph)",
            "Kahn's algorithm tracks in-degrees and processes zero-in-degree queue",
            "cycle detection in Kahn's: processed count < num_tasks",
            "DFS cycle detection requires 3 states (unvisited / visiting / visited), not 2",
        ],
        "common_mistakes": [
            "Using a 2-state visited boolean in directed graph DFS, falsely flagging cross edges as cycles or missing back edges",
            "Forgetting disconnected vertices with zero in-degree",
        ],
        "ideal_answer_payload": {
            "summary": "Use Kahn's in-degree BFS or 3-state DFS; valid ordering exists iff all V nodes are emitted (no cycle).",
            "reference_code": (
                "from collections import deque\n\n"
                "def topo_order(n: int, prereqs: list[tuple[int, int]]) -> list[int]:\n"
                "    adj: list[list[int]] = [[] for _ in range(n)]\n"
                "    indeg = [0] * n\n"
                "    for a, b in prereqs:\n"
                "        adj[b].append(a)\n"
                "        indeg[a] += 1\n"
                "    q = deque(i for i in range(n) if indeg[i] == 0)\n"
                "    order: list[int] = []\n"
                "    while q:\n"
                "        u = q.popleft()\n"
                "        order.append(u)\n"
                "        for v in adj[u]:\n"
                "            indeg[v] -= 1\n"
                "            if indeg[v] == 0:\n"
                "                q.append(v)\n"
                "    return order if len(order) == n else []"
            ),
        },
        "skill_tags": ["graphs", "dag", "topological_sort"],
    },

    # ---------------- PYTHON ----------------
    {
        "question_key": "python_mutable_default_argument_trap",
        "version_number": 1,
        "category": "python",
        "topic": "Functions & Mutability",
        "canonical_skill_key": "python",
        "difficulty": "beginner",
        "question_type": "debugging",
        "expected_answer_format": "code_python",
        "question_text": (
            "Why is `def append_item(x, bucket=[]): bucket.append(x); return bucket` a notorious Python bug, "
            "when are default arguments evaluated, and how do you write it safely?"
        ),
        "constraints_text": "Explain function object binding (`__defaults__`) and show the clean `None` sentinel pattern.",
        "key_concepts": [
            "default values are evaluated once at `def` definition time, not on each function call",
            "mutable objects like `list`/`dict` stored in `__defaults__` persist across calls",
            "idiomatic fix uses `bucket: list | None = None` and creates `bucket = [] if bucket is None else list(bucket)` or `if bucket is None: bucket = []`",
        ],
        "common_mistakes": [
            "Thinking Python creates a fresh default list every time the function executes",
            "Using `bucket = bucket or []`, which silently ignores an intentionally passed empty list `[]`",
        ],
        "ideal_answer_payload": {
            "summary": "Python evaluates defaults once at function definition (`def` execution), so mutable defaults share state across calls. Use `bucket: list | None = None` and `if bucket is None:`.",
            "reference_code": (
                "def append_item(x, bucket: list | None = None) -> list:\n"
                "    if bucket is None:\n"
                "        bucket = []\n"
                "    bucket.append(x)\n"
                "    return bucket"
            ),
        },
        "skill_tags": ["python", "mutability", "functions"],
    },
    {
        "question_key": "python_shallow_vs_deep_copy",
        "version_number": 1,
        "category": "python",
        "topic": "Object Model & Copying",
        "canonical_skill_key": "python",
        "difficulty": "beginner",
        "question_type": "conceptual",
        "expected_answer_format": "text",
        "question_text": (
            "Contrast `b = a`, `b = a.copy()` (shallow copy), and `b = copy.deepcopy(a)` for nested structures like "
            "`[[1, 2], [3, 4]]` or dicts containing lists. Explain `is` vs `==` cleanly."
        ),
        "constraints_text": "Be precise about object identity (`id()`), outer container vs nested inner references.",
        "key_concepts": [
            "`b = a` only binds another name to the exact same object (`a is b`)",
            "shallow copy constructs a new outer container, copying references to inner nested objects",
            "`copy.deepcopy` recursively clones nested mutable subobjects and tracks memoized cycles",
            "`==` tests value equality (`__eq__`), whereas `is` tests object identity (`id(a) == id(b)`)",
        ],
        "common_mistakes": [
            "Assuming `list.copy()` or `a[:]` prevents mutating nested lists inside a 2D list",
            "Confusing `is` with `==` on strings or larger integers",
        ],
        "ideal_answer_payload": {
            "summary": "Assignment shares one object; shallow copy creates a new outer container whose inner elements still point to the originals; deep copy recursively duplicates nested objects.",
        },
        "skill_tags": ["python", "memory_model", "copying"],
    },
    {
        "question_key": "python_dict_set_hashing_complexity",
        "version_number": 1,
        "category": "python",
        "topic": "Dictionaries, Sets & Hashing",
        "canonical_skill_key": "python",
        "difficulty": "intermediate",
        "question_type": "conceptual",
        "expected_answer_format": "text",
        "question_text": (
            "Why are `list`, `dict`, and `set` lookups fundamentally different in asymptotic performance? "
            "Also explain the contract between `__hash__` and `__eq__` if a custom class overrides `__eq__`."
        ),
        "constraints_text": "Include why defining `__eq__` automatically disables default `__hash__` in Python 3.",
        "key_concepts": [
            "`x in list` is O(n) linear scan; `x in dict/set` is O(1) average hash-table lookup (O(n) worst-case collisions)",
            "hashable invariant: `a == b` MUST imply `hash(a) == hash(b)`, and hash must remain immutable over object lifetime",
            "mutable built-ins (list/dict/set) raise TypeError: unhashable type",
            "overriding `__eq__` sets `__hash__ = None` automatically unless explicitly defined safely (e.g., frozen dataclass)",
        ],
        "common_mistakes": [
            "Using mutable keys or overriding `__eq__` and returning arbitrary `hash()` breaks dict/set lookup",
            "Saying dict lookup is unconditionally O(1) without noting hash collision worst case",
        ],
        "ideal_answer_payload": {
            "summary": "Dict/set use open-addressed hash tables giving O(1) expected membership vs O(n) list scans; equality and hash must stay consistent (`a == b => hash(a) == hash(b)`).",
        },
        "skill_tags": ["python", "hashing", "dictionaries"],
    },
    {
        "question_key": "python_generators_iterators_memory",
        "version_number": 1,
        "category": "python",
        "topic": "Iterators & Generators",
        "canonical_skill_key": "python",
        "difficulty": "intermediate",
        "question_type": "coding",
        "expected_answer_format": "code_python",
        "question_text": (
            "Explain the iterator protocol (`__iter__`, `__next__`) vs generator functions (`yield`). "
            "Write a memory-efficient streaming pipeline to read a multi-GB log file and count ERROR lines, and explain one pitfall of single-pass generators."
        ),
        "constraints_text": "Discuss lazy evaluation (`O(1)` memory vs loading list), `StopIteration`, and generator exhaustion.",
        "key_concepts": [
            "generator functions suspend execution frame state at each `yield` cleanly without storing all items in RAM",
            "streaming file iteration `for line in f:` yields line-by-line rather than `f.readlines()`",
            "generators are single-use iterators: exhausting once leaves subsequent loops empty",
            "`__iter__` on an iterator returns `self`; `__next__` raises `StopIteration` when done",
        ],
        "common_mistakes": [
            "Calling `f.readlines()` or list comprehension `[line ...]` inside a streaming pipeline, buffering GBs into RAM",
            "Reusing an exhausted generator expecting a second pass",
        ],
        "ideal_answer_payload": {
            "summary": "Generators yield lazily one item at a time with O(1) memory overhead instead of materializing huge lists, and they exhaust after one pass.",
            "reference_code": (
                "from collections.abc import Iterator\n"
                "from pathlib import Path\n\n"
                "def iter_errors(path: Path) -> Iterator[str]:\n"
                "    with path.open('r', encoding='utf-8') as fh:\n"
                "        for line in fh:\n"
                "            if 'ERROR' in line:\n"
                "                yield line.rstrip('\\n')\n\n"
                "error_count = sum(1 for _ in iter_errors(Path('app.log')))"
            ),
        },
        "skill_tags": ["python", "generators", "iterators"],
    },
    {
        "question_key": "python_decorators_closures_wraps",
        "version_number": 1,
        "category": "python",
        "topic": "Decorators & Closures",
        "canonical_skill_key": "python",
        "difficulty": "intermediate",
        "question_type": "coding",
        "expected_answer_format": "code_python",
        "question_text": (
            "Write a parameterized `@retry(max_attempts=3)` decorator that preserves function metadata and catches only transient exceptions. "
            "Explain how nested closures and `@functools.wraps` work."
        ),
        "constraints_text": "Preserve `__name__`, `__doc__`, and return value; do not swallow non-transient bugs silently.",
        "key_concepts": [
            "3-layer structure when decorator takes arguments (`decorator_factory -> decorator -> wrapper`)",
            "`*args, **kwargs` forwarding and returning inner function result",
            "`@functools.wraps(func)` copies `__name__`, `__doc__`, `__wrapped__` onto wrapper",
            "closure captures free variables (`max_attempts`, `func`) from enclosing scopes",
        ],
        "common_mistakes": [
            "Missing outer factory layer when accepting decorator arguments",
            "Omitting `@functools.wraps`, breaking introspection, FastAPI signatures, and tracebacks",
            "Catching bare `Exception` blindly or forgetting `raise` on final attempt",
        ],
        "ideal_answer_payload": {
            "summary": "Use a factory returning the decorator around `@functools.wraps(fn)` to preserve signatures while closing over retry parameters.",
            "reference_code": (
                "import functools\n"
                "from typing import Callable\n\n"
                "def retry(max_attempts: int = 3, exc_types: tuple[type[Exception], ...] = (TimeoutError,)):\n"
                "    def decorator(fn: Callable):\n"
                "        @functools.wraps(fn)\n"
                "        def wrapper(*args, **kwargs):\n"
                "            for attempt in range(1, max_attempts + 1):\n"
                "                try:\n"
                "                    return fn(*args, **kwargs)\n"
                "                except exc_types:\n"
                "                    if attempt == max_attempts:\n"
                "                        raise\n"
                "        return wrapper\n"
                "    return decorator"
            ),
        },
        "skill_tags": ["python", "decorators", "closures"],
    },
    {
        "question_key": "python_context_managers_exceptions",
        "version_number": 1,
        "category": "python",
        "topic": "Context Managers & Exceptions",
        "canonical_skill_key": "python",
        "difficulty": "intermediate",
        "question_type": "conceptual",
        "expected_answer_format": "code_python",
        "question_text": (
            "Explain how Python's `with` statement manages resource cleanup cleanly even on exceptions using `__enter__` / `__exit__` "
            "and `@contextlib.contextmanager`. What happens if `__exit__` returns a truthy value?"
        ),
        "constraints_text": "Mention `try/finally` inside `@contextmanager` and exception suppression semantics.",
        "key_concepts": [
            "`__exit__(self, exc_type, exc_val, exc_tb)` always executes on block exit or exception",
            "returning truthy from `__exit__` suppresses the exception (normally avoid unless deliberate)",
            "`@contextlib.contextmanager` MUST wrap `yield` in `try ... finally:` so cleanup runs when caller raises",
        ],
        "common_mistakes": [
            "Placing cleanup after `yield` without `try/finally` in `@contextmanager` (cleanup gets skipped on exception)",
            "Accidentally returning True from `__exit__` and hiding errors",
        ],
        "ideal_answer_payload": {
            "summary": "The context manager protocol guarantees teardown via `__exit__` (or `try/finally` around `yield`), suppressing exceptions only if `__exit__` returns truthy.",
        },
        "skill_tags": ["python", "exceptions", "context_managers"],
    },
    {
        "question_key": "python_gil_concurrency_vs_parallelism",
        "version_number": 1,
        "category": "python",
        "topic": "Concurrency, Async & GIL",
        "canonical_skill_key": "python",
        "difficulty": "advanced",
        "question_type": "conceptual",
        "expected_answer_format": "text",
        "question_text": (
            "Explain what CPython's Global Interpreter Lock (GIL) protects, why `threading` helps I/O-bound workloads but not pure-Python CPU-bound loops, "
            "and how to pick between `asyncio`, `threading`, and `multiprocessing`."
        ),
        "constraints_text": "Reference CPython memory safety (refcounting) and C extensions releasing the GIL cleanly.",
        "key_concepts": [
            "GIL serializes Python bytecode execution per process to protect CPython object refcounts safely",
            "I/O syscalls (sockets, disk, sleep) and C extensions (NumPy) release the GIL, so threads overlap cleanly",
            "`asyncio` gives single-threaded cooperative concurrency for high-concurrency network I/O with minimal memory",
            "`multiprocessing` spawns separate processes with separate GILs for true multi-core CPU parallelism (at IPC serialization cost)",
        ],
        "common_mistakes": [
            "Claiming Python threads run bytecode simultaneously across CPU cores in standard CPython",
            "Using async without awaiting non-blocking drivers (e.g., blocking `time.sleep` or sync sqlite3 inside an async route)",
        ],
        "ideal_answer_payload": {
            "summary": "The GIL prevents simultaneous pure-Python bytecode across threads; use `asyncio` or `threading` for I/O-bound tasks (GIL released during I/O) and `multiprocessing` for CPU-bound Python work.",
        },
        "skill_tags": ["python", "gil", "concurrency", "asyncio"],
    },

    # ---------------- SQL ----------------
    {
        "question_key": "sql_left_join_where_vs_on_trap",
        "version_number": 1,
        "category": "sql",
        "topic": "Joins & Filter Placement",
        "canonical_skill_key": "sql",
        "difficulty": "beginner",
        "question_type": "query_reasoning",
        "expected_answer_format": "code_sql",
        "question_text": (
            "Suppose we have `companies(id, name)` and `applications(id, company_id, status)`. "
            "Explain why putting `WHERE a.status = 'submitted'` turns a `LEFT JOIN` into an `INNER JOIN`, "
            "and show the exact query to list EVERY company alongside its submitted application count (including 0)."
        ),
        "constraints_text": "Keep companies with zero submitted applications in the output with count 0.",
        "key_concepts": [
            "LEFT JOIN outputs NULL columns for unmatched right rows; `WHERE a.status = ...` rejects NULLs after join",
            "placing the status predicate inside `LEFT JOIN ... ON a.company_id = c.id AND a.status = 'submitted'` preserves unmatched left rows",
            "`COUNT(a.id)` counts non-null right rows cleanly (whereas `COUNT(*)` returns 1 for an unmatched company!)",
        ],
        "common_mistakes": [
            "Filtering right table columns in `WHERE` instead of `ON` clause",
            "Using `COUNT(*)` instead of `COUNT(a.id)`, returning 1 instead of 0 for companies with zero matches",
        ],
        "ideal_answer_payload": {
            "summary": "Move the right-table predicate into the `ON` clause and aggregate with `COUNT(a.id)` rather than `COUNT(*)`.",
            "reference_code": (
                "SELECT c.id, c.name, COUNT(a.id) AS submitted_count\n"
                "FROM companies c\n"
                "LEFT JOIN applications a\n"
                "  ON a.company_id = c.id AND a.status = 'submitted'\n"
                "GROUP BY c.id, c.name;"
            ),
        },
        "skill_tags": ["sql", "joins", "aggregation"],
    },
    {
        "question_key": "sql_where_vs_having_execution_order",
        "version_number": 1,
        "category": "sql",
        "topic": "Aggregation & Execution Order",
        "canonical_skill_key": "sql",
        "difficulty": "beginner",
        "question_type": "conceptual",
        "expected_answer_format": "code_sql",
        "question_text": (
            "What is the logical SQL execution order of `SELECT`, `FROM`, `WHERE`, `GROUP BY`, `HAVING`, `ORDER BY`, and `LIMIT`? "
            "Explain why filtering non-aggregated rows in `WHERE` outperforms `HAVING`."
        ),
        "constraints_text": "Be clear about column aliases availability in `WHERE` vs `ORDER BY`.",
        "key_concepts": [
            "logical evaluation order: FROM/JOIN -> WHERE -> GROUP BY -> HAVING -> SELECT (aliases) -> ORDER BY -> LIMIT",
            "`WHERE` runs before grouping, shrinking rows entering hash/sort aggregation",
            "`HAVING` filters grouped aggregates (e.g., `COUNT(*) >= 3`) after `GROUP BY`",
            "`WHERE` cannot reference `SELECT` aliases because `SELECT` executes logically later",
        ],
        "common_mistakes": [
            "Putting non-aggregate row predicates in `HAVING` instead of `WHERE`",
            "Attempting to use a `SELECT` alias inside `WHERE`",
        ],
        "ideal_answer_payload": {
            "summary": "SQL evaluates FROM -> WHERE -> GROUP BY -> HAVING -> SELECT -> ORDER BY -> LIMIT. Use `WHERE` to prune rows early and `HAVING` strictly for post-group aggregate conditions.",
        },
        "skill_tags": ["sql", "group_by", "execution_order"],
    },
    {
        "question_key": "sql_null_three_valued_not_in_trap",
        "version_number": 1,
        "category": "sql",
        "topic": "NULL Semantics & Subqueries",
        "canonical_skill_key": "sql",
        "difficulty": "intermediate",
        "question_type": "query_reasoning",
        "expected_answer_format": "code_sql",
        "question_text": (
            "Explain SQL's three-valued logic (`TRUE`, `FALSE`, `UNKNOWN`) and why `SELECT * FROM jobs WHERE company_id NOT IN (SELECT company_id FROM blocked)` "
            "unexpectedly returns ZERO rows if even one row in `blocked` has `company_id IS NULL`. Show safer alternatives."
        ),
        "constraints_text": "Compare `NOT IN` vs `NOT EXISTS` vs `LEFT JOIN ... WHERE right.id IS NULL`.",
        "key_concepts": [
            "`x NOT IN (1, NULL)` expands to `x != 1 AND x != NULL`, where `x != NULL` is `UNKNOWN`, making the AND false/unknown for every row",
            "`= NULL` fails; must use `IS NULL` / `IS NOT NULL`",
            "`NOT EXISTS (SELECT 1 FROM blocked b WHERE b.company_id = j.company_id)` safely handles NULLs and short-circuits",
            "null-safe `LEFT JOIN` + `WHERE b.company_id IS NULL` also avoids the trap",
        ],
        "common_mistakes": [
            "Writing `col = NULL` or trusting `NOT IN` on nullable subquery columns",
        ],
        "ideal_answer_payload": {
            "summary": "Because any comparison with `NULL` yields `UNKNOWN`, a single `NULL` inside `NOT IN (...)` collapses the entire result set to empty. Prefer `NOT EXISTS` or anti-`LEFT JOIN`.",
            "reference_code": (
                "SELECT j.*\n"
                "FROM jobs j\n"
                "WHERE NOT EXISTS (\n"
                "    SELECT 1 FROM blocked b WHERE b.company_id = j.company_id\n"
                ");"
            ),
        },
        "skill_tags": ["sql", "null_handling", "subqueries"],
    },
    {
        "question_key": "sql_window_row_number_rank_dense",
        "version_number": 1,
        "category": "sql",
        "topic": "Window Functions & Ranking",
        "canonical_skill_key": "sql",
        "difficulty": "intermediate",
        "question_type": "coding",
        "expected_answer_format": "code_sql",
        "question_text": (
            "Write a SQL query using a CTE and window function to find the top 2 highest-scoring job matches per company, "
            "and explain exact tie behavior differences between `ROW_NUMBER()`, `RANK()`, and `DENSE_RANK()`."
        ),
        "constraints_text": "Show `PARTITION BY` and `ORDER BY`, and explain deterministic tie-breaking.",
        "key_concepts": [
            "for tied scores `(90, 90, 80)`: `ROW_NUMBER` gives `(1, 2, 3)`, `RANK` gives `(1, 1, 3)` (gap), `DENSE_RANK` gives `(1, 1, 2)` (no gap)",
            "window functions evaluate after `WHERE`/`GROUP BY`, so filter `rn <= 2` in an outer query/CTE (unless dialect supports `QUALIFY`)",
            "deterministic tie-breaker in `ORDER BY score DESC, job_id ASC` ensures reproducible `ROW_NUMBER` results",
        ],
        "common_mistakes": [
            "Writing `WHERE ROW_NUMBER() OVER (...) <= 2` in the same SELECT block",
            "Using `ROW_NUMBER` on ties without a secondary tie-breaker column",
        ],
        "ideal_answer_payload": {
            "summary": "Rank rows inside a CTE via `PARTITION BY company_id ORDER BY score DESC` then filter in the outer `WHERE`, choosing `ROW_NUMBER` / `RANK` / `DENSE_RANK` based on desired tie handling.",
            "reference_code": (
                "WITH ranked AS (\n"
                "    SELECT job_id, company_id, score,\n"
                "           DENSE_RANK() OVER (PARTITION BY company_id ORDER BY score DESC, job_id ASC) AS rnk\n"
                "    FROM job_scores\n"
                ")\n"
                "SELECT job_id, company_id, score, rnk\n"
                "FROM ranked\n"
                "WHERE rnk <= 2;"
            ),
        },
        "skill_tags": ["sql", "window_functions", "cte"],
    },
    {
        "question_key": "sql_composite_index_leftmost_selectivity",
        "version_number": 1,
        "category": "sql",
        "topic": "Indexes & Query Reasoning",
        "canonical_skill_key": "sql",
        "difficulty": "advanced",
        "question_type": "query_reasoning",
        "expected_answer_format": "text",
        "question_text": (
            "Given index `idx_apps_status_date ON applications(status, updated_at)`, explain which queries can use it efficiently "
            "and why column order matters: (A) `WHERE status = 'interview' ORDER BY updated_at`, "
            "(B) `WHERE updated_at > '2026-10-01'`, and (C) `WHERE LOWER(status) = 'interview'`."
        ),
        "constraints_text": "Reference B-tree leftmost prefix rule, sargability, and write amplification trade-offs.",
        "key_concepts": [
            "(A) uses full composite index for equality filter + pre-sorted range/ORDER BY",
            "(B) skips leading column `status` and usually degrades to full table/index scan unless high-selectivity or different index",
            "(C) wrapping indexed column in `LOWER(status)` breaks B-tree sargability unless expression index exists",
            "equality predicates should generally precede inequality/range predicates (`updated_at > ...`) in B-tree composite keys",
            "extra indexes slow down `INSERT`/`UPDATE`/`DELETE` writes",
        ],
        "common_mistakes": [
            "Assuming a composite index `(a, b)` accelerates queries filtering only on `b` cleanly",
            "Using non-sargable functions like `YEAR(created_at) = 2026` instead of half-open date ranges",
        ],
        "ideal_answer_payload": {
            "summary": "B-tree composite indexes satisfy leftmost prefixes and equality-before-range predicates; wrapping the column in `LOWER()` destroys sargability unless an expression index matches.",
        },
        "skill_tags": ["sql", "indexing", "query_optimization"],
    },
    {
        "question_key": "sql_fanout_many_to_many_join_bug",
        "version_number": 1,
        "category": "sql",
        "topic": "Query Correctness & Aggregation",
        "canonical_skill_key": "sql",
        "difficulty": "advanced",
        "question_type": "debugging",
        "expected_answer_format": "code_sql",
        "question_text": (
            "You join `jobs` to `job_requirements` AND `jobs` to `applications` in a single query before computing `COUNT(*)`. "
            "Why does this silently inflate counts (join fan-out / Cartesian product per job), and how do you fix it?"
        ),
        "constraints_text": "Explain cardinality explosion and show CTE pre-aggregation vs subquery separation.",
        "key_concepts": [
            "joining two independent 1:N children on the same parent multiplies rows (M reqs x K apps per job)",
            "`SUM()` or `COUNT(*)` becomes inflated by multiplicative factor",
            "fix by aggregating each child table independently in CTEs/subqueries keyed by `job_id` before joining back to `jobs`",
            "`COUNT(DISTINCT id)` helps only counts, NOT `SUM()` totals!",
        ],
        "common_mistakes": [
            "Assuming `COUNT(DISTINCT)` fixes `SUM()` inflation as well (it doesn't safely fix duplicate sums with ties!)",
        ],
        "ideal_answer_payload": {
            "summary": "Joining two unrelated one-to-many child tables causes per-parent Cartesian fan-out. Pre-aggregate each child table in separate CTEs before joining.",
            "reference_code": (
                "WITH req_counts AS (\n"
                "    SELECT job_id, COUNT(*) AS req_cnt FROM job_requirements GROUP BY job_id\n"
                "), app_counts AS (\n"
                "    SELECT job_id, COUNT(*) AS app_cnt FROM applications GROUP BY job_id\n"
                ")\n"
                "SELECT j.id, COALESCE(r.req_cnt, 0) AS reqs, COALESCE(a.app_cnt, 0) AS apps\n"
                "FROM jobs j\n"
                "LEFT JOIN req_counts r ON r.job_id = j.id\n"
                "LEFT JOIN app_counts a ON a.job_id = j.id;"
            ),
        },
        "skill_tags": ["sql", "joins", "debugging"],
    },

    # ---------------- MACHINE LEARNING ----------------
    {
        "question_key": "ml_data_leakage_splits",
        "version_number": 1,
        "category": "ml",
        "topic": "Data Leakage & Validation",
        "canonical_skill_key": "machine_learning",
        "difficulty": "beginner",
        "question_type": "case_scenario",
        "expected_answer_format": "structured_ml",
        "question_text": (
            "A team computes `StandardScaler().fit_transform(X)` and handles missing-value imputation on the entire dataset before `train_test_split`, "
            "then reports 96% validation accuracy. Identify what is wrong, why production performance drops, and the exact fix."
        ),
        "constraints_text": "Address preprocessing statistics leakage, time-series leakage, and scikit-learn `Pipeline` usage.",
        "key_concepts": [
            "preprocessing leakage: test/validation mean, variance, imputer stats or target encodings leak future/test distribution into training",
            "fit preprocessing (`scaler.fit`, imputer, PCA, feature selection) strictly on `X_train` (inside each CV fold!) and only `.transform` val/test",
            "use `sklearn.pipeline.Pipeline` inside CV to make leakage structurally impossible",
            "check group/temporal ordering (`GroupKFold` / time split) when samples aren't i.i.d.",
        ],
        "common_mistakes": [
            "Fixing only the scaler while still doing SMOTE oversampling or feature selection across the whole dataset before CV",
        ],
        "ideal_answer_payload": {
            "summary": "Fitting scalers/imputers before splitting leaks validation distribution statistics into training. Wrap all stateful preprocessing in a `Pipeline` fit exclusively inside training folds.",
        },
        "skill_tags": ["machine_learning", "data_leakage", "validation"],
    },
    {
        "question_key": "ml_imbalanced_metrics_precision_recall",
        "version_number": 1,
        "category": "ml",
        "topic": "Evaluation Metrics",
        "canonical_skill_key": "machine_learning",
        "difficulty": "beginner",
        "question_type": "case_scenario",
        "expected_answer_format": "structured_ml",
        "question_text": (
            "In a fraud/defect classifier where only 0.5% of rows are positive, a naive model predicting all negatives achieves 99.5% accuracy. "
            "Compare Accuracy, Precision, Recall, F1, ROC-AUC, and PR-AUC, and explain how you choose the decision threshold."
        ),
        "constraints_text": "Connect metric choice directly to false-positive vs false-negative business costs.",
        "key_concepts": [
            "accuracy is misleading on heavy class imbalance",
            "Precision = TP/(TP+FP) checks alarm reliability; Recall = TP/(TP+FN) checks capture rate",
            "PR-AUC evaluates positive-class ranking better than ROC-AUC when negatives dominate (`TNR` stays high effortlessly)",
            "decision threshold should maximize expected utility / cost-weighted F-beta rather than defaulting blindly to 0.5",
        ],
        "common_mistakes": [
            "Saying ROC-AUC is completely unaffected by imbalance interpretation (false positive rate denominator has huge TN)",
            "Evaluating probability ranking metrics without considering threshold calibration",
        ],
        "ideal_answer_payload": {
            "summary": "Avoid accuracy on rare events; track Precision/Recall/PR-AUC directly and tune the operating threshold according to FP vs FN error costs.",
        },
        "skill_tags": ["machine_learning", "metrics", "classification"],
    },
    {
        "question_key": "ml_regularization_l1_vs_l2",
        "version_number": 1,
        "category": "ml",
        "topic": "Overfitting & Regularization",
        "canonical_skill_key": "machine_learning",
        "difficulty": "intermediate",
        "question_type": "conceptual",
        "expected_answer_format": "structured_ml",
        "question_text": (
            "Compare L1 (Lasso) vs L2 (Ridge) regularization mathematically and geometrically: why does L1 drive some weights to exact zero "
            "while L2 shrinks weights toward zero smoothly? When would you use ElasticNet or feature scaling?"
        ),
        "constraints_text": "Mention diamond (L1 ball) vs circle/sphere (L2 ball) constraint geometry and feature scaling dependency.",
        "key_concepts": [
            "L1 adds lambda * sum(|w_i|) producing sparse weights (corners of diamond ball lie on coordinate axes)",
            "L2 adds lambda * sum(w_i^2) shrinking correlated features proportionally (differentiable everywhere)",
            "feature scaling MUST happen before regularized linear models because penalty affects unscaled magnitudes unevenly",
            "ElasticNet mixes L1 + L2 to handle groups of correlated features cleanly",
        ],
        "common_mistakes": [
            "Saying L1 is differentiable everywhere or forgets scaling requirement",
            "Confusing which penalty produces exact sparsity",
        ],
        "ideal_answer_payload": {
            "summary": "L1 penalizes absolute weight magnitude (`|w|`) hitting corners on axes to yield sparsity; L2 penalizes squared weights (`w^2`) shrinking weights smoothly; always standardize feature scales first.",
        },
        "skill_tags": ["machine_learning", "regularization", "linear_models"],
    },
    {
        "question_key": "ml_bias_variance_trees_ensembles",
        "version_number": 1,
        "category": "ml",
        "topic": "Model Selection & Bias-Variance",
        "canonical_skill_key": "machine_learning",
        "difficulty": "intermediate",
        "question_type": "conceptual",
        "expected_answer_format": "structured_ml",
        "question_text": (
            "Distinguish high bias (underfitting) from high variance (overfitting) using training vs validation error curves, "
            "and contrast how Bagging (Random Forest) vs Boosting (Gradient Boosted Trees) reduce those errors."
        ),
        "constraints_text": "Connect deep vs shallow base learners clearly.",
        "key_concepts": [
            "high bias: both train and validation error are high; high variance: low train error, much higher val error",
            "Random Forest averages parallel deep unpruned trees across bootstrap samples + feature subsampling -> reduces variance",
            "Gradient Boosting sequentially trains shallow weak trees on pseudo-residuals -> primarily reduces bias (watch learning rate / regularization vs overfitting)",
        ],
        "common_mistakes": [
            "Claiming Random Forest boosts residuals or primarily lowers bias",
            "Adding more training data when the model suffers purely from high bias (underfitting)",
        ],
        "ideal_answer_payload": {
            "summary": "High bias hurts both train and val errors; high variance opens a generalization gap. Bagging reduces variance via parallel deep trees; Boosting reduces bias by sequentially fitting shallow residual learners.",
        },
        "skill_tags": ["machine_learning", "ensembles", "bias_variance"],
    },
    {
        "question_key": "ml_rag_retrieval_vs_hallucination_eval",
        "version_number": 1,
        "category": "ml",
        "topic": "Applied AI / RAG Evaluation",
        "canonical_skill_key": "rag",
        "difficulty": "advanced",
        "question_type": "system_design",
        "expected_answer_format": "structured_ml",
        "question_text": (
            "You built a Retrieval-Augmented Generation (RAG) Q&A system over technical documents, and users report wrong answers. "
            "How do you systematically separate retrieval failures from generation hallucinations, and how do chunking and hybrid search help?"
        ),
        "constraints_text": "Include concrete offline metrics for retrieval vs grounded generation.",
        "key_concepts": [
            "decouple evaluation: Retrieval (Recall@k, MRR, NDCG on gold doc/chunk) vs Generation (faithfulness / groundedness against retrieved context)",
            "dense embeddings alone miss exact IDs/symbols/acronyms -> hybrid search (BM25 + dense vector + RRF + cross-encoder reranker)",
            "chunk size trade-off: tiny chunks lose surrounding context; huge chunks dilute similarity and clutter context window",
            "enforce abstinence / 'insufficient context' when top retrieval score is below threshold",
        ],
        "common_mistakes": [
            "Blaming the LLM prompt when the gold passage was never in top-k retrieved chunks",
            "Measuring only ROUGE/BLEU strings without checking retrieval recall or citation faithfulness",
        ],
        "ideal_answer_payload": {
            "summary": "Measure retrieval (Recall@k, MRR) separately from generation (context faithfulness); combine BM25 + semantic retrieval with reranking and tune chunking boundaries cleanly.",
        },
        "skill_tags": ["rag", "llm", "evaluation"],
    },
    {
        "question_key": "ml_deployment_drift_monitoring",
        "version_number": 1,
        "category": "ml",
        "topic": "MLOps & Production Drift",
        "canonical_skill_key": "machine_learning",
        "difficulty": "advanced",
        "question_type": "case_scenario",
        "expected_answer_format": "structured_ml",
        "question_text": (
            "Six months after deploying a tabular ML model, offline test metrics were great yet business impact degrades. "
            "Distinguish covariate shift (data drift), label shift, and concept drift, and explain how you monitor when ground-truth labels arrive delayed."
        ),
        "constraints_text": "Mention train-serving skew and proxy metrics / shadow monitoring.",
        "key_concepts": [
            "covariate shift: P(X) changes while P(Y|X) stays fixed; concept drift: relationship P(Y|X) itself shifts",
            "train-serving feature skew (different preprocessing library/timezone/default imputation in prod vs training)",
            "monitoring without immediate labels: track input distribution PSI/KS tests, missingness spikes, prediction confidence entropy",
            "calibrate thresholds & maintain rollback / baseline heuristic fallback",
        ],
        "common_mistakes": [
            "Conflating missing/corrupted pipeline features (train-serving skew) with organic user concept drift",
        ],
        "ideal_answer_payload": {
            "summary": "Audit train-serving feature parity first, then monitor feature/prediction shifts (PSI/KS/confidence) immediately and label/concept drift once delayed outcomes arrive.",
        },
        "skill_tags": ["machine_learning", "deployment", "monitoring"],
    },

    # ---------------- TECHNICAL FUNDAMENTALS ----------------
    {
        "question_key": "tech_http_idempotency_rest_methods",
        "version_number": 1,
        "category": "technical",
        "topic": "HTTP & API Design",
        "canonical_skill_key": "rest_api",
        "difficulty": "beginner",
        "question_type": "conceptual",
        "expected_answer_format": "structured_technical",
        "question_text": (
            "Explain HTTP method idempotency and safety (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`). "
            "Why does retrying a timed-out `POST /payments` request cause duplicate charges unless handled explicitly, and how do idempotency keys solve this?"
        ),
        "constraints_text": "Distinguish safe vs idempotent clearly and walk through client-server state transitions.",
        "key_concepts": [
            "safe methods (`GET`, `HEAD`) should not mutate server state",
            "idempotent means repeating the exact same request N times leaves server state identical to 1 call (`PUT`, `DELETE`, `GET` yes; `POST` no by default)",
            "network timeout is ambiguous: server may already have committed transaction before ACK returned",
            "`Idempotency-Key` stored with request fingerprint/response prevents duplicate side effects cleanly",
        ],
        "common_mistakes": [
            "Thinking idempotent means identical response body or HTTP status code (e.g., DELETE might return 200 then 404/204, yet resource state remains deleted)",
            "Treating `PATCH` as always idempotent (delta increments like `+10` are NOT idempotent)",
        ],
        "ideal_answer_payload": {
            "summary": "Idempotency concerns resulting resource state stability across retries, not identical response bodies. `PUT`/`DELETE` target idempotency; non-idempotent `POST` requires stored idempotency keys to avoid duplicate charges on retry.",
        },
        "skill_tags": ["http", "rest_api", "reliability"],
    },
    {
        "question_key": "tech_composition_vs_inheritance_oop",
        "version_number": 1,
        "category": "technical",
        "topic": "OOP & Software Design",
        "canonical_skill_key": "software_design",
        "difficulty": "beginner",
        "question_type": "conceptual",
        "expected_answer_format": "structured_technical",
        "question_text": (
            "Why do engineers prefer 'composition over inheritance' in application design? "
            "Give a concrete example of a fragile deep inheritance hierarchy and how composing interfaces/dependencies avoids tight coupling."
        ),
        "constraints_text": "Mention fragile base class problem, single/multiple inheritance clashes, and test mocking.",
        "key_concepts": [
            "inheritance models strict 'is-a' taxonomy and couples subclasses tightly to parent internals (fragile base class)",
            "composition ('has-a') delegates behavior to small focused collaborators/protocols swapped at runtime or in tests",
            "supports Liskov Substitution and avoids combinatorial explosion of subclasses (e.g., Auth+Retry+CachedFetcher)",
        ],
        "common_mistakes": [
            "Treating inheritance solely as a way to share utility methods instead of true behavioral subtyping",
        ],
        "ideal_answer_payload": {
            "summary": "Inheritance creates rigid compile-time coupling to parent behavior; composition delegates across small interfaces so independent capabilities (caching, retries, formatting) combine cleanly and test easily.",
        },
        "skill_tags": ["oop", "software_design", "solid"],
    },
    {
        "question_key": "tech_acid_transactions_isolation",
        "version_number": 1,
        "category": "technical",
        "topic": "DBMS & Transactions",
        "canonical_skill_key": "databases",
        "difficulty": "intermediate",
        "question_type": "conceptual",
        "expected_answer_format": "structured_technical",
        "question_text": (
            "Explain ACID properties in relational databases and contrast read phenomena: Dirty Read, Non-Repeatable Read, and Phantom Read. "
            "What trade-off happens when raising isolation level to Serializable?"
        ),
        "constraints_text": "Be concrete about locking/MVCC trade-offs.",
        "key_concepts": [
            "Atomicity (all-or-nothing), Consistency (valid constraints/invariants), Isolation (concurrent interference control), Durability (survives crash via WAL)",
            "Dirty Read sees uncommitted rollbackable writes; Non-Repeatable Read sees different values on re-read of same row; Phantom Read sees new rows matching WHERE range",
            "higher isolation reduces anomalies at the cost of lock contention / serialization aborts requiring app retries",
        ],
        "common_mistakes": [
            "Saying 'Consistency' in ACID means the same thing as eventual consistency in CAP theorem (ACID C = invariant/constraint validity)",
        ],
        "ideal_answer_payload": {
            "summary": "ACID preserves transactional reliability via WAL/atomicity and isolation controls; stricter isolation eliminates read anomalies while increasing lock contention or serialization retries.",
        },
        "skill_tags": ["dbms", "acid", "transactions"],
    },
    {
        "question_key": "tech_process_vs_thread_memory",
        "version_number": 1,
        "category": "technical",
        "topic": "Operating Systems",
        "canonical_skill_key": "operating_systems",
        "difficulty": "beginner",
        "question_type": "conceptual",
        "expected_answer_format": "structured_technical",
        "question_text": (
            "Compare an OS process and a thread in terms of address space, stack vs heap sharing, context-switch overhead, fault isolation, and synchronization needs."
        ),
        "constraints_text": "Clearly specify what threads share vs own privately.",
        "key_concepts": [
            "processes have isolated virtual address spaces (protected by MMU/page tables); crash isolation is strong",
            "threads within one process share heap, globals, code, and file descriptors, while each thread has its own stack & registers/PC",
            "process context switch flushes/switches address space/TLB making it heavier than thread switch; IPC needs pipes/sockets vs shared memory + mutexes",
            "shared heap across threads risks data races and deadlocks requiring locks/atomics",
        ],
        "common_mistakes": [
            "Thinking threads share call stacks or that processes automatically share heap objects without explicit shared memory",
        ],
        "ideal_answer_payload": {
            "summary": "Processes isolate virtual memory at higher IPC/switch cost; threads share heap & file descriptors within a process (private stacks/registers), making switches cheaper but requiring careful synchronization.",
        },
        "skill_tags": ["operating_systems", "processes", "threads"],
    },
    {
        "question_key": "tech_dns_tcp_tls_request_path",
        "version_number": 1,
        "category": "technical",
        "topic": "Computer Networks",
        "canonical_skill_key": "computer_networks",
        "difficulty": "intermediate",
        "question_type": "conceptual",
        "expected_answer_format": "structured_technical",
        "question_text": (
            "Walk through what happens on the network from typing `https://api.example.com/jobs` to receiving the HTTP 200 JSON response: "
            "include DNS resolution, TCP 3-way handshake, TLS handshake, HTTP framing, and connection reuse."
        ),
        "constraints_text": "Cover why keep-alive / HTTP/2 multiplexing lowers latency significantly on repeated requests.",
        "key_concepts": [
            "DNS lookup (browser/OS cache -> recursive resolver -> root/TLD/authoritative) -> IP address",
            "TCP 3-way handshake (SYN, SYN-ACK, ACK) establishes reliable ordered byte stream",
            "TLS handshake (certificate verification, key exchange, cipher negotiation) establishes encrypted channel",
            "HTTP request sent over TLS stream; HTTP keep-alive/HTTP2 reuses TCP+TLS connection avoiding repeated RTTs",
        ],
        "common_mistakes": [
            "Skipping TLS or assuming every API call opens a fresh TCP+TLS handshake even with keep-alive",
        ],
        "ideal_answer_payload": {
            "summary": "DNS resolves hostname to IP, TCP completes SYN/SYN-ACK/ACK, TLS verifies certs and derives session keys, then HTTP exchanges data — with keep-alive/HTTP2 pooling reusing established sockets.",
        },
        "skill_tags": ["networking", "http", "tls"],
    },
    {
        "question_key": "tech_debugging_slow_api_db_endpoint",
        "version_number": 1,
        "category": "technical",
        "topic": "Debugging & Performance",
        "canonical_skill_key": "system_design",
        "difficulty": "advanced",
        "question_type": "debugging",
        "expected_answer_format": "structured_technical",
        "question_text": (
            "An API endpoint `/api/v1/dashboard` suddenly spikes from 45 ms to 2.8 s p95 latency after shipping a feature. "
            "Describe your step-by-step investigation using logs, query profiling, N+1 query checks, and safe verification."
        ),
        "constraints_text": "Be systematic: measure first before guessing caches or throwing hardware at it.",
        "key_concepts": [
            "reproduce & isolate time breakdown: network/middleware vs app CPU vs DB query time vs external calls",
            "inspect DB query count & `EXPLAIN QUERY PLAN` for N+1 queries or missing index scans",
            "check unbounded pagination/payload serialization size or lock contention",
            "verify fix with before/after timing benchmarks & regression test",
        ],
        "common_mistakes": [
            "Jumping immediately to Redis caching over an unindexed N+1 query bug",
            "Optimizing blindly without measuring p95/trace breakdown",
        ],
        "ideal_answer_payload": {
            "summary": "Measure latency breakdown (DB vs app vs external I/O), audit query counts/EXPLAIN plans for N+1 loops or missing indexes, verify root cause in isolation, then benchmark the fix.",
        },
        "skill_tags": ["debugging", "performance", "databases"],
    },

    # ---------------- HR & BEHAVIORAL ----------------
    {
        "question_key": "hr_intro_concise_engineering",
        "version_number": 1,
        "category": "hr",
        "topic": "Self Introduction & Narrative",
        "canonical_skill_key": "communication",
        "difficulty": "beginner",
        "question_type": "behavioral_star",
        "expected_answer_format": "star_hr",
        "question_text": (
            "Walk me through your background in about 60–90 seconds: what kind of engineering problems interest you, "
            "what verified work you have built recently, and why you are targeting this type of role."
        ),
        "constraints_text": "Keep it factual, concise, and grounded strictly in your real degree, projects, and skills.",
        "key_concepts": [
            "clear present -> recent concrete engineering work -> target role connection",
            "mentions real technologies/projects accurately without buzzword stuffing",
            "quantifies only genuinely verified scope/outcomes or states qualitative engineering focus honestly",
        ],
        "common_mistakes": [
            "Reciting your entire chronological resume line-by-line for 5 minutes",
            "Claiming inflated impact numbers you cannot defend when probed",
        ],
        "ideal_answer_payload": {
            "summary": "Structure into Present (current focus/education) -> Past Proof (1–2 real projects you built and how they work) -> Future Fit (why this team's stack/problems match).",
            "structure": [
                "Present: State your current degree/role focus truthfully — `[Your Verified Degree / Focus]`.",
                "Proof: Pick one genuine project and explain problem + architecture + your exact contribution — `[Your Verified Project & Tech Stack]`.",
                "Fit: Connect directly to why this engineering role fits your trajectory.",
            ],
            "note": "Never fabricate numbers or team experience; substitute ONLY real facts from your Career Vault.",
        },
        "skill_tags": ["communication", "storytelling", "hr"],
    },
    {
        "question_key": "hr_debugging_mistake_ownership",
        "version_number": 1,
        "category": "hr",
        "topic": "Ownership & Learning from Failure",
        "canonical_skill_key": "communication",
        "difficulty": "beginner",
        "question_type": "behavioral_star",
        "expected_answer_format": "star_hr",
        "question_text": (
            "Tell me about a time a technical assumption or implementation you wrote failed or caused an issue. "
            "How did you diagnose it, take ownership, fix it, and prevent recurrence?"
        ),
        "constraints_text": "Use Situation, Task, Action, Result (STAR) and focus heavily on your own action and lesson learned.",
        "key_concepts": [
            "Situation & Task concisely framed without blaming teammates",
            "honest accountability ('I assumed X / missed edge case Y')",
            "concrete diagnostic steps + fix + systemic prevention (test/check/guardrail)",
            "measurable or verifiable takeaway",
        ],
        "common_mistakes": [
            "Choosing a disguised humble-brag ('I work too hard') instead of a real mistake",
            "Blaming vague external tools or other people entirely without personal ownership",
        ],
        "ideal_answer_payload": {
            "summary": "Pick a real technical mistake using STAR: state the mistake candidly, explain root-cause debugging + fix, and highlight the guardrail/test you added so it won't happen again.",
            "structure": [
                "Situation/Task: `[Describe the real module/project & what broke]`.",
                "Action: Acknowledge root cause without blame, walk through exact fix and prevention check added.",
                "Result: `[State true outcome — e.g., test suite caught regression / stability restored]`.",
            ],
            "note": "Replace brackets strictly with an actual bug or setback you experienced.",
        },
        "skill_tags": ["ownership", "debugging", "behavioral"],
    },
    {
        "question_key": "hr_team_technical_disagreement",
        "version_number": 1,
        "category": "hr",
        "topic": "Teamwork & Conflict Resolution",
        "canonical_skill_key": "communication",
        "difficulty": "intermediate",
        "question_type": "behavioral_star",
        "expected_answer_format": "star_hr",
        "question_text": (
            "Describe a situation where you and a teammate disagreed on a technical approach or architecture decision. "
            "How did you evaluate both options objectively and reach alignment?"
        ),
        "constraints_text": "Focus on evidence-driven compromise, listening, and shared project goals.",
        "key_concepts": [
            "understood teammate's constraints/priorities before defending own idea",
            "grounded discussion in concrete criteria (latency, maintainability, delivery deadline, POC/benchmark)",
            "committed cleanly to agreed path without lingering friction",
        ],
        "common_mistakes": [
            "Framing conflict as proving the other person 'wrong' emotionally",
            "Giving zero technical/criteria trade-off detail",
        ],
        "ideal_answer_payload": {
            "summary": "Show active listening + objective trade-off evaluation (prototype/benchmark/constraints) rather than ego, ending with mutual commitment.",
            "structure": [
                "Situation: `[Real project & exact decision you disagreed on]`.",
                "Action: Listed pros/cons objectively against shared goal; built small check/comparison if applicable.",
                "Result: `[Agreed path & project outcome]`.",
            ],
        },
        "skill_tags": ["teamwork", "conflict_resolution", "communication"],
    },
    {
        "question_key": "hr_tight_deadline_ambiguity",
        "version_number": 1,
        "category": "hr",
        "topic": "Execution Under Ambiguity",
        "canonical_skill_key": "communication",
        "difficulty": "intermediate",
        "question_type": "behavioral_star",
        "expected_answer_format": "star_hr",
        "question_text": (
            "Tell me about a time requirements were ambiguous or a deadline became tight. "
            "How did you clarify priorities, make pragmatic scope trade-offs, and still deliver reliable software?"
        ),
        "constraints_text": "Use STAR; highlight explicit prioritization criteria and stakeholder communication.",
        "key_concepts": [
            "proactive clarification of must-have vs nice-to-have criteria",
            "risk reduction (shipping verified core path cleanly rather than half-broken features)",
            "transparent early communication of trade-offs",
        ],
        "common_mistakes": [
            "Claiming you worked 20 hours straight without cutting scope or communicating",
        ],
        "ideal_answer_payload": {
            "summary": "Demonstrate calm scope triage: separate critical core path from deferrable polish, communicate early, and preserve quality gates on what ships.",
            "structure": [
                "Situation: `[Real deadline/unclear spec scenario]`.",
                "Action: Defined explicit acceptance bar, split MVP vs Phase 2, communicated early.",
                "Result: `[Honest delivery outcome]`.",
            ],
        },
        "skill_tags": ["prioritization", "ambiguity", "execution"],
    },
    {
        "question_key": "hr_learning_unfamiliar_stack_fast",
        "version_number": 1,
        "category": "hr",
        "topic": "Adaptability & Rapid Learning",
        "canonical_skill_key": "communication",
        "difficulty": "intermediate",
        "question_type": "behavioral_star",
        "expected_answer_format": "star_hr",
        "question_text": (
            "Describe a time you had to build with a language, framework, or domain tool you had never used before. "
            "What exact learning process helped you move from docs to reliable production code quickly?"
        ),
        "constraints_text": "Show structured verification mindset, not blind copy-pasting.",
        "key_concepts": [
            "targeted official docs + small isolated prototype/tests to validate assumptions",
            "identifying conceptual parallels & pitfalls (gotchas) early",
            "delivering tested working code cleanly",
        ],
        "common_mistakes": [
            "Saying 'I watched 20 hours of tutorials' without hands-on incremental verification",
        ],
        "ideal_answer_payload": {
            "summary": "Emphasize structured rapid onboarding: official docs -> tiny verified spike -> incremental tests -> real integration.",
            "structure": [
                "Situation: `[Real unfamiliar tool/framework you picked up]`.",
                "Action: How you structured learning, validated assumptions with small tests, avoided cargo-culting.",
                "Result: `[Concrete artifact built]`.",
            ],
        },
        "skill_tags": ["learning_agility", "adaptability"],
    },
    {
        "question_key": "hr_strength_weakness_authentic",
        "version_number": 1,
        "category": "hr",
        "topic": "Self-Awareness & Growth",
        "canonical_skill_key": "communication",
        "difficulty": "beginner",
        "question_type": "behavioral_star",
        "expected_answer_format": "star_hr",
        "question_text": (
            "What is one genuine engineering strength backed by work you have done, and one honest growth area you are actively improving right now?"
        ),
        "constraints_text": "Avoid cliches ('I'm a perfectionist'); pair the growth area with concrete habits/actions you take today.",
        "key_concepts": [
            "strength anchored to specific project habit/example (not just adjective)",
            "weakness is real, non-fatal, and shows active concrete mitigation habits",
        ],
        "common_mistakes": [
            "Fake weakness ('I care too much about clean code')",
            "Listing a disqualifying weakness with zero improvement plan",
        ],
        "ideal_answer_payload": {
            "summary": "Anchor strength to verified project evidence, and share a genuine growth edge paired with concrete habits you currently practice to improve it.",
        },
        "skill_tags": ["self_awareness", "communication"],
    },
    {
        "question_key": "sql_window_lag_lead_dedup_streak",
        "version_number": 1,
        "category": "sql",
        "topic": "Window Functions & Analytics",
        "canonical_skill_key": "sql",
        "difficulty": "intermediate",
        "question_type": "coding",
        "expected_answer_format": "code_sql",
        "question_text": (
            "Given an `application_events(application_id, to_status, changed_at)` audit table, write a SQL query using `LAG()` "
            "to compute the time elapsed between consecutive state transitions per application, handling the first event (`NULL`) gracefully."
        ),
        "constraints_text": "Preserve all transitions without collapsing rows via GROUP BY.",
        "key_concepts": [
            "`LAG(changed_at) OVER (PARTITION BY application_id ORDER BY changed_at ASC, id ASC)` retrieves previous event timestamp",
            "use tie-breaker (`id ASC`) when timestamps match",
            "first transition yields NULL previous timestamp cleanly without losing row",
        ],
        "common_mistakes": [
            "Using `GROUP BY application_id` which drops individual transition rows",
            "Joining the table to itself with O(n^2) inequality instead of a single O(n log n) window pass",
        ],
        "ideal_answer_payload": {
            "summary": "Partition by `application_id` ordered deterministically by `(changed_at, id)` and compare each row's `changed_at` against `LAG(changed_at)`.",
        },
        "skill_tags": ["sql", "window_functions", "analytics"],
    },
    {
        "question_key": "ml_feature_engineering_supervised_unsupervised",
        "version_number": 1,
        "category": "ml",
        "topic": "Supervised vs Unsupervised & Feature Engineering",
        "canonical_skill_key": "machine_learning",
        "difficulty": "intermediate",
        "question_type": "conceptual",
        "expected_answer_format": "structured_ml",
        "question_text": (
            "When would you pair unsupervised learning (clustering/PCA/embeddings) with a supervised pipeline, "
            "and how should categorical variables with high cardinality or rare levels be encoded without causing leakage or sparse explosion?"
        ),
        "constraints_text": "Compare one-hot encoding, ordinal encoding, hashing, and out-of-fold target encoding.",
        "key_concepts": [
            "ordinal encoding injects false numeric ordering on nominal categories for linear/distance models",
            "one-hot explodes dimensionality on high-cardinality IDs; hashing or grouping rare tail levels handles unseen categories cleanly",
            "target encoding MUST be fitted strictly out-of-fold (or smoothing/regularized inside Pipeline) to prevent severe label leakage",
        ],
        "common_mistakes": [
            "Fitting target encoding on the entire dataset or using integer label encoding inside logistic regression / KNN",
        ],
        "ideal_answer_payload": {
            "summary": "Choose encoding by cardinality and model family, bucket rare/unseen categories explicitly, and always fit target/unsupervised transformers strictly on training folds.",
        },
        "skill_tags": ["machine_learning", "feature_engineering", "encoding"],
    },
    {
        "question_key": "tech_caching_strategies_consistency",
        "version_number": 1,
        "category": "technical",
        "topic": "Caching & System Design",
        "canonical_skill_key": "system_design",
        "difficulty": "intermediate",
        "question_type": "system_design",
        "expected_answer_format": "structured_technical",
        "question_text": (
            "Compare Cache-Aside (Lazy Loading), Write-Through, and Write-Behind caching. How do you protect the database against "
            "cache stampedes (thundering herd) and stale reads when hot keys expire or update?"
        ),
        "constraints_text": "Discuss TTLs, jitter, singleflight/coalescing, and explicit invalidation vs short TTL.",
        "key_concepts": [
            "cache-aside populates only on cache miss (resilient to cache failure, risk of initial cold miss & race conditions on concurrent update/fill)",
            "write-through keeps cache updated synchronously at higher write latency; write-behind batches DB writes async at durability loss risk",
            "thundering herd mitigated with TTL jitter, singleflight/request coalescing, or background refresh-ahead",
        ],
        "common_mistakes": [
            "Assuming caching fixes slow writes or setting identical fixed TTLs across keys causing synchronized expiry spikes",
        ],
        "ideal_answer_payload": {
            "summary": "Cache-aside avoids caching cold keys while write-through trades write latency for read consistency; prevent stampedes with jittered TTLs and per-key request coalescing.",
        },
        "skill_tags": ["caching", "system_design", "reliability"],
    },
    {
        "question_key": "hr_motivation_role_alignment",
        "version_number": 1,
        "category": "hr",
        "topic": "Motivation & Role Alignment",
        "canonical_skill_key": "communication",
        "difficulty": "advanced",
        "question_type": "behavioral_star",
        "expected_answer_format": "star_hr",
        "question_text": (
            "Why are you interested in this specific engineering role and company right now, and how do you decide which engineering problems "
            "you want to grow into over your next year?"
        ),
        "constraints_text": "Connect specific technical traits of the team/role to real evidence from your preparation — avoid vague flattery.",
        "key_concepts": [
            "specific product, scale, or technical domain reason grounded in company/role context",
            "credible match between candidate's verified skills and day-1 contribution plus honest growth area",
            "clear engineering values (code quality, end-to-end ownership, user impact, observability)",
        ],
        "common_mistakes": [
            "Generic 'great culture and growth opportunity' template usable for any company",
        ],
        "ideal_answer_payload": {
            "summary": "Connect 1–2 genuine technical reasons about the team's problem space with concrete proof of how your existing work aligns and what you aim to deepen.",
            "structure": [
                "Why this problem domain: `[Verified trait of company/role you researched]`.",
                "Why your fit: `[Concrete matching skill or project from Career Vault]`.",
                "Mutual growth: What engineering depth you want to build next.",
            ],
        },
        "skill_tags": ["motivation", "role_fit", "communication"],
    },
)


def ensure_curated_question_bank_seeded(db: DatabaseManager) -> int:
    """Idempotently seed all curated baseline questions into SQLite if missing. Returns inserted count."""
    now = utc_now_iso()
    inserted = 0
    with db.transaction() as conn:
        for item in CURATED_BANK_ITEMS:
            exists = conn.execute(
                """
                SELECT id FROM interview_question_bank
                WHERE question_key = ? AND version_number = ?;
                """,
                (item["question_key"], int(item["version_number"])),
            ).fetchone()
            if exists is not None:
                continue
            conn.execute(
                """
                INSERT INTO interview_question_bank (
                    question_key, version_number, category, topic, canonical_skill_key,
                    difficulty, question_type, expected_answer_format,
                    question_text, constraints_text, key_concepts_json, common_mistakes_json,
                    ideal_answer_payload_json, provenance, skill_tags_json, is_active,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'curated_seed', ?, 1, ?, ?);
                """,
                (
                    item["question_key"],
                    int(item["version_number"]),
                    item["category"],
                    item["topic"],
                    item.get("canonical_skill_key"),
                    item["difficulty"],
                    item["question_type"],
                    item["expected_answer_format"],
                    item["question_text"],
                    item.get("constraints_text"),
                    json.dumps(item.get("key_concepts", []), ensure_ascii=False),
                    json.dumps(item.get("common_mistakes", []), ensure_ascii=False),
                    json.dumps(item.get("ideal_answer_payload", {}), ensure_ascii=False),
                    json.dumps(item.get("skill_tags", []), ensure_ascii=False),
                    now,
                    now,
                ),
            )
            inserted += 1
    return inserted
