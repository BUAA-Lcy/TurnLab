"""在同一主机启动两个进程，比较全收集与全规约。--read 仅用标准库。"""
import argparse
from base64 import b64decode
from datetime import timedelta
import json
import math
import os
from pathlib import Path
import platform
from statistics import median
import struct
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from . import page_task, prefix_bench as bench, tp

SCHEMA = 'turnlab/tp/1'
MODES = ('gather', 'reduce')
WARMUPS = 2
ORDERS = [list(MODES if i % 2 == 0 else MODES[::-1]) for i in range(20)]
SAMPLE = bench.ROOT / 'tp-gloo.json'
STEPS = (5, 1, 1)
BATCH = len(bench.QUESTIONS)


def plan(mode):
    """每次通信的输入均为 [题数, 本步新增位置数, 本地宽度]，元素为 FP32。"""
    events = []
    for step in STEPS:
        for layer in range(2):
            for site, hidden in (('attn', 32), ('ffn', 64)):
                size = tp.sent_bytes(mode, BATCH * step, hidden, 32)
                events.append([layer, site, [BATCH, step, size // (BATCH * step * 4)]])
    return events


def check_trace(blob, rank, truth):
    """[32,7,96] 的一行依次存放完整的 64 个分数，局部的 16 个键和 16 个值。"""
    size = BATCH * 7 * 96
    if type(blob) is not str or len(blob) != 4 * ((4*size+2)//3):
        raise ValueError('请核对分片长度')
    raw = b64decode(blob, validate=True)
    if len(raw) != size * 4:
        raise ValueError('分片形状不符')
    actual = struct.unpack(f'<{size}f', raw)
    errors = [0., 0., 0.]
    choices = []
    # 参照数据每题先存 7 行分数，再存 7 行键值。每层有两个连续的头。
    offsets = list(range(64)) + [7*64 + group*16 + rank*8 + d
                                for group in range(4) for d in range(8)]
    for q in range(BATCH):
        tokens = []
        for pos in range(7):
            i, t = (q*7+pos)*96, (q*14+pos)*64
            for j, offset in enumerate(offsets):
                y = truth[t + offset]
                delta = abs(actual[i+j] - y)
                if not math.isfinite(delta) or delta > bench.ATOL + bench.RTOL*abs(y):
                    raise ValueError(f'进程 {rank}，题 {q+1}，位置 {pos}，分量 {j} 与参照不符')
                part = 0 if j < 64 else 1 + int(j >= 80)
                errors[part] = max(errors[part], delta)
            if pos >= 4:
                token = max(range(64), key=actual[i:i+64].__getitem__)
                if token != max(range(64), key=truth[t:t+64].__getitem__):
                    raise ValueError('贪心选择不符')
                tokens.append(token)
        choices.append(tokens)
    return dict(errors=errors, choices=choices, components=size)


def audit(d, ref):
    """独立重建每个分片的参照坐标，拒绝混用不同题目、进程、顺序或张量布局的记录。"""
    if (type(d) is not dict or d.keys() != {'schema','model','questions','backend','cuda',
            'python','torch','warmups','orders','ranks'}
            or d['schema'] != SCHEMA or d['model'] != ref['model']
            or not bench._questions(d['questions']) or d['backend'] not in ('gloo', 'nccl')
            or not all(bench._text(d[k]) for k in ('torch', 'python'))
            or (not bench._text(d['cuda']) if d['backend'] == 'nccl' else d['cuda'] is not None)
            or type(d['warmups']) is not int or d['warmups'] != WARMUPS
            or d['orders'] != ORDERS or type(d['ranks']) is not list or len(d['ranks']) != 2):
        raise ValueError('模型、题目、环境或运行次序不符')
    truth = bench.unpack(ref['data'], 0)
    checks = []
    for rank, item in enumerate(d['ranks']):
        if (type(item) is not dict or item.keys() != {'rank','hardware','runs'}
                or type(item['rank']) is not int or item['rank'] != rank
                or not bench._text(item['hardware']) or type(item['runs']) is not list
                or len(item['runs']) != 2):
            raise ValueError('进程信息不完整')
        for mode, run in zip(MODES, item['runs'], strict=True):
            if (type(run) is not dict or run.keys() != {'mode','parameters','events','ns','data'}
                    or run['mode'] != mode or type(run['parameters']) is not int
                    or run['parameters'] != tp.parameter_count(mode)
                    or run['events'] != plan(mode)
                    or any(type(x) is not int for layer, _, shape in run['events'] for x in (layer,*shape))
                    or type(run['ns']) is not list or len(run['ns']) != len(ORDERS)
                    or any(type(n) is not int or not 0 < n <= 10**14 for n in run['ns'])):
                raise ValueError('请核对分片参数量、通信次序、输入形状及纳秒数')
            checks.append(check_trace(run['data'], rank, truth))
    exact = sum(tuple(ids) == page_task.answer(*pair)
                for pair, ids in zip(bench.QUESTIONS, checks[0]['choices'], strict=True))
    return dict(exact=exact, components=sum(c['components'] for c in checks),
                errors=[max(c['errors'][j] for c in checks) for j in range(3)])


def load(path, ref=None):
    if Path(path).stat().st_size > 1024*1024:
        raise ValueError('请使用不超过 1 MiB 的实验记录')
    try:
        d = bench._read(path)
    except RecursionError as exc:
        raise ValueError('记录嵌套过深') from exc
    audit(d, bench.book_reference() if ref is None else ref)
    return d


def compare(d):
    pairs = [[max(item['runs'][m]['ns'][i] for item in d['ranks']) for m in range(2)]
             for i in range(len(ORDERS))]
    delta = [a-b for a,b in pairs]
    return dict(pairs=pairs, paired=median(delta), earlier=sum(x > 0 for x in delta),
                later=sum(x < 0 for x in delta))


def _generate(weights, ids, mode, trace=None):
    from .tp_model import forward
    scores, selected, prefix = [], [], None
    for _ in STEPS:
        logits, k, v = forward(weights, ids, mode, prefix, trace)
        ids = logits[:, -1].argmax(dim=-1, keepdim=True)
        scores.append(logits)
        selected.append(ids)
        prefix = k, v
    return scores, prefix, selected


def _measure(rank, backend):
    import torch
    import torch.distributed as dist
    from . import checkpoint, tp_model
    from .sdpa import device_name

    target = 'cuda' if backend == 'nccl' else 'cpu'
    device = torch.device(target, rank) if target == 'cuda' else torch.device('cpu')
    sync = torch.cuda.synchronize if target == 'cuda' else lambda: None
    arrays = checkpoint.arrays(checkpoint.load())
    weights = {m: tp_model.shard(arrays, rank, m, device) for m in MODES}
    ids = torch.tensor([page_task.prompt(*pair) for pair in bench.QUESTIONS],
                       device=device, dtype=torch.long)
    runs, expected = {}, {}
    for mode in MODES:
        events = []

        def trace(layer, site, t):
            if t.dtype != torch.float32:
                raise ValueError('请使用 FP32')
            events.append([layer, site, list(t.shape)])

        scores, kv, selected = _generate(weights[mode], ids, mode, trace)
        local = [t.permute(0, 3, 1, 2, 4).reshape(BATCH, 7, 16) for t in kv]
        rows = torch.cat([torch.cat(scores, dim=1), *local], dim=-1)
        expected[mode] = torch.cat(selected, dim=1)
        runs[mode] = dict(mode=mode, parameters=sum(w.numel() for w in weights[mode].values()),
                          events=events, ns=[], data=bench.pack(rows.cpu().numpy()))

    # 两套权重预先装入。每轮从同一批题目开始，计时区间内不拷回主机。
    for i, order in enumerate(ORDERS[:WARMUPS] + ORDERS):
        for mode in order:
            dist.barrier()
            sync()
            start = perf_counter_ns()
            result = _generate(weights[mode], ids, mode)
            sync()
            elapsed = perf_counter_ns() - start
            if not torch.equal(torch.cat(result[2], dim=1), expected[mode]):
                raise ValueError('复测中的选择与记录不符')
            del result
            if i >= WARMUPS:
                runs[mode]['ns'].append(elapsed)
    return dict(rank=rank, hardware=device_name(torch, target), runs=list(runs.values()))


def _worker(rank, backend, folder):
    import torch
    import torch.distributed as dist

    torch.set_num_threads(1)
    if backend == 'nccl':
        torch.cuda.set_device(rank)
        torch.backends.cuda.matmul.allow_tf32 = False
    elif platform.system() in ('Darwin', 'Linux'):
        os.environ.setdefault('GLOO_SOCKET_IFNAME', 'lo0' if platform.system() == 'Darwin' else 'lo')
    url = (folder/'group').resolve().as_uri()
    dist.init_process_group(backend, rank=rank, world_size=2, init_method=url,
                            timeout=timedelta(seconds=60))
    try:
        with torch.no_grad():
            item = _measure(rank, backend)
        (folder/f'{rank}.json').write_text(json.dumps(item), encoding='utf-8')
    finally:
        dist.destroy_process_group()


def capture(device):
    import torch
    import torch.distributed as dist

    if device not in ('cpu', 'cuda') or not dist.is_available():
        raise ValueError('请使用支持 torch.distributed 的 PyTorch 和 cpu 或 cuda 设备')
    if device == 'cuda' and (not torch.version.cuda or torch.cuda.device_count() < 2 or not dist.is_nccl_available()):
        raise ValueError('CUDA 实验需要同一主机至少两张可见的 CUDA 显卡和 NCCL 后端')
    if device == 'cpu' and not dist.is_gloo_available():
        raise ValueError('CPU 实验需要 Gloo 后端')
    backend = 'gloo' if device == 'cpu' else 'nccl'
    ref = bench.book_reference()
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        torch.multiprocessing.spawn(_worker, args=(backend, folder), nprocs=2)
        ranks = [bench._read(folder/f'{r}.json') for r in range(2)]
    data = dict(schema=SCHEMA, model=ref['model'], questions=bench.QUESTIONS,
                backend=backend, python=platform.python_version(), torch=str(torch.__version__),
                cuda=torch.version.cuda if device == 'cuda' else None, warmups=WARMUPS,
                orders=ORDERS, ranks=ranks)
    audit(data, bench.reference())
    return data


def report(d, ref):
    proof, times = audit(d, ref), compare(d)
    print(d['backend'], *(i['hardware'] for i in d['ranks']), 'PyTorch', d['torch'])
    print(f"核对 {proof['components']:,} 个 FP32 分量（含重复分数），每进程每种方法 96 次选择。"
          f"答对 {proof['exact']}/32。分数、键、值的最大绝对误差", *proof['errors'])
    for mode, col in zip(MODES, zip(*times['pairs']), strict=True):
        size = 4 * sum(math.prod(shape) for _,_,shape in plan(mode))
        print(f'{mode}　每进程 {tp.parameter_count(mode):,} 个参数，12 次通信，'
              f'预计发送 {size:,} B。两进程用时较大值的中位数 {median(col)/1e6:.4f} ms')
    print(f"先逐对相减（gather − reduce），20 对差值的中位数 {times['paired']/1e6:+.4f} ms，"
          f"reduce 较短 {times['earlier']} 对，较长 {times['later']} 对。")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument('--device', choices=('cpu','cuda'))
    group.add_argument('--read', type=Path)
    group.add_argument('--verify', action='store_true')
    p.add_argument('--out', type=Path)
    args = p.parse_args()
    if args.out and (not args.device or args.out.exists()):
        p.error('仅采集时可指定新文件，已有文件不覆盖')
    try:
        ref = bench.book_reference()
        if args.device:
            d = capture(args.device)
        elif args.verify:
            d = load(SAMPLE, bench.reference())
            if d['backend'] != 'gloo':
                raise ValueError('样本应来自 Gloo')
        else:
            d = load(args.read, ref)
        report(d, ref)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with args.out.open('x', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False, separators=(',', ':'))
                f.write('\n')
    except (OSError, ValueError, ImportError, RuntimeError) as exc:
        p.error(str(exc))


if __name__ == '__main__':
    main()
