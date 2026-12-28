"""Round-by-round teaching engine. All durations are abstract rounds, never ms.

The standard-library path schedules token counts. Supply a fresh BatchModel
to execute precisely those rows, in exactly those physical pages.
"""
from __future__ import annotations

import argparse
from collections import deque
from dataclasses import asdict, dataclass, replace
import json
from pathlib import Path

from .page_pool import PagePool


@dataclass(frozen=True)
class Request:
    name: str
    arrival: int
    prompt: tuple[int, ...]
    outputs: int
    wait: int | None = None
    observation: tuple[int, ...] = ()
    reply: int = 0
    cancel: int | None = None


@dataclass(frozen=True)
class Config:
    slots: int = 2
    budget: int = 4
    chunk: int = 4
    pages: int = 8
    page: int = 2
    policy: str = 'continuous'
    priority: str = 'decode'
    retain: bool = True
    share: bool = False


def validate(requests, c):
    def positive(x):
        return type(x) is int and x > 0

    if (not isinstance(c, Config) or c.policy not in ('continuous', 'static')
            or c.priority not in ('decode', 'prefill')
            or not all(positive(x) for x in (c.slots, c.budget, c.chunk, c.pages, c.page))
            or type(c.retain) is not bool or type(c.share) is not bool):
        raise ValueError('请检查策略、优先次序、页数、批宽和词元限额')
    seen = set()
    for r in requests:
        if (not isinstance(r, Request) or type(r.name) is not str or not r.name.strip()
                or r.name in seen or type(r.arrival) is not int or r.arrival < 0
                or not positive(r.outputs) or not r.prompt
                or any(type(seq) is not tuple or any(type(t) is not int or not 0 <= t < 64 for t in seq)
                       for seq in (r.prompt, r.observation))
                or (r.cancel is not None and (type(r.cancel) is not int or r.cancel < r.arrival))):
            raise ValueError('请求名须唯一，请检查输入词元、到达、取消时刻及输出长度')
        seen.add(r.name)
        length = len(r.prompt) + r.outputs - 1
        if r.wait is None:
            if r.observation or type(r.reply) is not int or r.reply != 0:
                raise ValueError('单次调用不能提供第二次调用的参数')
        else:
            if type(r.wait) is not int or r.wait < 0 or not positive(r.reply):
                raise ValueError('工具等待须为非负整数，第二次输出数须为正整数')
            length += 1 + len(r.observation) + r.reply - 1
        if length > c.pages * c.page:
            raise ValueError(f'{r.name} 单独执行时容量也不足，至少需要 {(length+c.page-1)//c.page} 页')


def plan(active, budget, chunk, priority):
    """Stable priority within the occupied slots. Each request appears at most once."""
    work = []
    for name, phase, remaining in sorted(active, key=lambda item: item[1] != priority):
        if not budget:
            break
        count = min(budget, remaining, 1 if phase == 'decode' else chunk)
        work.append((name, count))
        budget -= count
    return work


class _Engine:
    def __init__(self, requests, config, model):
        self.c = config
        self.model = model
        self.requests = {r.name: r for r in requests}
        self.pool = PagePool(config.pages, config.page, self.copy)
        self.now = 0
        self.slots = [None]*config.slots
        self.ready = deque()
        self.due = {r.name: r.arrival for r in requests}
        self.held = {}  # in order of entering the tool wait
        self.ids = {}
        self.current = {}
        self.calls = []
        self.frames = []
        self.closed = {}
        self.copies = self.evictions = 0

    def copy(self, source, target, valid):
        if self.model is not None:
            self.model.copy_page(source, target, valid)
        self.copies += 1
        self.events.append(f'写前复制 {source} → {target}（{valid} 项）')

    def release(self, name):
        if self.pool.length(name):
            self.pool.drop(name)
        self.held.pop(name, None)

    def arrive(self):
        t = self.now
        for name, r in self.requests.items():
            if name in self.closed or r.cancel != t:
                continue
            self.due.pop(name, None)
            if name in self.ready:
                self.ready.remove(name)
            if name in self.slots:
                self.slots[self.slots.index(name)] = None
            if name in self.current:
                self.current.pop(name)['cancel'] = t
            self.release(name)
            self.closed[name] = 'cancelled'
            self.events.append(f'{name} 取消')
        for name, r in self.requests.items():
            if self.due.get(name) != t:
                continue
            del self.due[name]
            turn = 2 if name in self.ids else 1
            if turn == 1:
                self.ids[name] = list(r.prompt)
                self.events.append(f'{name} 到达')
            else:
                self.ids[name].extend(r.observation)
                self.events.append(f'{name} 工具返回')
            target = r.outputs if turn == 1 else r.reply
            reserve = (len(self.ids[name])+target-1+self.c.page-1)//self.c.page
            call = dict(name=name, turn=turn, ready=t, admit=None, reserve=reserve,
                        target=target, reused=0, emits=[], tokens=[], finish=None, cancel=None)
            self.current[name] = call
            self.calls.append(call)
            self.ready.append(name)

    def active_reserve(self):
        return sum(self.current[n]['reserve'] for n in self.slots if n is not None)

    def paused_pages(self):
        return sum(len(self.pool.table(n)) for n in self.held)

    def share_prompt(self, name):
        """Only a strictly shorter, already computed part of a first prompt is eligible."""
        prefix = self.ids[name]
        best, source = 0, None
        for n in self.slots:
            if n is None or self.current[n]['turn'] != 1:
                continue
            k = self.pool.length(n)
            if best < k < len(prefix) and k <= len(self.requests[n].prompt) and self.ids[n][:k] == prefix[:k]:
                best, source = k, n
        if source is not None:
            self.pool.fork(source, name)
            self.events.append(f'{name} 共享 {source} 的前 {best} 项')

    def admit(self):
        if self.c.policy == 'static' and any(self.slots):
            return
        while self.ready and None in self.slots:
            name = self.ready[0]
            call = self.current[name]
            # Charge each active sequence up to its current call's declared limit.
            # Even a shared page can later require a private copy.
            promised = self.active_reserve() + call['reserve']
            if promised > self.c.pages:
                self.events.append(f'{name} 等待准入（需预留 {promised} 页）')
                break
            self.held.pop(name, None)
            while promised + self.paused_pages() > self.c.pages:
                victim = next(iter(self.held))
                self.release(victim)
                self.evictions += 1
                self.events.append(f'收回 {victim} 的暂停缓存')
            self.ready.popleft()
            if self.c.share and call['turn'] == 1:
                self.share_prompt(name)
            call.update(admit=self.now, reused=self.pool.length(name))
            self.slots[self.slots.index(None)] = name
            self.events.append(f'{name} 入批（复用 {call["reused"]} 项）')

    def execute(self):
        active = [(n, 'decode' if self.current[n]['emits'] else 'prefill',
                   len(self.ids[n])-self.pool.length(n)) for n in self.slots if n is not None]
        rows, inputs = [], []
        for n, count in plan(active, self.c.budget, self.c.chunk, self.c.priority):
            call = self.current[n]
            start = self.pool.length(n)
            stop = start + count
            self.pool.ensure(n, stop)
            rows.append(dict(name=n, turn=call['turn'], phase='decode' if call['emits'] else 'prefill',
                             start=start, n=count, emit=stop == len(self.ids[n])))
            if self.model is not None:
                inputs.append(dict(name=n, start=start, tokens=tuple(self.ids[n][start:stop]),
                                   table=self.pool.table(n), history=tuple(self.ids[n][:stop])))
        if inputs:
            predictions = self.model.step(inputs)
        else:
            predictions = {}
        return rows, predictions

    def snapshot(self, rows, end):
        self.pool.audit()
        charge = self.active_reserve() + self.paused_pages()
        if not self.c.pages - self.pool.free <= charge <= self.c.pages:
            raise AssertionError('物理页、预留页或暂停页计数出错')
        return dict(start=self.now, end=end, events=self.events.copy(), slots=self.slots.copy(),
                    ready=list(self.ready), waiting=[n for n in self.due if n in self.ids],
                    work=rows, reserved=charge, free=self.pool.free, used=self.c.pages-self.pool.free,
                    tables={n:list(self.pool.table(n)) for n in self.ids if self.pool.length(n)},
                    refs=list(self.pool.refs), after=[])

    def finish(self, frame, predictions):
        for row in frame['work']:
            if not row['emit']:
                continue
            n = row['name']
            call = self.current[n]
            call['emits'].append(self.now)
            # A prediction becomes a KV position only when fed in at the next step.
            token = 0 if self.model is None else predictions[n]
            self.ids[n].append(token)
            if self.model is not None:
                call['tokens'].append(token)
            if len(call['emits']) != call['target']:
                continue
            call['finish'] = self.now
            self.slots[self.slots.index(n)] = None
            del self.current[n]
            r = self.requests[n]
            if r.wait is not None and call['turn'] == 1:
                self.due[n] = self.now + r.wait
                if self.c.retain:
                    self.held[n] = None
                else:
                    self.release(n)
                frame['after'].append(f'{n} 调用工具，留下 {self.pool.length(n)} 项')
            else:
                self.release(n)
                self.closed[n] = 'done'
                frame['after'].append(f'{n} 完成')

    def run(self):
        while len(self.closed) < len(self.requests):
            self.events = []
            self.arrive()
            self.admit()
            rows, predictions = self.execute()
            end = self.now + 1
            if not rows:
                if self.ready or any(self.slots):
                    raise AssertionError('有任务但本轮无法推进')
                future = [r.cancel for r in self.requests.values()
                          if r.name not in self.closed and r.cancel is not None]
                end = min([*self.due.values(), *future], default=self.now)
            frame = self.snapshot(rows, end)
            self.now = end
            self.finish(frame, predictions)
            self.frames.append(frame)
        self.pool.audit()
        if self.pool.free != self.c.pages:
            raise AssertionError('任务结束后仍有未归还的页')
        for call in self.calls:
            times = call['emits']
            call['ttft'] = times[0]-call['ready'] if times else None
            call['max_gap'] = max((b-a for a,b in zip(times,times[1:])), default=None)
        return dict(schema='turnlab/batching/1', config=asdict(self.c),
                    requests=[asdict(r) for r in self.requests.values()],
                    frames=self.frames, calls=self.calls, status=self.closed, end=self.now,
                    rows=sum(w['n'] for f in self.frames for w in f['work']),
                    peak=max((f['used'] for f in self.frames), default=0),
                    copies=self.copies, evictions=self.evictions, free=self.pool.free,
                    model=self.model.stats.copy() if self.model is not None else None)


def run(requests, config=Config(), model=None):
    """One independent run. At a boundary, finish, then cancel, then enqueue."""
    requests = tuple(requests)
    validate(requests, config)
    if model is not None and (model.pages != config.pages or model.page != config.page
                              or model.stats['steps'] or model.stats['copied_pages']):
        raise ValueError('请为本次实验提供容量相同、尚未使用的模型')
    return _Engine(requests, config, model).run()


def example(name):
    if name in ('mixed', 'equal'):
        sizes = [6, 2, 3, 1] if name == 'mixed' else [5, 5, 4, 4]
        return [Request(n, 0, (i,), k) for i, (n,k) in enumerate(zip('ABCD', sizes))], Config(budget=2, chunk=2)
    if name == 'chunk':
        return [Request('A', 0, (1,), 5), Request('B', 1, tuple(range(2,26)), 1)], Config(
            budget=8, chunk=8, pages=16)
    if name in ('solo', 'agent'):
        a = Request('A', 0, (1,2,3), 2, wait=2, observation=(8,9), reply=2)
        if name == 'solo':
            return [a], Config(pages=4)
        return [a, Request('B', 0, (4,5,6,7), 5), Request('C', 1, (10,11,12), 3)], Config(pages=9)
    if name in ('fork', 'cancel'):
        return [Request('A', 0, (1,2,3), 4),
                Request('B', 1, (1,2,3,9), 3, cancel=2 if name == 'cancel' else None)], Config(
                    pages=6, share=True)
    raise ValueError('没有这组实验')


# Pairing is shared between the checked numerical run and both offline readers.
PAIRS = {
    'mixed': ('mixed', dict(policy='static'), {}),
    'equal': ('equal', dict(policy='static'), {}),
    'chunk': ('chunk', dict(priority='prefill'), {}),
    'small': ('chunk', dict(chunk=4), {}),
    'solo': ('solo', dict(retain=False), {}),
    'agent': ('agent', dict(retain=False), {}),
    'tight': ('agent', dict(pages=8), {}),
    'fork': ('fork', dict(share=False), {}),
    'cancel': ('cancel', dict(share=False), {}),
}


def execute(requests, config, *, model=False, verify=False, decoder=None):
    backend = None
    if model or verify or decoder is not None:
        from .batch_model import BatchModel
        backend = BatchModel(config.pages, config.page, verify=verify, decoder=decoder)
    return run(requests, config, backend)


def material():
    cases = {}
    for name, (case, left, right) in PAIRS.items():
        req, c = example(case)
        cases[name] = [run(req, replace(c, **params)) for params in (left, right)]
    return cases


def check(decoder=None):
    """Match scheduled rows to real model inputs and both routes to the same output."""
    stats = dict(runs=0, rows=0, logits=0, max_logits_error=0., max_kv_error=0.)
    for key, pair in material().items():
        requests, _ = example(PAIRS[key][0])
        outputs = []
        for expected in pair:
            result = execute(requests, Config(**expected['config']), verify=True, decoder=decoder)
            data = result['model']
            if (expected['frames'] != result['frames'] or data['checked_rows'] != result['rows']
                    or data['copied_pages'] != result['copies']):
                raise AssertionError(key)
            outputs.append({(r['name'], r['turn']):r for r in result['calls']})
            stats['runs'] += 1
            for field in ('rows', 'logits'):
                stats[field] += data[field]
            for field in ('max_logits_error', 'max_kv_error'):
                stats[field] = max(stats[field], data[field])
        left, right = outputs
        if left.keys() != right.keys():
            raise AssertionError(key + ' 调用集合不同')
        for name, a in left.items():
            b = right[name]
            # The faster route may have emitted more tokens before cancellation.
            k = min(len(a['tokens']), len(b['tokens']))
            if (a['cancel'] != b['cancel'] or a['tokens'][:k] != b['tokens'][:k]
                    or a['cancel'] is None and a['tokens'] != b['tokens']):
                raise AssertionError(f'{key} {name} 输出不一致')
    return stats


def show(data):
    for f in data['frames']:
        work = '  '.join(f"{w['name']}{'预填充' if w['phase']=='prefill' else '解码'}"
                         f"{w['n']}{'↑' if w['emit'] else ''}" for w in f['work'])
        print(f"[{f['start']}, {f['end']})  {work or '空闲'}  用页 {f['used']}  "
              f"含预留 {f['reserved']}  {f['tables']}  " + '，'.join(f['events'] + f['after']))
    for r in data['calls']:
        print(f"{r['name']} 第{r['turn']}次  就绪 {r['ready']}  入批 {r['admit']}  输出时刻 {r['emits']}  "
              f"首词元时延 {r['ttft']}  最大间隔 {r['max_gap']}  取消 {r['cancel']}")
    print(f"结束时刻 {data['end']}  输入位置 {data['rows']}  峰值 {data['peak']} 页  "
          f"收回暂停缓存 {data['evictions']} 次  写前复制 {data['copies']} 次  归还后空闲 {data['free']} 页")
    if data['model']:
        print(data['model'])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--case', choices=sorted({v[0] for v in PAIRS.values()}), default='mixed')
    p.add_argument('--policy', choices=['static', 'continuous'])
    p.add_argument('--priority', choices=['prefill', 'decode'])
    for field in ('slots', 'budget', 'chunk', 'pages', 'page'):
        p.add_argument('--'+field, type=int)
    p.add_argument('--drop', action='store_false', dest='retain', default=None)
    p.add_argument('--share', action=argparse.BooleanOptionalAction, default=None)
    p.add_argument('--weights', type=Path, help='从本课 NPZ 加载训练权重，并运行模型')
    p.add_argument('--model', action='store_true', help='执行两层 NumPy 模型')
    p.add_argument('--verify', action='store_true', help='执行模型并逐位置核对独立计算')
    p.add_argument('--check', action='store_true', help='核对整套教材对照组')
    p.add_argument('--json', action='store_true')
    p.add_argument('--out', type=Path)
    args = p.parse_args()
    changes = {k:v for k,v in vars(args).items() if k in Config.__dataclass_fields__ and v is not None}
    try:
        decoder = None
        if args.weights:
            from .checkpoint import load
            decoder = load(args.weights)
        if args.check:
            if changes or args.model or args.verify or args.case != 'mixed':
                p.error('--check 使用教材全部固定条件')
            result = check(decoder)
        else:
            req, c = example(args.case)
            result = execute(req, replace(c, **changes), model=args.model, verify=args.verify, decoder=decoder)
        if decoder is not None:
            result['checkpoint_sha256'] = decoder.checkpoint_sha256
    except (ValueError, OSError, ImportError) as exc:
        p.error(str(exc))
    body = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    if args.out:
        try:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with args.out.open('x', encoding='utf-8') as stream:
                print(body, file=stream)
        except OSError as exc:
            p.error(str(exc))
    if args.json or args.check:
        print(body)
    else:
        show(result)


if __name__ == '__main__':
    main()
