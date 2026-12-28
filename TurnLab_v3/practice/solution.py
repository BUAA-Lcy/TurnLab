"""Reference answers and invariants. Compare after completing a timed attempt."""

import heapq
from collections.abc import Iterable


def latest_evidence(rows: Iterable[tuple[str, int, str]]) -> dict[str, tuple[int, str]]:
    current = {}
    conflicts = set()
    for tool, version, text in rows:
        # A newer version clears any disagreement about an older version.
        previous = current.get(tool)
        if previous is None or version > previous[0]:
            current[tool] = (version, text)
            conflicts.discard(tool)
        elif version == previous[0] and text != previous[1]:
            conflicts.add(tool)
    if conflicts:
        raise ValueError("conflicting evidence at the latest version")
    return current


def busy_ms(spans: Iterable[tuple[int, int]]) -> int:
    # 'right' is the furthest endpoint of all previously processed intervals.
    right = total = 0
    for start, end in sorted(spans):
        if start < 0 or end < start:
            raise ValueError("invalid interval")
        total += max(0, end - max(start, right))
        right = max(right, end)
    return total


def dispatch(durations: list[int], slots: int) -> list[tuple[int, int, int]]:
    if slots <= 0:
        raise ValueError("slots must be positive")
    # With n jobs, slots numbered n and above can never be chosen.
    heap = [(0, i) for i in range(min(slots, len(durations)))]
    heapq.heapify(heap)
    plan = []
    for length in durations:
        if length < 0:
            raise ValueError("negative duration")
        start, slot = heap[0]
        end = start + length
        heapq.heapreplace(heap, (end, slot))
        plan.append((slot, start, end))
    return plan
