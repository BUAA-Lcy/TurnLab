"""第 17 课参考解。这里只生成计划，由真正的分配器负责占页和提交。"""


def _natural(x):
    return type(x) is int and x >= 0


def plan_append(length: int, page: int, table: list[int], refs: list[int],
                append: int) -> tuple[list[int], tuple[int, int, int] | None,
                                      list[tuple[int, int, int]]]:
    """Compute a copy-on-write plan on one immutable snapshot of a page pool."""
    if (not all(map(_natural, (length, page, append))) or not page
            or type(table) is not list or type(refs) is not list):
        raise ValueError("expected counts, a positive page size and two lists")
    if (len(table) != (length + page - 1) // page
            or not all(map(_natural, refs))
            or any(not _natural(p) or p >= len(refs) or refs[p] == 0 for p in table)
            or len(set(table)) != len(table)):
        raise ValueError("invalid page table or reference counts")

    offset = length % page
    shared_tail = bool(append and offset and refs[table[-1]] > 1)
    extra = (length + append + page - 1) // page - len(table)
    if extra + int(shared_tail) > refs.count(0):
        raise MemoryError("not enough free pages for both copying and growth")

    free = (p for p, count in enumerate(refs) if not count)
    pages = table.copy()
    copy = None
    if shared_tail:
        dest = next(free)
        copy = (pages[-1], dest, offset)
        pages[-1] = dest

    writes = []
    while append:
        if not offset:
            pages.append(next(free))
        count = min(append, page - offset)
        writes.append((pages[-1], offset, count))
        append -= count
        offset = 0  # Either this page filled up, or the loop is over.
    return pages, copy, writes
