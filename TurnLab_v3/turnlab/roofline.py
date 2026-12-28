"""屋顶线模型。P 和 B 是给定的假设，未从机器型号推断。

python -m turnlab.roofline model --work 240000000 --bytes 6000000 --peak 120 --bandwidth 1.5 --time-us 5
python -m turnlab.roofline square --n 384 --reads 1
python -m turnlab.roofline gemm --m 128 --n 17 --k 128 --block 16
python -m turnlab.roofline read runs/gemm/summary.json --method shared --peak 120 --bandwidth 1.5
"""
import argparse
from fractions import Fraction
import json
import math
from pathlib import Path
import re

from . import gemm_bench
from .gemm import count


MAX_INTEGER = 2**53 - 1  # also safe as an integer in the offline JS reader
MAX_N = 131072
MAX_RATE = 10**12
PEAK = 120
BANDWIDTH = 1.5


def _positive_int(x, label, bound=MAX_INTEGER):
    if type(x) is not int or not 1 <= x <= bound:
        raise ValueError(f'{label} 须为 1 至 {bound} 的整数')
    return x


def _decimal(x, label):
    # Never hand an unbounded exponent, numerator or denominator to Fraction.
    if type(x) is str and re.fullmatch(r'[0-9]{1,13}(?:\.[0-9]{1,9})?', x):
        value = Fraction(x)
    elif type(x) is int and 0 < x <= MAX_RATE:
        value = Fraction(x)
    elif type(x) is float and math.isfinite(x):
        value = Fraction(str(x))
    elif type(x) is Fraction and max(x.numerator.bit_length(), x.denominator.bit_length()) <= 128:
        value = x
    else:
        raise ValueError(f'{label} 须为正数。命令行请输入普通十进制数，小数不超过 9 位')
    if not Fraction(1, 10**9) <= value <= MAX_RATE:
        raise ValueError(f'{label} 须在 10⁻⁹ 至 10¹² 之间')
    return value


def model(work, traffic_bytes, peak=PEAK, bandwidth=BANDWIDTH, time_us=None):
    """Evaluate one specified traffic model. Compare exact rationals before rounding."""
    w = _positive_int(work, '运算量')
    q = _positive_int(traffic_bytes, '字节数')
    p = _decimal(peak, '计算峰值')
    b = _decimal(bandwidth, '带宽')
    intensity = Fraction(w, q)
    ridge = p / b
    # One microsecond at one TFLOP/s or TB/s corresponds to 10^6 FLOP or bytes.
    compute = w / (p * 10**6)
    memory = q / (b * 10**6)
    limit = 'ridge' if intensity == ridge else 'compute' if intensity > ridge else 'memory'
    out = dict(basis='given', work=w, bytes=q, peak=float(p), bandwidth=float(b),
               intensity=float(intensity), ridge=float(ridge), limit=limit,
               compute_us=float(compute), memory_us=float(memory), lower_us=float(max(compute, memory)),
               ceiling_tflops=float(min(p, b*intensity)), time_us=None, observed_tflops=None,
               effective_gbs=None, above=None, violations=[])
    if time_us is not None:
        t = _decimal(time_us, '用时')
        violations = [name for name, minimum in (('compute', compute), ('memory', memory)) if t < minimum]
        out.update(time_us=float(t), observed_tflops=float(w/(t*10**6)),
                   effective_gbs=float(q/(t*1000)), above=bool(violations), violations=violations)
    return out


def square(n=384, reads=1, peak=PEAK, bandwidth=BANDWIDTH, time_us=None):
    """All three matrices are FP32. Read each input reads times and write C once."""
    _positive_int(n, '方阵阶数', MAX_N)
    if type(reads) is not int or reads not in (1, 2, 4):
        raise ValueError('每个输入的读取次数只能取 1、2 或 4')
    result = model(2*n**3, 4*(2*reads+1)*n**2, peak, bandwidth, time_us)
    return dict(result, basis='fp32', n=n, reads=reads)


def gemm(m=128, n=17, k=128, block=16, peak=PEAK, bandwidth=BANDWIDTH, time_us=None):
    """Only the once scenario assumes a traffic count at the selected interface."""
    counts = count(m, n, k, block, 16)
    w, q = counts['flop'], counts['tiled']
    once = model(w, counts['once'], peak, bandwidth, time_us)
    once['basis'] = 'once'
    # A sum over block requests is not a count of bytes crossing the DRAM interface.
    tiled = dict(basis='requests', work=w, bytes=q, intensity=float(Fraction(w, q)))
    return dict(m=m, n=n, k=k, block=block, once=once, tiled=tiled)


def from_record(data, method='shared', peak=PEAK, bandwidth=BANDWIDTH, traffic_bytes=None):
    """Use the benchmark's validated per-call median. Never divide by inner twice."""
    stats = gemm_bench.statistics(data)
    if method not in data['methods']:
        raise ValueError('记录中没有指定方法。可用方法为 ' + '、'.join(data['methods']))
    m, n, k = data['m'], data['n'], data['k']
    counts = count(m, n, k)
    median_ms = stats[method]['median_ms']
    t = Fraction(str(median_ms)) * 1000
    q = counts['once'] if traffic_bytes is None else traffic_bytes
    result = model(counts['flop'], q, peak, bandwidth, t)
    return dict(result, basis='once' if traffic_bytes is None else 'provided',
                m=m, n=n, k=k, method=method, median_ms=median_ms)


def _number(text):
    # Generated binary64 samples may contain exponents and more than nine decimal places.
    if len(text) > 64 or not math.isfinite(float(text)):
        raise ValueError('记录含过长或非有限数值')
    return float(text) if any(c in text for c in '.eE') else int(text)


def read(path, method='shared', peak=PEAK, bandwidth=BANDWIDTH, traffic_bytes=None):
    with Path(path).open('rb') as f:
        raw = f.read(2**20 + 1)
    if len(raw) > 2**20:
        raise ValueError('文件超过 1 MiB，请选用本次实验生成的 summary.json')
    data = json.loads(raw, parse_float=_number, parse_int=_number, parse_constant=_number)
    return from_record(data, method, peak, bandwidth, traffic_bytes)


def describe(result):
    x = result.get('once', result)
    lines = [f"假设计算峰值 P = {x['peak']:.9g} TFLOP/s，带宽 B = {x['bandwidth']:.9g} TB/s。采用十进制单位。"]
    if 'method' in x:
        lines.append(f"方法 {x['method']}，每轮的单次平均用时取中位数，得 {x['median_ms']:.12g} ms。")
    if 'm' in result:
        lines.append(f"M = {result['m']}，N = {result['n']}，K = {result['k']}。输入为 FP16，输出为 FP32。")
    if x['basis'] == 'fp32':
        lines.append(f"三个 {x['n']} 阶方阵均为 FP32。两个输入各读 {x['reads']} 次，输出只写一次。")
    elif x['basis'] == 'once':
        lines.append('假设两个输入各读一次，输出只写一次。此处没有测量显存接口的传输量。')
    elif x['basis'] == 'provided':
        lines.append('Q 由使用者提供，应为同一次调用在带宽 B 所对应层次的读写字节总数。程序未核验计数器。')
    else:
        lines.append('W 和 Q 由题设给出。Q 与 B 应对应同一存储层次。')
    names = {'compute': '计算项', 'memory': '传输项', 'ridge': '两项相等，位于转折点'}
    lines.extend([
        f"W = {x['work']} FLOP，Q = {x['bytes']} B。算术强度 {x['intensity']:.9g} FLOP/B，转折点 {x['ridge']:.9g} FLOP/B。",
        f"计算至少需要 {x['compute_us']:.9g} μs，传输至少需要 {x['memory_us']:.9g} μs。",
        f"取两者的较大值，时间下界为 {x['lower_us']:.9g} μs。速率上界为 {x['ceiling_tflops']:.9g} TFLOP/s（{names[x['limit']]}）。"])
    if x['time_us'] is not None:
        lines.append(f"用时 {x['time_us']:.12g} μs，折合 {x['observed_tflops']:.9g} TFLOP/s。按上述 Q 折算的有效带宽为 {x['effective_gbs']:.9g} GB/s。")
        if x['above']:
            terms = '、'.join(names[item] for item in x['violations'])
            lines.append(f'超出假设上界（{terms}）。请核对一次调用的运算量、传输层次、计时单位及所设峰值。判定在显示值舍入前完成。')
        else:
            lines.append('未超出假设上界。仅凭此项比较不能确定实际瓶颈。')
    if 'tiled' in result:
        t = result['tiled']
        lines.extend([
            f"取块边长 {result['block']}，按独立输出块的请求合计 {t['bytes']} B，折合 {t['intensity']:.9g} FLOP/B。",
            '缓存命中与传输粒度均会影响实际流量。不能把块请求字节数直接除以显存带宽来推断用时。'])
    return '\n'.join(lines)


def _int_arg(text):
    if not re.fullmatch('[0-9]{1,16}', text):
        raise argparse.ArgumentTypeError('请输入不超过 16 位的正整数')
    return int(text)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = ap.add_subparsers(dest='command', required=True)
    general = commands.add_parser('model', help='给定运算量和传输字节数')
    general.add_argument('--work', required=True, type=_int_arg, help='运算量，单位 FLOP')
    general.add_argument('--bytes', dest='traffic_bytes', required=True, type=_int_arg, help='读写字节总数')
    sq = commands.add_parser('square', help='FP32 方阵相乘')
    sq.add_argument('--n', type=_int_arg, default=384)
    sq.add_argument('--reads', type=_int_arg, choices=(1, 2, 4), default=1)
    mm = commands.add_parser('gemm', help='区分输入各读一次与块请求')
    for key, value in [('m', 128), ('n', 17), ('k', 128), ('block', 16)]:
        mm.add_argument('--'+key, type=_int_arg, default=value)
    raw = commands.add_parser('read', help='按方法复核矩阵乘法实验记录')
    raw.add_argument('path', type=Path, help='gemm_bench 生成的 summary.json')
    raw.add_argument('--method', default='shared', choices=gemm_bench.TRITON_METHODS)
    raw.add_argument('--traffic-bytes', type=_int_arg, help='单次调用在指定层次的读写字节总数')
    for cmd in (general, sq, mm, raw):
        cmd.add_argument('--peak', default=PEAK, help='假设计算峰值，单位 TFLOP/s')
        cmd.add_argument('--bandwidth', default=BANDWIDTH, help='假设带宽，单位 TB/s')
        if cmd is not raw:
            cmd.add_argument('--time-us', help='单次用时，单位 μs')
        cmd.add_argument('--json', action='store_true')
    args = vars(ap.parse_args())
    use_json = args.pop('json')
    run = {'model': model, 'square': square, 'gemm': gemm, 'read': read}[args.pop('command')]
    try:
        result = run(**args)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) if use_json else describe(result))
    except (ValueError, OSError, RecursionError) as exc:
        ap.error(str(exc))


if __name__ == '__main__':
    main()
