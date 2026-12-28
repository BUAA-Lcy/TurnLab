"""单位置 GQA 判题。独立标量计算只访问可见位置，同时检验等价变换。"""
import argparse
import math

import numpy as np

from turnlab.axes import INPUTS


HINTS = (
    "给每个键值头分配 G 个连续编号的查询头。先把 Q 的头轴拆成两个轴，观察哪一轴应与 K 的首轴对齐。",
    "每个分数来自两个长度为 D 的向量。把 K 的最后两轴分别标为位置和分量，检查矩阵乘法在哪一轴上求和。",
    "先单独处理无效查询。对其余查询，按可见性排除无效位置，在位置轴上减去最大值，再取指数并归一化。",
)
TOL = 2e-5


def book_case():
    u, k, v = (np.array(INPUTS[key], dtype=np.float32) for key in ("u", "k", "v"))
    return u * np.float32(2 * math.log(2)), k, v, np.ones(4, dtype=bool), 2


def reference(q, k, v, valid, pos):
    """逐头、逐位置、逐分量作 FP64 计算，不调用矩阵乘法或学生函数。"""
    out = np.zeros(q.shape, dtype=np.float64)
    if not valid[pos]:
        return out
    group, dim = len(q) // len(k), q.shape[1]
    visible = [t for t in range(int(pos) + 1) if valid[t]]
    for h, query in enumerate(q):
        head = h // group
        scores = [math.fsum(float(query[d]) * float(k[head, t, d]) for d in range(dim))
                  / math.sqrt(dim) for t in visible]
        peak = max(scores)
        weights = [math.exp(x - peak) for x in scores]
        total = math.fsum(weights)
        for d in range(dim):
            out[h, d] = math.fsum(w * float(v[head, t, d])
                                   for t, w in zip(visible, weights)) / total
    return out


def fixed():
    q, k, v, mask, pos = book_case()
    yield "第 6.2 节方阵", (q, k, v, mask, pos)
    yield "键中间有空位", (q, k, v, np.array([1, 0, 1, 1], bool), pos)
    yield "查询无效而前面仍有有效键", (q, k, v, np.array([1, 1, 0, 1], bool), pos)
    yield "全部遮挡", (q, k, v, ~mask, 3)
    yield "仅首位置可见", (q, k, v, mask, 0)
    yield "末位置也可见", (q, k, v, mask, np.int64(3))
    yield "单头、单位置、单分量", (q[:1, :1], k[:1, :1, :1], v[:1, :1, :1], mask[:1], 0)
    yield "各头独立", (q[:2], k, v, mask, pos)
    yield "所有查询头共享一组键值", (q, k[:1], v[:1], mask, pos)
    yield "非连续存储", (q[:, ::-1], k[:, :, ::-1], v[:, :, ::-1], mask[::-1], pos)
    yield "半精度大分数", ((q * 256).astype("f2"), (k * 256).astype("f2"), v, mask, pos)
    # Hq、Hkv、T、D 互不相同。令 V 在组内取常量，隔离头映射错误。
    a = np.arange(18, dtype=np.float32).reshape(6, 3) / 8
    b = np.arange(30, dtype=np.float32).reshape(2, 5, 3) / 10
    c = np.sin(b)
    legal = np.array([1, 0, 1, 1, 0], bool)
    yield "矩形键矩阵与不同轴长", (a, b, c, legal, 3)
    yield "连续分组与按余数分组", (a, b, np.where(b < 1.5, 2., -3.).astype("f4"), legal, 3)
    yield "等分数时只平均有效值", (a * 0, b, c, legal, 3)


def invalid():
    q, k, v, mask, pos = book_case()
    for name, i, x in (
        ("非数组", 0, q.tolist()), ("Q 秩", 0, q[0]), ("K 秩", 1, k[0]),
        ("V 长度", 2, v[:, :-1]), ("头维度", 0, q[:, :-1]), ("不能等分", 0, q[:3]),
        ("零查询头", 0, q[:0]), ("二维掩码", 3, mask[None]), ("掩码长度", 3, mask[:-1]),
        ("整数掩码", 3, mask.astype(int)), ("整数 Q", 0, q.astype(int)),
        ("FP64 键", 1, k.astype("f8")), ("非有限值", 2, np.full_like(v, np.nan)),
        ("负位置", 4, -1), ("位置越界", 4, 4), ("布尔位置", 4, True),
        ("NumPy 布尔位置", 4, np.bool_(False)), ("浮点位置", 4, 1.0),
    ):
        args = [q, k, v, mask, pos]
        args[i] = x
        yield name, args
    yield "零键值头", (q, k[:0], v[:0], mask, pos)
    yield "零长度", (q, k[:, :0], v[:, :0], mask[:0], pos)
    yield "零头维度", (q[:, :0], k[:, :, :0], v[:, :, :0], mask, pos)


def random_case(seed):
    rng = np.random.default_rng(seed)
    heads, group, length, dim = rng.integers(1, [5, 5, 14, 12])
    pos = int(rng.integers(length))
    valid = rng.random(length) < .75
    def tensor(shape):
        return rng.normal(size=shape).astype(rng.choice(["f2", "f4"]))
    return (tensor((heads * group, dim)), tensor((heads, length, dim)),
            tensor((heads, length, dim)), valid, pos)


def checked(fn, args):
    before = [(x, x.copy()) for x in args if isinstance(x, np.ndarray)]
    try:
        with np.errstate(invalid="raise", divide="raise", over="raise", under="ignore"):
            result = fn(*args)
    finally:
        for x, old in before:
            if x.dtype != old.dtype or not np.array_equal(x, old, equal_nan=True):
                raise AssertionError("不得修改输入")
    if not isinstance(result, np.ndarray) or result.dtype != np.float32:
        raise AssertionError("须返回 NumPy FP32 数组")
    if result.shape != args[0].shape or not np.isfinite(result).all():
        raise AssertionError("形状应与 Q 相同，输出须全部有限")
    if not args[3][args[4]] and np.any(result != 0):
        raise AssertionError("无效查询应精确返回零")
    return result


def compare(actual, expected):
    bad = ~np.isclose(actual, expected, atol=TOL, rtol=TOL)
    if bad.any():
        h, d = np.argwhere(bad)[0]
        raise AssertionError(f"查询头 {h}，分量 {d}，得到 {actual[h,d]:.8g}，期望 {expected[h,d]:.8g}")


def relations(fn):
    q, k, v, valid, pos = book_case()
    valid[1] = False
    baseline = checked(fn, (q, k, v, valid, pos))
    # 同时改变中间空位和未来位置的数据。
    other_k, other_v = k.copy(), v.copy()
    other_k[:, [1, 3]] = 300
    other_v[:, [1, 3]] = -50
    yield "遮挡位置扰动", (q, other_k, other_v, valid, pos), baseline
    order = [2, 1, 0, 3]
    yield "可见键值成对交换", (q, k[:, order], v[:, order], valid, pos), baseline
    yield "键向量平移", (q, k + np.arange(4, dtype="f4"), v, valid, pos), baseline
    yield "值向量平移", (q, k, v + 3, valid, pos), baseline + 3
    order = [1, 0, 3, 2]
    yield "组内交换查询头", (q[order], k, v, valid, pos), baseline[order]
    order = [2, 3, 0, 1]
    yield "交换整组查询和键值", (q[order], k[::-1], v[::-1], valid, pos), baseline[order]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", action="store_true")
    parser.add_argument("--hint", type=int, nargs="?", const=1, choices=(1, 2, 3))
    parser.add_argument("--seed", type=int, default=6201)
    parser.add_argument("--trials", type=int, default=500)
    args = parser.parse_args()
    if args.hint:
        print(HINTS[args.hint - 1])
        return 0
    if args.seed < 0 or args.trials < 0:
        parser.error("种子和试验次数须为非负整数")
    if args.solution:
        from .axes_solution import grouped
    else:
        from .axes_starter import grouped
    label = "第 6.2 节方阵"
    try:
        for i, (label, inputs) in enumerate(fixed(), 1):
            expected = reference(*inputs)
            actual = checked(grouped, inputs)
            if i == 1:
                q, k, v, valid, pos = inputs
                wrong = reference(q, k.swapaxes(1, 2), v, valid, pos)
                print("方阵对照，头 0 的前两个分量")
                for name, result in (("qKᵀ", expected), ("误用 qK", wrong), ("本次", actual)):
                    print(f"  {name}　({result[0,0]:.6g}, {result[0,1]:.6g})")
            compare(actual, expected)
        print(f"固定算例　{i} 组通过")
        for i, (label, inputs) in enumerate(invalid(), 1):
            try:
                checked(grouped, inputs)
            except ValueError:
                continue
            raise AssertionError("应抛出 ValueError")
        print(f"非法输入　{i} 组通过")
        for i, (label, inputs, expected) in enumerate(relations(grouped), 1):
            compare(checked(grouped, inputs), expected)
        print(f"变形检验　{i} 组通过")
        for seed in range(args.seed, args.seed + args.trials):
            label = f"随机样本，可用 --seed {seed} --trials 1 复现"
            inputs = random_case(seed)
            compare(checked(grouped, inputs), reference(*inputs))
        print(f"FP64 随机对照　{args.trials} 组通过")
    except NotImplementedError:
        print("请先在 practice/axes_starter.py 作答。可用 --hint 查看提示。")
        return 1
    except Exception as exc:
        print(f"未通过「{label}」　{type(exc).__name__}　{exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
