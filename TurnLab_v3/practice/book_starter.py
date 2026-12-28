"""自学书 §24.2 业务三选二的作答区。第 11 课的工程三题另见 starter.py。

限时 40 分钟。2 分钟选两题，各写 16 分钟，最后 6 分钟验收、讲复杂度。
在工程根目录运行 python -m practice.book_check --task A，B、C 同理。
卡住时追加 --hint 1 或 --hint 2。先独立作答，再追加 --solution 核对参考解。
"""


def audit(target, pages, drawn):
    """A　目标 ID、分批取回的 ID 和展示 ID。按顺序返回四个集合和覆盖率。

    目标未取回、目标已取回未展示、展示但非目标、取回超过一次的全部 ID。
    覆盖率 = 已展示的不同目标数 / 不同目标数。目标为空时返回 None。
    """
    raise NotImplementedError


def accept(bids, version, now):
    """B　每条是 (车, 网格, 版本, 最晚时刻, 收益)，返回按接纳顺序排列的原下标。

    只看版本相同、尚未过期（含最晚时刻）、收益为正的候选。
    按收益降序贪心，同分保持输入顺序，每辆车、每个网格各至多一次。
    """
    raise NotImplementedError


def replay(events, times):
    """C　按原顺序给每个打分时刻返回最新可见值，无候选时为 None。

    记录为 (发生时刻, 入库时刻, 值)，两种时刻均不晚于打分时刻才可见。
    依次取发生更晚、入库更晚、原下标更大的记录。输入可以乱序，打分可重复。
    """
    raise NotImplementedError
