"""完成、发现与归还。横轴为从 0 起算的整数时刻，每格长 1。

X、Y 读取同一张页，Z 不使用这张页。三者同时开始。归还后 C 立即
取得该页并连续写 c 格。模型忽略记录事件、查询和归还本身的用时。
"""
import argparse
import json


def schedule(x=8, y=3, z=12, c=2, period=3, phase=0):
    """依次列出四种方法的归还时刻、C 写完时刻、全部结束时刻和查询时刻。"""
    for name, value in (("x", x), ("y", y), ("z", z), ("c", c), ("period", period)):
        if type(value) is not int or not 1 <= value <= 16:
            raise ValueError(f"{name} 应为 1 到 16 的整数")
    if type(phase) is not int or not 0 <= phase < period:
        raise ValueError("phase 应为大于等于 0 且小于 period 的整数")

    # 同刻度先完工再查询。设最后一次读取在 r 完成，等 d 格后首次查到，
    # 则 r + d 与 phase 除以 period 的余数相同。取最小非负解，
    # 恰好赶上时 d = 0，刚错过一格时 d = period - 1。
    r = max(x, y)
    delay = (phase - r) % period
    found = r + delay

    def row(release, checks=()):
        reuse = release + c
        # 到 C 写完时，两次读取必然都已结束，只有 Z 还可能未完成。
        return dict(release=release, reuse=reuse, drain=max(reuse, z), checks=list(checks))

    return {
        "all": row(max(r, z)),
        "direct": row(r),  # 分别等待 X 和 Y
        "join": row(r),    # 两次读取汇合后只等待一个事件
        "poll": row(found, range(phase, found + 1, period)),
    }


def _step(method, x, y, z, c, period, phase):
    """独立复核。逐格推进时钟，不用取余或求最大值计算归还时刻。"""
    t = 0
    next_check = phase
    checks = []
    while True:
        ready = t >= x and t >= y
        if method == "poll":
            if t == next_check:
                checks.append(t)
                next_check += period
                if ready:
                    break
        elif ready and (method != "all" or t >= z):
            break
        t += 1
    release = t
    for _ in range(c):
        t += 1
    reuse = t
    while t < z:
        t += 1
    return dict(release=release, reuse=reuse, drain=t, checks=checks)


def verify():
    """遍历读取完成时刻、周期及全部合法相位，返回核对过的参数组数。"""
    count = 0
    for r in range(1, 17):
        for period in range(1, 17):
            for phase in range(period):
                for times in ((r, 1, 1, r), (1, r, 16, 1), (r, r, 12, 2)):
                    args = (*times, period, phase)
                    rows = schedule(*args)
                    for method in ("all", "direct", "join", "poll"):
                        if rows[method] != _step(method, *args):
                            raise ValueError(f"{args} 的 {method} 与逐格计算结果不符")
                    if not 0 <= rows["poll"]["release"] - r < period:
                        raise ValueError(f"{args} 的查询延迟超出界限")
                    count += 1
    return count


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true", help="用逐格计算复核公式")
    mode.add_argument("--json", action="store_true", help="输出四种方法的 JSON 记录")
    for name in ("x", "y", "z", "c", "period", "phase"):
        parser.add_argument("--" + name, type=int, default=argparse.SUPPRESS)
    options = vars(parser.parse_args(argv))
    as_json = options.pop("json")
    if options.pop("verify"):
        if options:
            parser.error("逐格复核和单组试算请分别运行")
        print(f"已逐格核对 {verify()} 组参数，每组 4 种方法。")
        return
    try:
        rows = schedule(**options)
    except ValueError as exc:
        parser.error(str(exc))
    if as_json:
        print(json.dumps(rows))
        return
    print("方法\t归还\tC 写完\t结束\t查询时刻")
    for method, row in rows.items():
        checks = "、".join(map(str, row["checks"])) or "—"
        print(method, row["release"], row["reuse"], row["drain"], checks, sep="\t")
    direct, poll = rows["direct"], rows["poll"]
    delay = poll["release"] - direct["release"]
    extra = poll["drain"] - direct["drain"]
    if delay:
        effect = f"结束时刻推迟 {extra} 格" if extra else "结束时刻不变"
        print(f"与分别等待相比，轮询晚 {delay} 格归还，全部任务的{effect}。")
    else:
        print("最后一次读取恰逢查询。轮询与分别等待在同一时刻归还。")


if __name__ == "__main__":
    main()
