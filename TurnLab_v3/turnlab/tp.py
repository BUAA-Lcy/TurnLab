"""两进程张量并行的整数演算和通信量估算。只使用标准库，不启动设备。"""
import argparse


def _mul(a, b):
    return [[sum(x * y for x, y in zip(row, col, strict=True)) for col in zip(*b, strict=True)]
            for row in a]


def _add_bias(a, bias):
    return [[x + b for x, b in zip(row, bias, strict=True)] for row in a]


def _relu(a):
    return [[max(0, x) for x in row] for row in a]


def _reduce(a, b):
    return [[x + y for x, y in zip(left, right, strict=True)]
            for left, right in zip(a, b, strict=True)]


def example(bias=-21):
    """只改变第一层第 0 列的偏置。所有结果均可直接写入 JSON。"""
    if type(bias) is not int or not -30 <= bias <= 0:
        raise ValueError("偏置须为 −30 至 0 之间的整数")
    x = [[2, 5, 7], [3, 6, 8]]
    w, b1 = [[1, 2], [0, -1], [3, 1]], [bias, -7]
    u, b2 = [[1, -2], [3, 4]], [2, -1]
    z = _add_bias(_mul(x, w), b1)
    h = _relu(z)
    y = _add_bias(_mul(h, u), b2)

    # 进程 r 只持有 W 的第 r 列。两列在本地分别完成激活。
    local_z = [_add_bias(_mul(x, [[row[r]] for row in w]), [b1[r]]) for r in range(2)]
    left, right = map(_relu, local_z)
    gathered = [a + b for a, b in zip(left, right, strict=True)]
    gather_y = _add_bias(_mul(gathered, u), b2)

    # 利用矩阵乘法的分配律，两个外积的对应元素相加。
    parts = [_mul(left, [u[0]]), _mul(right, [u[1]])]
    reduce_y = _add_bias(_reduce(*parts), b2)
    if gathered != h or gather_y != y or reduce_y != y:
        raise AssertionError("分片结果与整矩阵计算不一致")

    double_bias = _reduce(*[_add_bias(p, b2) for p in parts])
    late_parts = [_relu(_mul(local_z[r], [u[r]])) for r in range(2)]
    late_relu = _add_bias(_reduce(*late_parts), b2)
    # 错例按进程次序展平，再每两个数排成一行。
    buf = [row[0] for row in left + right]
    flat = _add_bias(_mul([buf[:2], buf[2:]], u), b2)
    return dict(x=x, w=w, b1=b1, u=u, b2=b2, z=z, h=h, parts=parts, y=y,
                double_bias=double_bias, late_relu=late_relu, flat=flat)


def _check_mode(mode):
    if mode not in ("gather", "reduce"):
        raise ValueError("合并方式须为 gather 或 reduce")


def sent_bytes(mode, rows, hidden, width):
    """两进程各发送一次对方所需的 FP32 数据。只计一个进程的发送量。"""
    _check_mode(mode)
    if any(type(d) is not int or d <= 0 for d in (rows, hidden, width)) or hidden % 2:
        raise ValueError("行数、中间宽度和输出宽度须为正整数，中间宽度须为偶数")
    columns = hidden // 2 if mode == "gather" else width
    return rows * columns * 4


def parameter_count(mode):
    """每进程驻留的模型参数元素数。尺寸对应 checkpoint.SHAPES，无偏置。"""
    _check_mode(mode)
    vocab, width, kv, hidden, layers = 64, 32, 2 * 8, 64, 2
    replicated = vocab * width + width * vocab
    qkv_up = width * (width + kv + kv + hidden)
    wo_down = (width + hidden) * width
    per_layer = qkv_up // 2 + (wo_down if mode == "gather" else wo_down // 2)
    return replicated + layers * per_layer


def verify():
    """用展开后的标量公式和手算常数复核两条计算路径。"""
    for bias in range(-30, 1):
        a, b = max(0, 23 + bias), max(0, 27 + bias)
        expected = [[a + 2, -2 * a - 1], [b + 5, 3 - 2 * b]]
        e = example(bias)
        if e["h"] != [[a, 0], [b, 1]] or e["y"] != expected:
            raise AssertionError(f"偏置 {bias} 的计算与手算不符")
    # 32 个请求，每个请求预填充 5 行、两次解码各 1 行。每层合并两次。
    for mode, params, sent in (("gather", 14336, 86016), ("reduce", 11264, 114688)):
        total = sum(sent_bytes(mode, 32 * step, hidden, 32)
                    for step in (5, 1, 1) for _ in range(2) for hidden in (32, 64))
        if parameter_count(mode) != params or total != sent:
            raise AssertionError(f"{mode} 的参数量或发送量与手算不符")
        print(f"{mode}　每进程 {params:,} 个参数元素，三步共发送 {sent:,} B")
    print("31 组偏置下，整矩阵计算、按列拼接和按位求和均与手算公式一致。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bias", type=int, default=-21, help="第一层第 0 列的偏置，范围 −30 至 0")
    parser.add_argument("--verify", action="store_true", help="复核所有偏置、参数量和发送量")
    args = parser.parse_args()
    if not -30 <= args.bias <= 0:
        parser.error("偏置须为 −30 至 0 之间的整数")
    if args.verify:
        verify()
        return
    e = example(args.bias)
    for title, key in (("X", "x"), ("W", "w"), ("b₁", "b1"), ("U", "u"), ("b₂", "b2"),
                       ("Z = XW + b₁", "z"), ("H = ReLU(Z)", "h"),
                       ("两个进程的部分积", "parts"), ("Y = HU + b₂ = 两个部分积之和 + b₂", "y"),
                       ("错例一　各部分积都加 b₂", "double_bias"),
                       ("错例二　将激活移至各部分积之后", "late_relu"),
                       ("错例三　按进程顺序展平后重排", "flat")):
        print(f"{title}　{e[key]}")


if __name__ == "__main__":
    main()
