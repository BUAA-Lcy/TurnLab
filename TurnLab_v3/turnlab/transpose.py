"""Follow one warp by hand, or compile and check the offline transpose lab.

python -m turnlab.transpose trace --bx 1 --warp 2 --step 1 --lane 7
python -m turnlab.transpose run --backend host --rows 35 --cols 37
python -m turnlab.transpose run --backend cuda --out runs/transpose
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
from itertools import permutations
import json
from pathlib import Path
import platform
import shutil
from statistics import median
import subprocess
from tempfile import TemporaryDirectory

from .common import quantile, read, save, write_text

SOURCE = Path(__file__).resolve().parents[1] / 'infra' / 'transpose.cu'
SCHEMA = 'turnlab/transpose/1'
METHODS = ('direct', 'tile32', 'tile33')
ORDERS = list(permutations(METHODS))
FLAGS = {'cuda': ['-std=c++17', '-O3', '-arch=native'],
         'host': ['-std=c++17', '-O2', '-x', 'c++', '-DTURNLAB_HOST_ONLY']}


def _require(valid, message):
    if not valid:
        raise ValueError(message)


def _index(value, limit):
    return type(value) is int and 0 <= value < limit


def _shape(rows, cols):
    _require(all(_index(x, 8193) and x for x in (rows, cols)), '行列数须为 1 至 8192 的整数')
    return (cols + 31) // 32, (rows + 31) // 32


def trace(rows, cols, bx=0, by=0, warp=0, step=0):
    """One scalar instruction at a time. All offsets are relative to aligned bases.

    Each array lists the 32 lanes' *word* indices. Null denotes an inactive lane.
    A bank index is relative to the start of the shared array, not a physical ID.
    """
    gx, gy = _shape(rows, cols)
    _require(_index(bx, gx) and _index(by, gy), '所选线程块超出网格')
    _require(_index(warp, 8) and _index(step, 4), '束号应为 0 至 7，轮号应为 0 至 3')
    r = warp + 8 * step
    inputs, direct, tiled = [], [], []
    for j in range(32):
        y, x = 32 * by + r, 32 * bx + j
        active = y < rows and x < cols
        inputs.append(y * cols + x if active else None)
        direct.append(x * rows + y if active else None)
        y, x = 32 * bx + r, 32 * by + j
        tiled.append(y * rows + x if y < cols and x < rows else None)

    def access(words):
        active = [x for x in words if x is not None]
        return dict(words=words, lanes=len(active), sectors=sorted({x // 8 for x in active}))

    def shared(pitch):
        # During the write-back phase, warp w reads tile[j][r].
        words = [j * pitch + r if x is not None else None for j, x in enumerate(tiled)]
        counts = Counter(x % 32 for x in set(words) if x is not None)
        return dict(words=words, degree=max(counts.values(), default=0),
                    counts=[counts[b] for b in range(32)])

    return dict(grid=[gx, gy], block=[bx, by], warp=warp, step=step, r=r,
                load=access(inputs), direct=access(direct), tiled=access(tiled),
                tile32=shared(32), tile33=shared(33))


def follow(analysis, lane):
    """Producer and consumer exchange roles under the local index swap."""
    _require(_index(lane, 32), '束内编号须为 0 至 31')
    return dict(warp=lane % 8, step=lane // 8, lane=analysis['r'])


def describe(rows, cols, a, lane):
    other = follow(a, lane)
    lines = [f"矩阵 {rows} × {cols}　网格 {a['grid']}　块 {a['block']}　束 {a['warp']}　轮 {a['step']}　块内行 {a['r']}",
             "地址按 FP32 元素计，段号相对于各自对齐的数组首地址。"]
    for key, name in [('load', '全局读'), ('direct', '直接写'), ('tiled', '分块写')]:
        data = a[key]
        word = data['words'][lane]
        detail = '不参与' if word is None else f'元素 {word}，字节偏移 {4*word}，段号 {word//8}'
        lines.append(f"{name}　{data['lanes']} 个活跃线程，涉及 {len(data['sectors'])} 段。线程 {lane}　{detail}")
    for key in ('tile32', 'tile33'):
        lines.append(f"{key}　共享读时同一存储体最多涉及 {a[key]['degree']} 个不同的字。")
    if a['load']['words'][lane] is not None:
        lines.append(f"分块时，当前读入的元素由第 {other['warp']} 束、第 {other['step']} 轮、束内编号 {other['lane']} 写出。")
    if a['tiled']['words'][lane] is not None:
        lines.append(f"当前分块写出的元素由第 {other['warp']} 束、第 {other['step']} 轮、束内编号 {other['lane']} 读入。")
    lines.append("以上均为下标推导，未测量硬件流量。")
    return '\n'.join(lines)


def source_id():
    # Normalize CRLF when comparing the same teaching source across machines.
    return hashlib.sha256(SOURCE.read_text(encoding='utf-8').encode('utf-8')).hexdigest()


def configuration(rows, cols, backend, repeat, inner):
    _shape(rows, cols)
    _require(backend in ('cuda', 'host'), '仅支持 cuda 或 host')
    _require(_index(repeat, 301) and repeat >= 6 and repeat % 6 == 0,
             '轮数须为 6 至 300 之间的 6 的倍数')
    _require(_index(inner, 101) and inner >= 1, '每轮调用次数须为 1 至 100')
    return dict(rows=rows, cols=cols, backend=backend, repeat=repeat, inner=inner)


def _string(s):
    return type(s) is str and bool(s.strip()) and len(s) <= 256 and s.isprintable()


def validate(data):
    """Reject partial runs or inconsistent metadata before computing statistics."""
    _require(type(data) is dict and data.get('schema') == SCHEMA, '未知的转置实验文件')
    m, n, backend, repeat, inner = (data.get(k) for k in ('rows','cols','backend','repeat','inner'))
    configuration(m, n, backend, repeat, inner)
    _require(data.get('source_sha256') == source_id(), '程序版本有变化，请使用与实验相同的源码')
    _require(all(_string(data.get(k)) for k in ('compiler', 'utc', 'system'))
             and data.get('flags') == FLAGS[backend], '缺少编译器、系统、时间或编译参数')
    counts = data.get('checks')
    _require(type(counts) is dict and set(counts) == set(METHODS) and all(
        type(x) is int and x == m*n for x in counts.values()), '三个程序都须通过全部元素的检验')
    device, samples = data.get('device'), data.get('rounds')
    _require(type(samples) is list and 'device' in data and type(data.get('warmup')) is int,
             '缺少设备、预热或计时记录')
    if backend == 'host':
        _require(device is None and samples == [] and data['warmup'] == 0,
                 '主机对照不能带有设备或计时读数')
        return
    _require(type(device) is dict and _string(device.get('name'))
             and all(_index(device.get(k), 10**7) for k in ('major','minor','driver','runtime'))
             and min(device['driver'],device['runtime']) > 0 and device['major'] >= 6,
             '缺少 CUDA 设备信息或不符合本课硬件假设')
    _require(data['warmup'] == 6 and len(samples) == repeat, '预热次数或完整轮数不符')
    for i, sample in enumerate(samples):
        _require(type(sample) is dict and sample.get('order') == list(ORDERS[i % 6]),
                 f'第 {i+1} 轮执行次序不符')
        times = sample.get('ms')
        _require(type(times) is list and len(times) == 3 and all(
            type(t) in (int,float) and 1e-12 <= t <= 1e9 for t in times),
            f'第 {i+1} 轮用时缺失或无效，读数为零时请增大矩阵或每轮调用次数')


def statistics(data):
    """Use each event interval / inner as ONE sample. Never pool devices."""
    validate(data)
    if data['backend'] == 'host':
        return {}
    runs = [dict(zip(s['order'], s['ms'], strict=True)) for s in data['rounds']]
    size = 8 * data['rows'] * data['cols']
    result = {}
    for key in METHODS:
        xs = [r[key] for r in runs]
        elapsed = median(xs)
        result[key] = dict(median_ms=elapsed, p95_ms=quantile(xs, .95),
                           effective_gbs=size/(1e6*elapsed))
    result['paired_ms'] = {f'{b}-{a}':median([r[b]-r[a] for r in runs])
                           for a,b in zip(METHODS,METHODS[1:])}
    return result


def report(data):
    stats = statistics(data)
    lines = [f"矩阵 {data['rows']} × {data['cols']}　各方法分别核对 {data['rows'] * data['cols']} 个元素",
             f"{data['system']}　{data['compiler']}　{data['utc']}"]
    if not stats:
        return '\n'.join(lines+['已执行 C++ 主机下标对照，未编译 CUDA 设备代码，无设备计时。'])
    dev = data['device']
    lines.append(f"{dev['name']}　CC {dev['major']}.{dev['minor']}　{data['repeat']} 轮，每次计时含 {data['inner']} 次调用")
    for key in METHODS:
        r = stats[key]
        lines.append(f"{key}　中位数 {r['median_ms']:.6g} ms　P95 {r['p95_ms']:.6g} ms　有效带宽 {r['effective_gbs']:.6g} GB/s")
    for key,v in stats['paired_ms'].items():
        lines.append(f"{key}　同轮时差的中位数 {v:+.6g} ms")
    return '\n'.join(lines+['有效带宽按输入与输出字节数计算。没有测量显存接口流量。'])


def _call(cmd, timeout):
    run = subprocess.run(cmd, text=True, encoding='utf-8', errors='replace',
                         capture_output=True, timeout=timeout)
    if run.returncode:
        raise ValueError((run.stderr or run.stdout or f'程序退出码 {run.returncode}').strip()[-3000:])
    return run


def execute(config, dest):
    """Compile locally for the visible hardware. Do not substitute another backend."""
    cfg = configuration(**config)
    backend = cfg['backend']
    name = 'nvcc' if backend == 'cuda' else 'c++'
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=False)
    try:
        compiler = shutil.which(name)
        _require(compiler, f'未找到 {name}，请参阅 docs/转置实验.md')
        version = _call([compiler,'--version'], 30).stdout.strip().splitlines()
        _require(version, f'无法读取 {name} 版本')
        info = next((s for s in version if 'release' in s),version[0]).strip()
        source = source_id()
        with TemporaryDirectory(prefix='turnlab-transpose-') as tmp:
            binary = str(Path(tmp)/'transpose')
            build = _call([compiler,*FLAGS[backend],str(SOURCE),'-o',binary], 180)
            write_text(dest/'compiler.log', build.stdout+build.stderr)
            params = [str(cfg[k]) for k in ('rows','cols','repeat','inner')]
            proc = _call([binary,*params], 600)
            if proc.stderr:
                write_text(dest/'runtime.log', proc.stderr)
        raw = json.loads(proc.stdout)
        _require(type(raw) is dict and all(raw.get(k)==cfg[k] for k in ('rows','cols','backend')),
                 '程序返回的实验配置不符')
        _require(source == source_id(), '编译期间源码有变化，请重试')
        data = dict(raw, schema=SCHEMA, repeat=cfg['repeat'], inner=cfg['inner'],
                    utc=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                    compiler=info, flags=FLAGS[backend], system=platform.system()+' '+platform.machine(),
                    source_sha256=source)
        summary = report(data)
        write_text(dest/'report.txt',summary+'\n')
        save(dest/'summary.json',data)
        return summary
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        # The run owns this newly created directory. Do not leave a successful
        # report beside a failed write of the raw data.
        for name in ('report.txt', 'summary.json'):
            (dest / name).unlink(missing_ok=True)
        save(dest/'failure.json',dict(config=cfg,error=str(exc)))
        raise


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    follow_parser=commands.add_parser('trace',help='纸笔推导与地址表')
    for key,default in [('rows',64),('cols',96),('bx',0),('by',0),('warp',0),('step',0),('lane',0)]:
        follow_parser.add_argument('--'+key,type=int,default=default)
    follow_parser.add_argument('--json',action='store_true')
    run=commands.add_parser('run',help='编译并逐元素核对')
    run.add_argument('--backend',choices=FLAGS,required=True)
    for key,default in [('rows',4096),('cols',4096),('repeat',30),('inner',10)]:
        run.add_argument('--'+key,type=int,default=default)
    run.add_argument('--out',type=Path)
    check=commands.add_parser('read',help='复核原始数据并分开报告各次实验')
    check.add_argument('files',nargs='+',type=Path)
    args=parser.parse_args()
    try:
        if args.command=='trace':
            a=trace(args.rows,args.cols,args.bx,args.by,args.warp,args.step)
            if args.json:
                print(json.dumps(dict(a,rows=args.rows,cols=args.cols,other=follow(a,args.lane))))
            else:
                print(describe(args.rows,args.cols,a,args.lane))
        elif args.command=='run':
            dest=args.out or Path('runs')/datetime.now().strftime('transpose-%Y%m%d-%H%M%S-%f')
            config=configuration(args.rows,args.cols,args.backend,args.repeat,args.inner)
            print(execute(config,dest))
            print(dest/'summary.json')
        else:
            for f in args.files:
                print(f)
                print(report(read(f)))
    except (OSError,ValueError,subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))


if __name__=='__main__':
    main()
