"""留下两页，能少算多少。按整页决定可复用长度，再测量固定批的增量生成。

python -m turnlab.prefix_bench --device cuda --out runs/prefix.json
python -m turnlab.prefix_bench --read examples/prefix-mps.json
python -m turnlab.prefix_bench --verify
"""
from __future__ import annotations

import argparse
from base64 import b64encode, b64decode
from hashlib import sha256
from itertools import permutations
import json
import math
from pathlib import Path
import random
from statistics import median
import struct

from . import page_task
from .lease_device import _unique

ROOT = Path(__file__).resolve().parents[1] / 'examples'
SCHEMA = 'turnlab/prefix-bench/1'
QUESTIONS = [list(q) for q in page_task.cases('test')]
REUSE = (0, 2, 4)
MODES = ('split', 'end')
ROUNDS = 24
WARMUPS = 2
ORDERS = list(permutations(REUSE)) * 4
random.Random(507).shuffle(ORDERS)
PLAN = [(mode, order) for i, order in enumerate(ORDERS)
        for mode in (MODES if i % 2 == 0 else MODES[::-1])]
# Each question has (7-R) new logit rows and 7 full KV rows.
# Within each KV row K precedes V; both flatten [layer,head,component].
ROW = 64
ATOL = RTOL = 3e-5


def pack(values):
    return b64encode(values.astype('<f4', copy=False).tobytes(order='C')).decode('ascii')


def unpack(raw, reuse):
    n = len(QUESTIONS) * (14 - reuse) * ROW
    if type(raw) is not str or len(raw) != 4*((4*n+2)//3):
        raise ValueError('词表分数或键值张量的长度不符')
    binary = b64decode(raw, validate=True)
    if len(binary) != 4*n:
        raise ValueError('张量形状不符')
    return struct.unpack(f'<{n}f', binary)


def reference():
    from . import checkpoint, page_eval
    import numpy as np

    model = checkpoint.load()
    rows = page_eval.reference(model, QUESTIONS)
    return dict(model=model.checkpoint_sha256, questions=QUESTIONS,
                data=pack(np.concatenate([rows[:, :, :ROW], rows[:, :, ROW:]], axis=1)))


def _read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=_unique)


def _questions(qs):
    return (qs == QUESTIONS and all(type(x) is int for pair in qs for x in pair))


def _trace(blob, reuse, truth):
    """Recompute all 96 choices and check every newly computed logit and all K,V."""
    xs = unpack(blob, reuse)
    choices, errors = [], [0., 0., 0.]
    stride = 14 - reuse
    for q in range(len(QUESTIONS)):
        ids = []
        for j in range(stride):
            i = (q*stride + j)*ROW
            t = (q*14 + j + reuse)*ROW
            for k in range(ROW):
                x, y = xs[i+k], truth[t+k]
                delta = abs(x-y)
                if not math.isfinite(delta) or delta > ATOL+RTOL*abs(y):
                    raise ValueError(f'第 {q+1} 题，复用 {reuse}，行 {j} 分量 {k} 不符')
                part = 0 if j+reuse < 7 else 1 + int(k >= 32)
                errors[part] = max(errors[part], delta)
            if 4 <= j+reuse < 7:
                token = max(range(ROW), key=xs[i:i+ROW].__getitem__)
                if token != max(range(ROW), key=truth[t:t+ROW].__getitem__):
                    raise ValueError(f'第 {q+1} 题的贪心选择不同')
                ids.append(token)
        choices.append(ids)
    return dict(choices=choices, errors=errors, components=len(xs))


def book_reference():
    ref = _read(ROOT/'prefix-ref.json')
    if (type(ref) is not dict or ref.keys() != {'model','questions','data'}
            or not _questions(ref['questions'])
            or ref['model'] != sha256((ROOT/'page_model/model.npz').read_bytes()).hexdigest()):
        raise ValueError('参照记录的题目或权重不符')
    return ref


def _text(s):
    return type(s) is str and 1 <= len(s) <= 200 and s.strip() and s.isprintable()


def audit(d, ref):
    """Closed schema and numeric agreement. Host times cannot authenticate the device."""
    if (type(d) is not dict or d.keys() != {'schema','model','questions','device','hardware',
            'python','torch','cuda','threads','warmups','traces','blocks'}
            or d['schema'] != SCHEMA or d['model'] != ref['model'] or not _questions(d['questions'])
            or d['device'] not in ('cpu','mps','cuda')
            or not all(_text(d[k]) for k in ('hardware','python','torch'))
            or (not _text(d['cuda']) if d['device'] == 'cuda' else d['cuda'] is not None)
            or type(d['threads']) is not int or not 1 <= d['threads'] <= 65536
            or type(d['warmups']) is not int or d['warmups'] != WARMUPS
            or type(d['blocks']) is not list or len(d['blocks']) != len(PLAN)
            or type(d['traces']) is not list or len(d['traces']) != len(REUSE)):
        raise ValueError('请核对模型、题目、设备环境及实验轮数')
    for b, (mode, order) in zip(d['blocks'], PLAN, strict=True):
        if (type(b) is not dict or b.keys() != {'mode','runs'} or b['mode'] != mode
                or type(b['runs']) is not list or len(b['runs']) != len(order)):
            raise ValueError('测量方法的顺序或次数有误')
        for run, r in zip(b['runs'], order, strict=True):
            if (type(run) is not dict or run.keys() != {'reuse','first_ns','end_ns'}
                    or type(run['reuse']) is not int or run['reuse'] != r):
                raise ValueError('复用量或运行顺序有误')
            first, end = run['first_ns'], run['end_ns']
            if (type(end) is not int or not 0 < end <= 10**14 or
                    ((type(first) is not int or not 0 < first <= end)
                     if mode == 'split' else first is not None)):
                raise ValueError('须使用正整数纳秒。只计终点时，首步应留空')
    truth = unpack(ref['data'], 0)
    stats = [_trace(blob, r, truth) for r, blob in zip(REUSE, d['traces'], strict=True)]
    choices = stats[0]['choices']
    exact = sum(tuple(y) == page_task.answer(*pair) for pair, y in zip(QUESTIONS, choices, strict=True))
    return dict(choices=choices, exact=exact, errors=[s['errors'] for s in stats],
                components=sum(s['components'] for s in stats))


def load(path, ref=None):
    data = _read(path)
    audit(data, book_reference() if ref is None else ref)
    return data


def compare(data, reuse=4, metric='end'):
    """Same-round, same-clock differences on records that have passed audit()."""
    if type(reuse) is not int or reuse not in (2, 4) or metric not in ('first','split','end'):
        raise ValueError('比较方法或计时终点不符')
    mode = 'end' if metric == 'end' else 'split'
    field = 'first_ns' if metric == 'first' else 'end_ns'
    pairs = []
    for b in data['blocks']:
        if b['mode'] == mode:
            times = {row['reuse']:row[field] for row in b['runs']}
            pairs.append((times[0], times[reuse]))
    delta = [a-b for a, b in pairs]
    return dict(pairs=pairs, delta=delta, paired=median(delta),
                earlier=sum(v > 0 for v in delta), later=sum(v < 0 for v in delta))


def report(d, ref):
    proof = audit(d, ref)
    print(d['device'], d['hardware'], 'PyTorch',d['torch'],'CPU 算子线程数',d['threads'])
    print(f"已核对 {proof['components']:,} 个 FP32 分量、每条路径 96 次贪心选择。"
          f"与全量参照相同，解题正确 {proof['exact']}/32。")
    print('主机时间，单位 ms。每轮用不复用减去复用，取 24 个差的中位数。')
    for metric in ('first','split','end'):
        for r in (2,4):
            result = compare(d,r,metric)
            a,b = zip(*result['pairs'])
            print(f"{metric:5} R={r}　两列中位数 {median(a)/1e6:.4f}、{median(b)/1e6:.4f}　"
                  f"配对差 {result['paired']/1e6:+.4f}　较早 {result['earlier']}/24")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument('--device',choices=('cpu','cuda','mps'))
    group.add_argument('--read',type=Path)
    group.add_argument('--verify',action='store_true')
    p.add_argument('--out',type=Path)
    args = p.parse_args()
    if args.out and (not args.device or args.out.exists()):
        p.error('仅采集时可指定新文件，已有记录不覆盖')
    try:
        ref = book_reference()
        if args.verify:
            # A separate NumPy implementation recomputes every row, including the cached prefix.
            fresh = reference()
            _trace(ref['data'],0,unpack(fresh['data'],0))
            for device in ('cpu','mps'):
                data = load(ROOT/f'prefix-{device}.json', ref)
                if data['device'] != device:
                    raise ValueError('设备与文件名不符')
                report(data, fresh)
            print('Verified prefix reuse against a fresh NumPy reference.')
            return
        if args.device:
            from .prefix_device import capture
            d = capture(args.device)
        else:
            d = _read(args.read)
        report(d, ref)
        if args.out:
            args.out.parent.mkdir(exist_ok=True, parents=True)
            with args.out.open('x',encoding='utf8') as f:
                json.dump(d,f,allow_nan=False,ensure_ascii=False,separators=(',',':'))
                f.write('\n')
    except (ImportError,RuntimeError,ValueError,TypeError,AttributeError,OSError,OverflowError) as exc:
        p.error(str(exc))


if __name__ == '__main__':
    main()
