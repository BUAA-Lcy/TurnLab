"""Check the two tensor exercises against independent loops and metamorphic relations."""

import argparse
import cmath
import math

import numpy as np


def attention_reference(q, k, v, valid):
    """Enumerate legal indices first. Never score a masked key."""
    b, h, t, d = q.shape
    result = np.zeros(q.shape, dtype=np.float32)
    for batch in range(b):
        for head in range(h):
            for i in range(t):
                if not valid[batch, i]:
                    continue
                js = [j for j in range(i + 1) if valid[batch, j]]
                logits = [
                    math.fsum(float(q[batch, head, i, u]) * float(k[batch, head, j, u])
                              for u in range(d)) / math.sqrt(d) for j in js
                ]
                weights = [math.exp(z - max(logits)) for z in logits]
                for u in range(d):
                    result[batch, head, i, u] = math.fsum(
                        w * float(v[batch, head, j, u]) for j, w in zip(js, weights)
                    ) / math.fsum(weights)
    return result


def rotation_reference(x, offset, base):
    """Rotate a single complex number at a time."""
    result = np.empty(x.shape, dtype=np.float32)
    for index in np.ndindex(x.shape[:-1]):
        for i in range(0, x.shape[-1], 2):
            z = complex(*x[index][i:i + 2])
            angle = (index[-1] + offset) / base ** (i / x.shape[-1])
            v = z * cmath.exp(1j * angle)
            result[index][i:i + 2] = (v.real, v.imag)
    return result


def checked(fn, *args):
    arrays = [(arg, arg.copy()) for arg in args if isinstance(arg, np.ndarray)]
    try:
        with np.errstate(invalid="raise", divide="raise", over="raise", under="ignore"):
            output = fn(*args)
    finally:
        for arg, saved in arrays:
            np.testing.assert_array_equal(arg, saved, err_msg="修改了原输入")
    if not isinstance(output, np.ndarray) or output.dtype != np.float32:
        raise AssertionError("必须返回 NumPy FP32 数组")
    if output.shape != args[0].shape or not np.isfinite(output).all():
        raise AssertionError("输出形状有误或出现非有限数")
    return output


def invalid(fn, *args, case=""):
    try:
        checked(fn, *args)
    except ValueError:
        return
    raise AssertionError(f"{case} 应抛出 ValueError")


def exercise(target):
    rng = np.random.default_rng(618)
    q, k, v = rng.normal(size=(3, 2, 3, 5, 6)).astype(np.float32)
    mask = np.array([[True, True, True, True, False], [False, True, False, True, True]])
    mha, rope = target.masked_mha, target.rope

    def attention(a, b, c, valid):
        actual = checked(mha, a, b, c, valid)
        np.testing.assert_allclose(actual, attention_reference(a, b, c, valid),
                                   rtol=2e-5, atol=2e-5)
        if np.any(actual[~valid[:, None, :].repeat(a.shape[1], axis=1)] != 0):
            raise AssertionError("全遮挡行必须精确为零")
        return actual

    def causal():
        valid = np.ones_like(mask)
        baseline = attention(q, k, v, valid)
        k2, v2 = k.copy(), v.copy()
        k2[..., -1, :] *= -1000
        v2[..., -1, :] += 500
        changed = attention(q, k2, v2, valid)
        np.testing.assert_allclose(baseline[..., :-1, :], changed[..., :-1, :], atol=2e-5)

    def rotation(data, offset=0, base=10000.0, note=""):
        y = checked(rope, data, offset, base)
        np.testing.assert_allclose(y, rotation_reference(data, offset, base),
                                   rtol=2e-5, atol=2e-5, err_msg=note)
        return y

    def direction():
        # 两个互相垂直的单位向量，分别旋转 1 和 1/4 弧度。
        x = np.array([[[[1, 0, 0, 1]]]], dtype=np.float16)
        rotation(x, np.int64(1), np.float32(16),
                 "位置 1 的两对分量应分别逆时针转 1 和 1/4 弧度")
        rotation(q[..., :2], 2, 1, "只有一对分量时，角频率为 1")
        rotation(k, 3, 64.0)

    def concatenate():
        # 后缀既可一次读入，也可分两次各读入一个词元。
        expected = rotation_reference(q, 0, 10000)
        prefix = checked(rope, q[:, :, :3])
        for bounds in ((3, 5), (3, 4, 5)):
            parts = [prefix]
            for start, end in zip(bounds, bounds[1:]):
                parts.append(checked(rope, q[:, :, start:end], start))
            np.testing.assert_allclose(np.concatenate(parts, axis=2), expected,
                                       rtol=2e-5, atol=2e-5,
                                       err_msg=f"后缀分段边界为 {bounds}，各段需沿用原序列编号")
        rotation(q[:1], 3, note="单批次也需加上偏移量")
        rotation(k.astype(np.float16), 3, note="半精度输入也需逐对旋转")

    def relative():
        def dots(offset):
            left = checked(rope, q, offset).astype(np.float64)
            right = checked(rope, k, offset).astype(np.float64)
            return left @ right.swapaxes(-1, -2)
        np.testing.assert_allclose(dots(0), dots(391), rtol=2e-5, atol=2e-5)

    def norms():
        new = checked(rope, q, 7)
        pairs = (*q.shape[:-1], q.shape[-1] // 2, 2)
        np.testing.assert_allclose(np.linalg.norm(new.reshape(pairs), axis=-1),
                                   np.linalg.norm(q.reshape(pairs), axis=-1), atol=2e-5)

    def shapes():
        for x in (q[..., :-1], q[0], q[None], q[:0], q[:, :0], q[:, :, :0], q[..., :0]):
            invalid(rope, x, case=f"形状 {x.shape}")

    def offsets():
        for value in (-1, True, np.bool_(False), 1.0, 1.5, None):
            invalid(rope, q, value, case=f"offset={value!r}")

    def bases():
        for value in (0, -1, math.inf, math.nan, True, np.bool_(True), 1j, "16", np.array([16])):
            invalid(rope, q, 0, value, case=f"base={value!r}")

    return {
        "mha": [
            ("多批多头与混合填充", lambda: attention(q, k, v, mask)),
            ("全部遮挡", lambda: attention(q, k, v, np.zeros_like(mask))),
            ("未来词元扰动", causal),
            ("单词元", lambda: attention(q[:, :, :1], k[:, :, :1], v[:, :, :1], mask[:, :1])),
            ("等分数时按合法位置平均", lambda: attention(q * 0, k, v, mask)),
            ("半精度大幅值", lambda: attention((q * 500).astype(np.float16),
                (k * 500).astype(np.float16), v.astype(np.float16), mask)),
            ("非法形状", lambda: invalid(mha, q, k[..., :-1], v, mask)),
            ("非布尔掩码", lambda: invalid(mha, q, k, v, mask.astype(int))),
        ],
        "rope": [
            ("逐对复数基准", lambda: rotation(q)),
            ("非默认基数", direction),
            ("偏移分段一致性", concatenate),
            ("同时平移后点积不变", relative),
            ("旋转保持范数", norms),
            ("奇数维与非法形状", shapes),
            ("非法偏移", offsets),
            ("非正基数与非法类型", bases),
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--solution", action="store_true")
    p.add_argument("--task", choices=("mha", "rope"))
    args = p.parse_args()
    if args.solution:
        from . import tensor_solution as target
    else:
        from . import tensor_starter as target
    failed = 0
    for key, checks in exercise(target).items():
        if args.task and args.task != key:
            continue
        passed = 0
        for name, check in checks:
            try:
                check()
            except Exception as exc:
                print(f"  × {name}  {type(exc).__name__} {str(exc)[:300]}")
                failed += 1
            else:
                passed += 1
        print(f"{key}  {passed}/{len(checks)}")
    return int(failed > 0)


if __name__ == "__main__":
    raise SystemExit(main())
