"""Check the traces against independent greedy predictions and call lifetimes."""
from collections import Counter
from itertools import product
from math import ceil
from random import Random
import unittest

from turnlab.batch_model import BatchModel
from turnlab.batching import Config, Request, run

try:
    import numpy as np
except ImportError:
    np = None
else:
    from turnlab.resume import Decoder, VOCAB


def workload(seed, policy, priority, retain, share, tight):
    rng = Random(seed)
    def ids(n):
        return tuple(rng.randrange(VOCAB) for _ in range(n))

    # The first two prompts agree up to a possible partial-page fork.
    common = ids(3)
    jobs = [Request('A', 0, common+ids(2), rng.randint(1, 3), rng.randrange(5),
                    ids(rng.randrange(3)), rng.randint(1, 2)),
            Request('B', 1, common+ids(1), rng.randint(1, 3))]
    for name in ('C', 'D'):
        arrival = rng.randint(2, 5)
        wait = rng.choice([None, 0, 1, 4])
        cancel = arrival+rng.randrange(5) if name == 'C' else None
        jobs.append(Request(name, arrival, ids(rng.randint(1, 5)), rng.randint(1, 3), wait,
                            ids(rng.randrange(3)) if wait is not None else (),
                            rng.randint(1, 3) if wait is not None else 0, cancel))
    page = rng.randint(1, 4)
    capacities = [ceil((len(r.prompt)+r.outputs+len(r.observation)+r.reply-1)/page) for r in jobs]
    cfg = Config(slots=rng.randint(2, 3), budget=rng.randint(1, 5), chunk=rng.randint(1, 3),
                 pages=max(capacities) if tight else sum(capacities), page=page,
                 policy=policy, priority=priority, retain=retain, share=share)
    return jobs, cfg


def closed(call):
    return call['finish'] if call['finish'] is not None else call['cancel']


@unittest.skipUnless(np is not None, 'Independent decoder checks require NumPy')
class RandomBatches(unittest.TestCase):
    def check_calls(self, jobs, result, seed):
        """Build each context from tokens predicted without paging or batching."""
        decoder = Decoder(seed)
        calls = {(c['name'], c['turn']): c for c in result['calls']}
        self.assertEqual(len(calls), len(result['calls']))
        base, history = {}, {}
        for r in jobs:
            seq, ready, status = r.prompt, r.arrival, 'cancelled'
            for turn, target in enumerate((r.outputs, r.reply), 1):
                if r.cancel is not None and r.cancel <= ready:
                    break
                key = r.name, turn
                call = calls[key]
                base[key] = len(seq)
                self.assertEqual((call['ready'], call['target']), (ready, target))
                if call['admit'] is not None:
                    self.assertLessEqual(ready, call['admit'])
                    self.assertLess(call['admit'], closed(call))
                self.assertEqual(len(call['tokens']), len(call['emits']))
                self.assertLessEqual(len(call['tokens']), target)
                for token in call['tokens']:
                    predicted = int(decoder.full(seq).logits.argmax())
                    self.assertEqual(token, predicted, key)
                    seq += (predicted,)
                history[key] = seq
                if len(call['tokens']) < target:
                    self.assertIsNotNone(r.cancel)
                    self.assertEqual((call['finish'], call['cancel']), (None, r.cancel))
                    break
                self.assertEqual((call['finish'], call['cancel']), (call['emits'][-1], None))
                if r.cancel is not None:
                    self.assertLessEqual(call['finish'], r.cancel)
                if turn == 2 or r.wait is None:
                    status = 'done'
                    break
                seq += r.observation
                ready = call['finish'] + r.wait
            self.assertEqual(result['status'][r.name], status)
        self.assertEqual(set(calls), set(history))
        return calls, base, history

    def check_run(self, jobs, cfg, seed):
        model = BatchModel(cfg.pages, cfg.page, seed, verify=True)
        result = run(jobs, cfg, model=model)
        # A different generated token must not change a fixed-length scheduling trace.
        self.assertEqual(run(jobs, cfg)['frames'], result['frames'])
        calls, base, history = self.check_calls(jobs, result, seed)
        rank = {r.name: i for i, r in enumerate(jobs)}
        cursor = {key: c['reused'] for key, c in calls.items()}
        emitted = {key: [] for key in calls}
        for key, c in calls.items():
            reserve = ceil((base[key]+c['target']-1)/cfg.page)
            self.assertEqual(c['reserve'], reserve)
            if key[1] == 2:
                prior = calls[key[0], 1]
                saved = base[key[0], 1] + prior['target'] - 1
                self.assertIn(cursor[key], (0, saved) if cfg.retain else (0,))
            elif not cfg.share or cfg.policy == 'static':
                self.assertEqual(cursor[key], 0)
            self.assertTrue(0 <= cursor[key] < base[key])

        now = steps = rows = 0
        previous = [None] * cfg.slots
        for index, frame in enumerate(result['frames']):
            self.assertEqual(frame['start'], now)
            # Derive the active set from half-open call lifetimes, not from work rows.
            active = {key[0]: key for key, c in calls.items()
                      if c['admit'] is not None and c['admit'] <= now < closed(c)}
            queue = [key for key, c in calls.items() if c['ready'] <= now < closed(c)
                     and (c['admit'] is None or c['admit'] >= now)]
            queue.sort(key=lambda x: (calls[x]['ready'], rank[x[0]]))
            slots = [n for n in frame['slots'] if n is not None]
            self.assertCountEqual(slots, active.keys())
            incumbents = [n for n in active if calls[active[n]]['admit'] < now]
            expected = [n if n in incumbents else None for n in previous]
            earlier = [active[n] for n in incumbents]
            promised = sum(calls[key]['reserve'] for key in earlier)
            if cfg.policy == 'continuous' or not incumbents:
                for i, occupant in enumerate(expected):
                    if occupant is not None:
                        continue
                    if not queue or promised + calls[queue[0]]['reserve'] > cfg.pages:
                        break
                    key = queue.pop(0)
                    expected[i] = key[0]
                    promised += calls[key]['reserve']
                    if key[1] == 1 and cfg.share:
                        matches = [cursor[old] for old in earlier
                                   if old[1] == 1 and cursor[old] <= base[old] and cursor[old] < base[key]
                                   and history[old][:cursor[old]] == history[key][:cursor[old]]]
                        self.assertEqual(cursor[key], max(matches, default=0))
            self.assertEqual(frame['slots'], expected)
            self.assertEqual(frame['ready'], [key[0] for key in queue])
            waiting = [r.name for r in jobs if r.wait is not None and (r.name, 1) in calls
                       and (finish := calls[r.name, 1]['finish']) is not None and finish <= now < finish+r.wait
                       and (r.cancel is None or now < r.cancel)]
            self.assertCountEqual(frame['waiting'], waiting)

            phase = {n: 'decode' if emitted[active[n]] else 'prefill' for n in slots}
            ordered = [n for choice in (True, False) for n in slots if (phase[n] == cfg.priority) == choice]
            work = frame['work']
            self.assertEqual([w['name'] for w in work], ordered[:len(work)])
            left = cfg.budget
            for w in work:
                name = w['name']
                key = active[name]
                due = base[key] + len(emitted[key])
                count = min(left, due-cursor[key], 1 if phase[name] == 'decode' else cfg.chunk)
                self.assertGreater(count, 0)
                self.assertEqual((w['turn'], w['phase'], w['start'], w['n']),
                                 (key[1], phase[name], cursor[key], count))
                left -= count
                rows += count
                cursor[key] += count
                self.assertEqual(w['emit'], cursor[key] == due)
                if w['emit']:
                    emitted[key].append(frame['end'])
            if left:
                self.assertEqual(len(work), len(slots))
            if work:
                self.assertEqual(frame['end'], now+1)
                steps += 1
            else:
                self.assertFalse(slots or queue)
                future = [c['ready'] for c in calls.values() if c['ready'] > now]
                future.extend(r.cancel for r in jobs if result['status'][r.name] == 'cancelled' and r.cancel > now)
                self.assertEqual(frame['end'], min(future, default=now))
                if frame['end'] == now:
                    self.assertEqual(index, len(result['frames'])-1)

            counts, contents = Counter(), {}
            for name, table in frame['tables'].items():
                key = active.get(name, (name, 1))
                if name not in active:
                    self.assertTrue(cfg.retain and (name in frame['waiting'] or name in frame['ready']))
                    promised += len(table)
                self.assertEqual(len(table), ceil(cursor[key]/cfg.page))
                for logical, p in enumerate(table):
                    self.assertIn(p, range(cfg.pages))
                    counts[p] += 1
                    # Equal physical pages imply the same preceding context and absolute positions.
                    prefix = history[key][:min(cursor[key], (logical+1)*cfg.page)]
                    self.assertEqual(contents.setdefault(p, (logical, prefix)), (logical, prefix))
            for n, key in active.items():
                self.assertEqual(n in frame['tables'], cursor[key] > 0)
            self.assertEqual(frame['refs'], [counts[p] for p in range(cfg.pages)])
            self.assertEqual((frame['used'], frame['free']), (len(counts), cfg.pages-len(counts)))
            self.assertEqual(frame['reserved'], promised)
            self.assertTrue(len(counts) <= promised <= cfg.pages)
            previous, now = frame['slots'], frame['end']

        self.assertEqual(emitted, {key: c['emits'] for key, c in calls.items()})
        self.assertEqual((result['rows'], result['free'], result['end']), (rows, cfg.pages, now))
        stats = result['model']
        self.assertEqual((stats['rows'], stats['checked_rows'], stats['logits']), (rows, rows, rows*VOCAB))
        self.assertEqual((stats['steps'], stats['copied_pages']), (steps, result['copies']))
        return result

    def test_random_arrivals_tool_returns_and_capacity(self):
        cases = product(('continuous', 'static'), ('decode', 'prefill'), (True, False),
                        (True, False), (False, True))
        coverage = Counter()
        for seed, choices in enumerate(cases, 413):
            with self.subTest(seed=seed, config=choices):
                jobs, cfg = workload(seed, *choices)
                result = self.check_run(jobs, cfg, seed)
                coverage.update(copies=result['copies'], evictions=result['evictions'],
                                mixed=sum(len({w['phase'] for w in f['work']}) > 1 for f in result['frames']))
        self.assertGreater(min(coverage.values()), 0)

    def test_cancel_before_arrival_processing_and_after_last_emission(self):
        jobs = [Request('partial', 0, (1, 2), 4, cancel=2), Request('done', 0, (6,), 1, cancel=1),
                Request('never', 2, (5,), 2, cancel=2), Request('tool', 3, (2,), 1, 0, (3,), 1, 4)]
        result = self.check_run(jobs, Config(), 7)
        self.assertEqual(result['calls'][0]['emits'], [1, 2])
        self.assertEqual(result['status']['done'], 'done')
        self.assertEqual(result['status']['tool'], 'cancelled')
        self.assertEqual(result['frames'][-1]['start'], result['frames'][-1]['end'])


if __name__ == '__main__':
    unittest.main()
