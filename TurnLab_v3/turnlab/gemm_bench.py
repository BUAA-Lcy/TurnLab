"""单卡矩阵乘法实验。只有 run 需要 Linux、nvcc、NumPy 和 CUDA 版 PyTorch。

python -m turnlab.gemm_bench run --m 512 --n 512 --k 512 --out runs/gemm
python -m turnlab.gemm_bench run --m 65 --n 77 --k 33 --triton --out runs/tail
python -m turnlab.gemm_bench read runs/gemm/summary.json runs/tail/summary.json
"""
import argparse
import ctypes as ct
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import platform
import shutil
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory

from .common import quantile, read, save, write_text


SOURCE = Path(__file__).resolve().parents[1] / 'infra' / 'gemm.cu'
SCHEMA = 'turnlab/gemm/1'
METHODS = ('direct', 'shared', 'register', 'wmma', 'cublas')
TRITON_METHODS = METHODS + ('triton',)
FLAGS = ['-O3', '-std=c++17', '-arch=native', '-shared', '-Xcompiler=-fPIC', '-lcublas']
SEED = 7
WARMUP = 6
MAX_FLOPS = 10**14


def source_id():
    return hashlib.sha256(SOURCE.read_bytes()).hexdigest()


def runner_id():
    # The Python file also contains the optional Triton implementation.
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def _utc():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _integer(x, low, high):
    return type(x) is int and low <= x <= high


def configuration(m=512, n=512, k=512, repeat=None, inner=5, triton=False):
    _require(type(triton) is bool, 'triton 必须是布尔值')
    _require(all(_integer(d, 1, 4096) for d in (m, n, k)), 'M、N、K 均须为 1 至 4096 的整数')
    count = len(TRITON_METHODS if triton else METHODS)
    cycle = 2 * count
    if repeat is None:
        repeat = cycle
    _require(_integer(repeat, cycle, 120) and repeat % cycle == 0,
             f'轮数须为 {cycle} 的正倍数且不超过 120')
    _require(_integer(inner, 1, 50), '每轮调用次数须为 1 至 50 的整数')
    _require(2*m*n*k*count*(WARMUP + repeat*inner) <= MAX_FLOPS,
             '总计算量超过 10^14 FLOP，请减小尺寸、轮数或每轮调用次数')
    return dict(m=m, n=n, k=k, repeat=repeat, inner=inner, triton=triton)


def orders(methods, repeat):
    """A cyclic shift and its reversal balance positions and pairwise precedence."""
    names = list(methods)
    result = []
    for i in range(repeat):
        shift = (i // 2) % len(names)
        rotated = names[shift:] + names[:shift]
        result.append(rotated[::-1] if i % 2 else rotated)
    return result


def _text(value):
    return type(value) is str and 0 < len(value) <= 256 and value.isprintable() and bool(value.strip())


def validate(data):
    """Check consistency and source versions. A JSON file cannot prove a GPU ran."""
    _require(type(data) is dict and data.get('schema') == SCHEMA, '未知的矩阵乘法实验文件')
    _require(type(data.get('repeat')) is int, '缺少轮数')
    cfg = configuration(**{k: data.get(k) for k in ('m', 'n', 'k', 'repeat', 'inner', 'triton')})
    names = TRITON_METHODS if cfg['triton'] else METHODS
    _require(data.get('methods') == list(names), '方法列表或排列不符')
    _require(data.get('source_sha256') == source_id() and data.get('runner_sha256') == runner_id(),
             '程序版本不符，请使用实验时的 CUDA 和 Python 源码')
    _require(data.get('flags') == FLAGS and all(_text(data.get(k)) for k in ('compiler', 'system', 'utc')),
             '缺少编译器、编译参数、系统或时间')
    stamp = datetime.fromisoformat(data['utc'])
    _require(stamp.tzinfo == timezone.utc and stamp.isoformat(timespec='seconds') == data['utc'],
             '请核对实验的 UTC 时间')
    device = data.get('device')
    _require(type(device) is dict and _text(device.get('name'))
             and _integer(device.get('major'), 8, 99) and _integer(device.get('minor'), 0, 99)
             and _integer(device.get('index'), 0, 65535)
             and _integer(device.get('memory_bytes'), 1, 2**53 - 1)
             and _integer(device.get('driver'), 1, 10**7), '缺少设备信息或计算能力低于 8.0')
    versions = data.get('runtime')
    _require(type(versions) is dict and all(_text(versions.get(k)) for k in ('python', 'numpy', 'torch', 'cuda'))
             and _integer(versions.get('cublas'), 1, 10**7) and 'triton' in versions
             and (_text(versions['triton']) if cfg['triton'] else versions['triton'] is None),
             '软件版本缺失或与实验方法不符')
    _require(_integer(data.get('seed'), SEED, SEED) and _integer(data.get('warmup'), WARMUP, WARMUP),
             '随机种子或预热次数不符')
    counts = data.get('checks')
    _require(type(counts) is dict and set(counts) == set(names)
             and all(type(v) is int and v == cfg['m'] * cfg['n'] for v in counts.values()),
             '每种方法均须通过全部输出元素的精确核对')
    rounds = data.get('rounds')
    _require(type(rounds) is list and len(rounds) == cfg['repeat'], '轮次记录不完整')
    for i, (row, order) in enumerate(zip(rounds, orders(names, cfg['repeat']), strict=True), 1):
        _require(type(row) is dict and row.get('order') == order, f'第 {i} 轮执行次序不符')
        times = row.get('ms')
        _require(type(times) is list and len(times) == len(names)
                 and all(type(t) in (int, float) and 1e-12 <= t <= 1e9 for t in times),
                 f'第 {i} 轮计时不完整或无效，读数为零时可增大矩阵或每轮调用次数')


def statistics(data):
    validate(data)
    methods = data['methods']
    samples = [dict(zip(row['order'], row['ms'], strict=True)) for row in data['rounds']]
    work = 2 * data['m'] * data['n'] * data['k']
    result = {}
    for name in methods:
        times = [r[name] for r in samples]
        t = median(times)
        result[name] = dict(median_ms=t, p95_ms=quantile(times, .95), effective_tflops=work/(t * 1e9))
    result['paired_ms'] = {f'{b}-{a}': median([r[b]-r[a] for r in samples])
                           for a, b in zip(methods, methods[1:])}
    return result


def report(data):
    stats = statistics(data)
    dev, v = data['device'], data['runtime']
    lines = [f"M={data['m']}，N={data['n']}，K={data['k']}。每种方法核对了 {data['m']*data['n']} 个元素。",
             f"{data['system']}　{data['compiler']}　{data['utc']}",
             f"{dev['name']}　CC {dev['major']}.{dev['minor']}　驱动 API {dev['driver']}",
             f"PyTorch {v['torch']}　CUDA {v['cuda']}　cuBLAS {v['cublas']}" +
             (f"　Triton {v['triton']}" if v['triton'] else ''),
             f"每种方法预热 {WARMUP} 次，计时 {data['repeat']} 轮。每轮每种方法连续调用 {data['inner']} 次，取平均用时。"]
    for name in data['methods']:
        r = stats[name]
        lines.append(f"{name}　中位数 {r['median_ms']:.6g} ms　P95 {r['p95_ms']:.6g} ms　有效 {r['effective_tflops']:.6g} TFLOP/s")
    for key, value in stats['paired_ms'].items():
        lines.append(f"{key}　同轮时差的中位数 {value:+.6g} ms")
    return '\n'.join(lines + [
        '时差为左项用时减去右项用时，负值表示左项较快。每轮先求差，再取中位数。',
        '有效算力按 2MNK 和用时中位数折算。P95 取排序后第 ⌈0.95×轮数⌉ 项，轮数小于 20 时即最大值。',
        'CUDA 事件间隔可能包括等待下一次提交的空隙。计时不含编译、主机传输和参考计算。',
        '这些读数只描述本次输入和设备，不能据此认定指令类型、硬件峰值或模型端到端性能。'])


# Keep this function at module level so Triton can inspect its source and resolve tl.
def _gemm16(A, B, C, M, N, K):
    i = tl.program_id(0) * 16 + tl.arange(0, 16)
    j = tl.program_id(1) * 16 + tl.arange(0, 16)
    acc = tl.zeros((16, 16), dtype=tl.float32)
    for t in range(0, tl.cdiv(K, 16)):
        d = t * 16 + tl.arange(0, 16)
        a = tl.load(A + i[:, None] * K + d[None, :],
                    mask=(i[:, None] < M) & (d[None, :] < K), other=0.)
        b = tl.load(B + d[:, None] * N + j[None, :],
                    mask=(d[:, None] < K) & (j[None, :] < N), other=0.)
        acc = tl.dot(a, b, acc)
    tl.store(C + i[:, None] * N + j[None, :], acc, mask=(i[:, None] < M) & (j[None, :] < N))


def _load_triton():
    global tl
    import triton
    import triton.language as tl
    return triton.__version__, triton.jit(_gemm16)


def _compile(compiler, binary, dest):
    log = dest / 'compiler.log'

    def call(args, timeout):
        result = subprocess.run([compiler, *args], capture_output=True, text=True,
                                encoding='utf-8', errors='replace', timeout=timeout)
        with log.open('a', encoding='utf-8') as f:
            print(result.args, result.stdout, result.stderr, sep='\n', file=f)
        _require(result.returncode == 0, f'nvcc 退出码 {result.returncode}，请检查 {log}')
        return result.stdout

    version = call(['--version'], 30).strip().splitlines()
    _require(version, '无法读取 nvcc 版本')
    call([*FLAGS[:-1], str(SOURCE), FLAGS[-1], '-o', str(binary)], 180)
    return next((line for line in version if 'release' in line), version[0]).strip()


def _library(binary):
    lib = ct.CDLL(str(binary))
    lib.turnlab_init.argtypes = [ct.c_void_p]
    lib.turnlab_launch.argtypes = [ct.c_int]*4 + [ct.c_void_p]*4
    lib.turnlab_close.argtypes = lib.turnlab_cublas_version.argtypes = []
    lib.turnlab_error.argtypes = []
    lib.turnlab_error.restype = ct.c_char_p
    return lib


def _checked(lib, code):
    if code:
        message = lib.turnlab_error() or b'CUDA call failed'
        raise RuntimeError(message.decode('utf-8', errors='replace'))


def _driver():
    driver = ct.CDLL('libcuda.so.1')
    value = ct.c_int()
    _require(driver.cuDriverGetVersion(ct.byref(value)) == 0, '无法查询驱动 API 版本')
    return value.value


def _inputs(np, m, n, k):
    rng = np.random.default_rng(SEED)
    a, b = [rng.integers(-2, 3, size=shape, dtype=np.int16).astype(np.float16)
            for shape in ((m, k), (k, n))]
    # Every signed partial sum has magnitude <= 4*K <= 16384.
    return a, b, a.astype(np.float32) @ b.astype(np.float32)


def _check(outputs, ref):
    counts = {}
    for name, tensor in outputs.items():
        actual = tensor.cpu().numpy()
        _require(actual.shape == ref.shape and actual.dtype == ref.dtype, f'{name} 输出形状或类型不符')
        mismatch = actual != ref
        if mismatch.any():
            i, j = divmod(int(mismatch.argmax()), ref.shape[1])
            raise ValueError(f'{name} 的 C[{i},{j}] 得到 {actual[i,j]}，期望 {ref[i,j]}')
        counts[name] = int(ref.size)
    return counts


def _measure(torch, stream, methods, repeat, inner, launch):
    """Two reusable CUDA events enclose each group of launches on the same stream."""
    start, stop = (torch.cuda.Event(enable_timing=True) for _ in range(2))
    for event in (start, stop):
        event.record(stream)  # Materialize lazy events outside the measured intervals.
    stream.synchronize()
    rounds = []
    for order in orders(methods, repeat):
        times = []
        for method in order:
            start.record(stream)
            for _ in range(inner):
                launch(method)
            stop.record(stream)
            stop.synchronize()
            times.append(start.elapsed_time(stop) / inner)
        rounds.append(dict(order=order, ms=times))
    return rounds


def _benchmark(cfg, lib, torch, np, kernel, stream):
    m, n, k = cfg['m'], cfg['n'], cfg['k']
    names = TRITON_METHODS if cfg['triton'] else METHODS
    a, b, reference = _inputs(np, m, n, k)
    device = stream.device
    a, b = torch.from_numpy(a).to(device), torch.from_numpy(b).to(device)
    outputs = {name: torch.full((m, n), float('nan'), device=device, dtype=torch.float32)
               for name in names}
    # Prepare addresses once. Keep the owning tensors alive throughout timing.
    args = {name: (i, m, n, k, a.data_ptr(), b.data_ptr(), outputs[name].data_ptr(), stream.cuda_stream)
            for i, name in enumerate(METHODS)}
    if kernel is not None:
        grid = ((m+15)//16, (n+15)//16)
        triton_launch = kernel[grid]

    def launch(name):
        if name == 'triton':
            triton_launch(a, b, outputs[name], m, n, k, num_warps=1)
        else:
            _checked(lib, lib.turnlab_launch(*args[name]))

    for i in range(WARMUP):
        for name in names:
            launch(name)
        if i == 0:
            _check(outputs, reference)
    for out in outputs.values():
        out.fill_(float('nan'))
    rounds = _measure(torch, stream, names, cfg['repeat'], cfg['inner'], launch)
    return dict(checks=_check(outputs, reference), rounds=rounds, methods=list(names))


def _run(cfg, dest):
    _require(platform.system() == 'Linux', '此实验需要 Linux 和一张可见的 NVIDIA 显卡')
    compiler = shutil.which('nvcc')
    _require(compiler, '未找到 nvcc，请检查 CUDA Toolkit')
    import numpy as np
    import torch

    _require(torch.version.cuda and torch.cuda.is_available(), '需要 CUDA 版 PyTorch 和一张可见的 NVIDIA 显卡')
    index = torch.cuda.current_device()
    prop = torch.cuda.get_device_properties(index)
    _require(prop.major >= 8, '本实验要求计算能力至少为 8.0')
    stream = torch.cuda.current_stream(index)
    device = dict(name=prop.name, major=prop.major, minor=prop.minor, index=index,
                  memory_bytes=prop.total_memory, driver=_driver())
    source, runner = source_id(), runner_id()
    version, kernel = _load_triton() if cfg['triton'] else (None, None)
    with TemporaryDirectory(prefix='turnlab-gemm-') as tmp:
        binary = Path(tmp) / 'gemm.so'
        compiler_name = _compile(compiler, binary, dest)
        lib = _library(binary)
        _checked(lib, lib.turnlab_init(stream.cuda_stream))
        try:
            cublas = lib.turnlab_cublas_version()
            _checked(lib, cublas <= 0)
            samples = _benchmark(cfg, lib, torch, np, kernel, stream)
        finally:
            status = lib.turnlab_close()
            if sys.exc_info()[0] is None:
                _checked(lib, status)
    _require((source_id(), runner_id()) == (source, runner), '实验过程中源码有变化，请重试')
    runtime = dict(python=platform.python_version(), numpy=np.__version__, torch=str(torch.__version__),
                   cuda=torch.version.cuda, triton=version, cublas=cublas)
    return dict(schema=SCHEMA, **cfg, **samples, seed=SEED, warmup=WARMUP, device=device, runtime=runtime,
                compiler=compiler_name, flags=FLAGS, source_sha256=source, runner_sha256=runner,
                system=' '.join((platform.system(), platform.release(), platform.machine())), utc=_utc())


def execute(config, dest):
    """Own a fresh directory. Preserve errors without publishing a partial success."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=False)
    try:
        cfg = configuration(**config)
        data = _run(cfg, dest)
        text = report(data)
        write_text(dest/'report.txt', text + '\n')
        save(dest/'summary.json', data)
        return text
    except (Exception, KeyboardInterrupt) as exc:
        for name in ('report.txt', 'summary.json'):
            (dest/name).unlink(missing_ok=True)
        command = ['python', '-m', 'turnlab.gemm_bench', 'run', '--out', str(dest)]
        for key in ('m', 'n', 'k', 'repeat', 'inner'):
            if config.get(key) is not None:
                command.extend(['--'+key, str(config[key])])
        if config.get('triton'):
            command.append('--triton')
        save(dest/'failure.json', dict(config=config, utc=_utc(), command=command,
                                      error=f'{type(exc).__name__}: {exc}'))
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    run = commands.add_parser('run', help='编译后逐元素核对并计时')
    for key in ('m', 'n', 'k'):
        run.add_argument('--'+key, type=int, default=512, help='取值 1 至 4096，默认 512')
    run.add_argument('--repeat', type=int, help='完整轮数，五项为 10 的倍数，六项为 12 的倍数，默认一个周期')
    run.add_argument('--inner', type=int, default=5, help='每轮每种方法调用次数，取值 1 至 50，默认 5')
    run.add_argument('--triton', action='store_true', help='增加 16×16×16 的 Triton 实现')
    run.add_argument('--out', type=Path)
    review = commands.add_parser('read', help='逐份复核原始记录')
    review.add_argument('files', nargs='+', type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'run':
            dest = args.out or Path('runs') / datetime.now().strftime('gemm-%Y%m%d-%H%M%S-%f')
            cfg = {key: getattr(args, key) for key in ('m', 'n', 'k', 'repeat', 'inner', 'triton')}
            print(execute(cfg, dest))
            print(dest/'summary.json')
        else:
            for path in args.files:
                print(path)
                print(report(read(path)))
    except (OSError, ValueError, ImportError, RuntimeError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
