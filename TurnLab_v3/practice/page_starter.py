"""第 17 课 · 共享尾页的写时复制。只需修改本文件。

python -m practice.page_check --trials 0
python -m practice.page_check --hint 1
python -m practice.page_check
"""


def plan_append(length: int, page: int, table: list[int], refs: list[int],
                append: int) -> tuple[list[int], tuple[int, int, int] | None,
                                      list[tuple[int, int, int]]]:
    """对单个请求规划追加写入。禁止修改输入，不必分配实际张量。

    length 是已有词元数，append 是追加数，page 是每页槽数。
    table 按逻辑顺序列出物理页号，长度恰为已有页数，不能重复。
    refs[p] 是页 p 的引用计数，0 为空闲。table 只能指向有效的已占用页。
    所有数均为非负 Python int，不接受 bool，page 必须大于 0。
    table 与 refs 均为 list。输入非法抛 ValueError，优先于容量检查。

    返回 (新页表, 复制操作或 None, 写段列表)，具体示例见下。
    共享未满尾页首次写入前，先复制其有效前缀到空闲页，并替换对应映射。
    满页不复制，私有尾页可原位续写，追加 0 时不做复制或写入。
    每次选编号最小的空闲页，复制优先。空间不足抛 MemoryError。
    写段为 (物理页号, 起始槽, 新词元数)，按追加次序，每页至多一段。

    plan_append(6, 4, [3, 1], [0, 2, 0, 1], 3)
    应返回 ([3, 0, 2], (1, 0, 2), [(0, 2, 2), (2, 0, 1)])。
    目标复杂度与页数相关，不展开每个词元。
    """
    raise NotImplementedError("先处理私有尾页，再考虑共享与容量不足")
