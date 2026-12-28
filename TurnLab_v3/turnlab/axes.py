"""An exact, worked version of the masked example in the principle volume, §6.2."""
from __future__ import annotations

from fractions import Fraction

# Q = 2 ln(2) U, D = 4. The scaled logits, in units of ln(2), are integers.
INPUTS = {
    "u": [[1, 1, 0, 0], [0, 1, 1, 0], [1, 0, 0, 1], [0, 0, 1, 1]],
    "k": [[[0, 0, 1, -1], [1, 0, 0, 1], [1, -1, 1, 0], [1, 2, -1, 1]],
          [[1, 0, 2, -1], [0, 1, 0, -1], [1, 2, 0, 0], [0, -1, 2, 0]]],
    "v": [[[2, 4, 1, -2], [5, 0, 2, 4], [8, 5, 3, 1], [100, 0, 6, 2]],
          [[1, 6, -4, 3], [4, 3, 2, 1], [6, 1, 1, 0], [12, 2, 4, 2]]],
}

MODES = ("correct", "transpose", "late", "interleave")
# (inclusive bound, optional earlier position marked invalid), including exercise 4.
MASKS = ((0, None), (1, None), (2, None), (3, None), (2, 1))


def calculate(head=0, through=2, mode="correct", *, skip=None):
    """Derive one output row with rational arithmetic, optionally making one error.

    'through' is the last allowed key index. Q stays fixed while this bound moves.
    'transpose' omits the transpose, mixing token and component indices.
    """
    if (type(head) is not int or head not in range(4)
            or type(through) is not int or through not in range(4) or mode not in MODES):
        raise ValueError("expected head and inclusive bound in 0..3 and a known mode")
    if skip is not None and (type(skip) is not int or not 0 <= skip < through):
        raise ValueError("the optional invalid key must precede the query")
    h = head % 2 if mode == "interleave" else head // 2
    u, k, v = INPUTS["u"][head], INPUTS["k"][h], INPUTS["v"][h]
    rows = list(zip(*k)) if mode == "transpose" else k
    powers = [sum(a * b for a, b in zip(u, row, strict=True)) for row in rows]
    raw = [Fraction(2) ** n for n in powers]
    visible = [e if t <= through and t != skip else Fraction(0) for t, e in enumerate(raw)]
    denom = sum(raw if mode == "late" else visible)
    weights = [e / denom for e in visible]
    nums = [sum(e * x for e, x in zip(visible, col)) for col in zip(*v)]
    return dict(kv=h, powers=powers, raw=raw, denom=denom, weights=weights,
                total=sum(weights), nums=nums, out=[n / denom for n in nums])


def material():
    """Small exact tables shared by the two offline readers. No NumPy needed."""
    import json
    grid = {name: [[calculate(i, r, name, skip=s) for r, s in MASKS] for i in range(4)]
            for name in MODES}
    return dict(INPUTS, masks=MASKS, grid=json.loads(json.dumps(grid, default=str)))


def verify():
    """Compare all worked outputs against grouped kernels with transformed inputs."""
    import numpy as np
    from turnlab.attention import PagedKV, dense, online, reference

    q = np.array(INPUTS["u"], dtype=np.float64) * (2 * np.log(2.0))
    k0, v0 = (np.array(INPUTS[k], dtype=np.float64) for k in ("k", "v"))
    checks = 0
    for name in MODES:
        for r, skip in MASKS:
            # Slice AFTER swapping axes. In the faulty formula a future key row
            # can enter the score for a visible column, even if its value cannot.
            k = k0.swapaxes(1, 2) if name == "transpose" else k0
            visible = np.array([i <= r and i != skip for i in range(4)])
            if name == "late":
                v = v0.copy()
                v[:, ~visible] = 0
            else:
                k, v = k[:, visible], v0[:, visible]
            if name == "interleave":
                k, v = (a[[0, 1, 0, 1]] for a in (k, v))
            target = np.array([calculate(i, r, name, skip=skip)["out"] for i in range(4)],
                              dtype=np.float64)
            paged = PagedKV.pack(k, v, page=2)
            for result, tolerance in [(reference(q, k, v), 1e-13), (dense(q, k, v), 2e-6),
                                      (online(q, k, v, block=2), 2e-6), (paged.decode(q), 2e-6)]:
                np.testing.assert_allclose(result, target, atol=tolerance, rtol=tolerance,
                                           err_msg=f"{name}, through={r}, skip={skip}")
                checks += target.size
    return checks


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--head", type=int, default=0, choices=range(4))
    parser.add_argument("--through", type=int, default=2, choices=range(4))
    parser.add_argument("--skip", type=int, help="mark an earlier position invalid")
    parser.add_argument("--mode", choices=MODES, default="correct")
    parser.add_argument("--verify", action="store_true", help="check the full grid against NumPy kernels")
    args = parser.parse_args()
    if args.verify:
        print(f"Verified {verify():,} component comparisons across four numerical methods.")
        return
    try:
        row = calculate(args.head, args.through, args.mode, skip=args.skip)
    except ValueError as exc:
        parser.error(str(exc))
    visible = [t for t, w in enumerate(row['weights']) if w]
    print(f"查询头 {args.head}　键值头 {row['kv']}　可见位置 {visible}　{args.mode}")
    for label, field in [("分数除以 ln 2", "powers"), ("未遮挡前的指数", "raw"),
                         ("最终采用的权重", "weights"), ("各分量的分子", "nums"), ("输出", "out")]:
        print(label, "　".join(map(str, row[field])))
    print("分母", row["denom"], "　权重和", row["total"])


if __name__ == "__main__":
    main()
