"""现场编程　一轮能处理哪些输入（建议 15 分钟）

只修改本文件。用 python -m practice.batch_check 检验。
追加 --hint 1、--hint 2 或 --hint 3 查看提示，追加 --solution 检验参考解。
"""


def plan(active: list[tuple[str, str, int]], budget: int, chunk: int,
         mode: str) -> list[tuple[str, int]]:
    """按执行次序返回本轮的 (请求名, 处理位置数) 列表，不修改输入。

    active 是当前可以运行的请求列表，列表顺序即排队次序。每项为三元组
    (name, phase, remaining)，依次表示名称、阶段和该阶段尚待处理的位置数。

    1. 本轮总共可处理 budget 个输入位置。先处理阶段等于 mode 的请求，再
       处理另一阶段。各组内保持排队次序。每个请求在本轮至多执行一次。
    2. 解码阶段 "decode" 每次只能处理 1 个位置。预填充阶段 "prefill"
       每次至多处理 chunk 个位置。轮到的请求在剩余预算和自身剩余量的
       限制内尽量多取。预算用完即止。不得填入处理数为零的条目。
    3. 所有请求均已考虑后，即使还有预算也结束本轮。空列表返回 []。
       本题只安排一轮，不改变阶段，不考虑页池容量或执行时间。

    name 是非空且不全为空白的字符串，各名称互异。phase 和 mode 都只能为
    "decode" 或 "prefill"。remaining、budget 和 chunk 均为正整数，不接受
    bool。请检查完整输入，即使错误位于本轮无法执行的队尾，也要抛出 ValueError。

    例　设 active = [("甲", "prefill", 5), ("乙", "decode", 3),
                    ("丙", "prefill", 2), ("丁", "decode", 1)]。
    plan(active, 6, 3, "decode") 返回 [("乙", 1), ("丁", 1), ("甲", 3), ("丙", 1)]。
    plan(active, 6, 3, "prefill") 返回 [("甲", 3), ("丙", 2), ("乙", 1)]。
    试使运算次数与请求数成正比，不逐个枚举输入位置。

    口试　若每轮都有足够多的解码请求耗尽预算，一直采用解码优先有何后果？
    """
    raise NotImplementedError
