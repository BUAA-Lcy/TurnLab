"""第 6.4 节的有理数演算。四个查询相同，因果边界逐行移动。

python -m turnlab.tiles --prefix 2 --rows 2 --cols 2 --reverse
只保存一组短例题的精确过程。通用浮点实现见 prefill.py。
"""
import argparse
from fractions import Fraction
import json

from .axes import INPUTS, calculate

U = INPUTS["u"][0]
POWERS = tuple(sum(a*b for a, b in zip(U, key, strict=True)) for key in INPUTS["k"][0])
VALUES = tuple(v[0] for v in INPUTS["v"][0])


def summary(indices):
    """m 以 ln 2 为单位，z、a 为同一基准下的两个和。None 表示尚无可见项。"""
    if not indices:
        return None
    m = max(POWERS[j] for j in indices)
    weights = [Fraction(2) ** (POWERS[j]-m) for j in indices]
    return (m, sum(weights), sum(w * VALUES[j] for w, j in zip(weights, indices, strict=True)))


def merge(left, right):
    """返回两个换算因子和合并结果。空块没有基准，直接沿用另一块。"""
    if left is None or right is None:
        return (1 if left else None, 1 if right else None, left or right)
    m = max(left[0], right[0])
    alpha, beta = (Fraction(2) ** (s[0]-m) for s in (left, right))
    return alpha, beta, (m, alpha*left[1]+beta*right[1], alpha*left[2]+beta*right[2])


def trace(through, cols, reverse):
    """One row, including empty cells in tiles visited on behalf of another row."""
    state = None
    result = []
    for j0 in sorted(range(0, 4, cols), reverse=reverse):
        indices = tuple(range(j0, min(j0 + cols, through + 1)))
        block = summary(indices)
        alpha, beta, combined = merge(state, block)
        result.append(dict(j0=j0, indices=indices, before=state, block=block, alpha=alpha,
                           beta=beta, after=combined, y=combined[2]/combined[1] if combined else None))
        state = combined
    if result[-1]['y'] != calculate(0, through)['out'][0]:
        raise AssertionError("分块结果与第 6.2 节按整行计算的结果不符")
    return result


def schedule(prefix=0, rows=2, cols=2, reverse=False, wrong=False):
    """Enumerate even skipped rectangles, with local query and absolute key indices."""
    if (type(prefix) is not int or not 0 <= prefix <= 3
            or any(type(x) is not int or not 1 <= x <= 4 for x in (rows, cols))):
        raise ValueError("前缀须为 0 至 3，行、列块长须为 1 至 4")
    if type(reverse) is not bool or type(wrong) is not bool:
        raise ValueError("遍历方向及错例开关须为布尔值")
    length = 4 - prefix
    offset = 0 if wrong else prefix
    blocks = []
    for i0 in range(0, length, rows):
        i1 = min(i0+rows, length)
        for j0 in sorted(range(0, 4, cols), reverse=reverse):
            j1 = min(j0+cols, 4)
            valid = sum(j <= i+offset for i in range(i0, i1) for j in range(j0, j1))
            blocks.append(dict(i0=i0, i1=i1, j0=j0, j1=j1, valid=valid,
                               computed=(j1-j0)*(i1-i0) if valid else 0))
    outputs = [trace(i+offset, cols, reverse)[-1]['y'] for i in range(length)]
    return dict(blocks=blocks, pairs=sum(b['valid'] for b in blocks),
                computed=sum(b['computed'] for b in blocks), output=outputs)


def scale(length, side):
    """Full causal prefill, square blocks, no tail padding, one head.

    Count *scores only*. Simultaneously live Q/K/V, accumulators, workspace,
    batch and head counts are separate. This does not measure memory traffic.
    """
    if any(type(n) is not int or n <= 0 for n in (length, side)):
        raise ValueError('序列长度和块边长须为正整数')
    full, tail = divmod(length, side)
    n = full + int(tail > 0)
    diagonal = full * side**2 + tail**2
    # Off-diagonal rectangles occur in symmetric pairs. One in each pair
    # is skipped, while every diagonal rectangle is fully computed.
    return dict(length=length, side=side, dense=length**2, pairs=length*(length+1)//2,
                computed=(length**2 + diagonal)//2, visited=n*(n+1)//2,
                max_tile=min(length, side)**2)


def material():
    rows = {f"{t}-{c}-{int(rev)}": trace(t, c, rev)
            for t in range(4) for c in range(1, 5) for rev in (False, True)}
    sizes = [scale(n, side) for n in (4, 512, 513, 8192) for side in (2, 16, 64, 128)]
    return json.loads(json.dumps(dict(powers=POWERS, values=VALUES, traces=rows, sizes=sizes),
                                 default=str))


def main():
    ap = argparse.ArgumentParser(description=__doc__, argument_default=argparse.SUPPRESS)
    ap.add_argument('--scale', type=int, nargs=2, metavar=('N', 'B'), help='完整预填充的序列长度和方块边长')
    ap.add_argument('--prefix', type=int, choices=range(4))
    for key in ('rows', 'cols'):
        ap.add_argument('--'+key, type=int, choices=range(1, 5))
    ap.add_argument('--reverse', action='store_true', help='按列块倒序')
    ap.add_argument('--wrong', action='store_true', help='故意漏加前缀长度，观察错例')
    ap.add_argument('--json', action='store_true')
    options = vars(ap.parse_args())
    as_json = options.pop('json', False)
    if 'scale' in options:
        if len(options) > 1:
            ap.error('--scale 只与 --json 同用，四行例题的参数请另行指定')
        try:
            data = scale(*options['scale'])
        except ValueError as exc:
            ap.error(str(exc))
        if as_json:
            print(json.dumps(data))
        else:
            print(f"单头完整 {data['dense']} 格，访问 {data['visited']} 个矩形，"
                  f"求出 {data['computed']} 个分数，有效 {data['pairs']} 格。")
            for name, width in [('FP16', 2), ('FP32', 4)]:
                print(name, '整表', width*data['dense'], 'B，最大单块', width*data['max_tile'], 'B。')
            print("仅统计分数，不含输入、累加量及其他开销。未测设备显存。")
        return
    settings = dict(prefix=0, rows=2, cols=2, reverse=False, wrong=False) | options
    args = argparse.Namespace(**settings)
    result = schedule(**settings)
    through = range(0 if args.wrong else args.prefix, 4 - args.prefix if args.wrong else 4)
    steps = [trace(t, args.cols, args.reverse) for t in through]
    if as_json:
        print(json.dumps(dict(**settings, **result, traces=steps), default=str, ensure_ascii=False))
        return
    print('错例　j ≤ i' if args.wrong else '按原序列位置　j ≤ P + i')
    print('行、列区间左闭右开。m 以 ln 2 为单位。三元组为 (m, z, a)。')
    for b in result['blocks']:
        print(f"行 [{b['i0']},{b['i1']})　列 [{b['j0']},{b['j1']})　"
              f"有效 {b['valid']}　计算 {b['computed']}" + ('' if b['valid'] else '　跳过'))
        if not b['valid']:
            continue
        for i in range(b['i0'], b['i1']):
            step = next(x for x in steps[i] if x['j0']==b['j0'])
            combined = step['after']
            out = '(' + ', '.join(map(str, combined)) + ')' if combined else '空'
            print(f"  原位置 {args.prefix+i}　" +
                  (f"加入 {list(step['indices'])}" if step['indices'] else "本行无新项") + f"　得到 {out}")
    print("有效", result['pairs'], "计算", result['computed'], "输出第一分量", *result['output'])


if __name__ == '__main__':
    main()
