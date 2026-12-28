"""穷举“完成、发现与归还”一节中六个量的所有合法取值。"""

from itertools import product
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "TurnLab_v3"))
from turnlab import sync_model


def check():
    values = range(1, 17)
    count = 0
    for x, y, z, c in product(values, repeat=4):
        r = max(x, y)
        gain = max(z - r, 0)
        starts = dict(direct=r, join=r, all=r + gain)
        for period in values:
            for first in range(period):
                rows = sync_model.schedule(x, y, z, c, period, first)
                # 逐次查询，独立于模型采用的余数计算。
                q = first
                while q < x or q < y:
                    q += period
                starts["poll"] = q
                if rows["poll"]["checks"] != list(range(first, q + 1, period)):
                    raise ValueError("查询次序出错", x, y, period, first, rows)
                for method, start in starts.items():
                    row = rows[method]
                    times = row["release"], row["reuse"], row["drain"]
                    if times != (start, start + c, max(start + c, z)):
                        raise ValueError("时刻不符", x, y, z, c, period, first, method, row)

                # 对照例 2。若本来就要等 Z，晚发现的头几格可以不影响结束时刻。
                direct = rows["direct"]["drain"]
                if rows["all"]["drain"] - direct != min(c, gain):
                    raise ValueError("整批节省时间不符", x, y, z, c, rows)
                spare = max(0, z - r - c)
                if rows["poll"]["drain"] - direct != max(0, q - r - spare):
                    raise ValueError("查询推迟时间不符", x, y, z, c, period, first, rows)
                count += 1
    if count != len(values) ** 4 * sum(values):
        raise ValueError("参数组合不完整")
    return count


if __name__ == "__main__":
    count = check()
    print(f"已核对 {count:,} 组参数，共 {count * 4:,} 条时间线。")
