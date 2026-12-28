"""仅修改这个文件即可。题意、样例与评分见 course/11.md。"""

from collections.abc import Iterable


def latest_evidence(rows: Iterable[tuple[str, int, str]]) -> dict[str, tuple[int, str]]:
    """每种工具保留最大版本与文本。最终最大版本有矛盾记录时抛出 ValueError。

    示例：latest_evidence([("q", 2, "b"), ("q", 1, "a")]) == {"q": (2, "b")}
    """
    raise NotImplementedError("请完成第一题")


def busy_ms(spans: Iterable[tuple[int, int]]) -> int:
    """求非负整数端点的半开区间并集长度。负端点或起点大于终点时抛出 ValueError。

    示例：busy_ms([(0, 12), (10, 25), (30, 32)]) == 27
    """
    raise NotImplementedError("请完成第二题")


def dispatch(durations: list[int], slots: int) -> list[tuple[int, int, int]]:
    """全部作业在时刻 0 就绪，按输入顺序分配给最早空闲的执行槽。

    并列时选最小槽号，槽号从 0 开始。每条结果是 (槽号, 开始, 完成)。
    槽数不为正或任一时长为负时抛出 ValueError。

    示例：dispatch([12, 20, 28, 8], 2) ==
              [(0, 0, 12), (1, 0, 20), (0, 12, 40), (1, 20, 28)]
    """
    raise NotImplementedError("请完成第三题")
