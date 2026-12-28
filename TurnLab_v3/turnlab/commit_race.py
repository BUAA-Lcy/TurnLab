"""Compare a separate version check with a conditional publication for R57.

One thread drives two SQLite connections in a prescribed order. Each statement
finishes in autocommit mode. No cursor, read snapshot or transaction spans A
and C. The other connection observes committed rows after every event.

This bounds the model to two versions and one publication slot. The results
describe allowed orders, not their probabilities or the fate of a remote RPC.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from itertools import permutations
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from .agent_data import BASE, CASES, SNAPSHOT_ID, STAGES, Window


TASK = SNAPSHOT_ID['revision']
OLD, NEW = CASES['revision']
ORDERS = tuple(''.join(p) for p in permutations('ABCD')
               if p.index('A') < p.index('C') and p.index('B') < p.index('D'))
METHODS = ('split', 'guarded')
FLAGS = ('ever_stale', 'final_stale', 'missed')


def _candidate(window: Window) -> str:
    """Use a fixed proposal from each complete snapshot, independent of ordering."""
    gaps = [now - before for now, before in zip(window.durations_ms, BASE.durations_ms)]
    i = gaps.index(max(gaps))
    if gaps[i] <= 0 or gaps.count(gaps[i]) != 1 or window.indicators[i] <= BASE.indicators[i]:
        raise ValueError('本例需要唯一的正最大增量和支持该结论的核查指标')
    return STAGES[i]


def _state(connection):
    # Exhaust the SELECT so that SQLite finishes the read transaction here.
    row, = connection.execute(
        'SELECT active, visible, answer FROM diagnosis WHERE task = ?', (TASK,)
    ).fetchall()
    return row


def _publish(connection, window, answer, *, guarded):
    # The two experiments differ only in the extra predicate in C. D is
    # guarded in both, and never competes with a third version in this model.
    sql = 'UPDATE diagnosis SET visible = ?, answer = ? WHERE task = ?'
    params = (window.version, answer, TASK)
    if guarded:
        sql += ' AND active = ?'
        params += (window.version,)
    return connection.execute(sql, params).rowcount == 1


def _run(old, new, order, method):
    old.execute('''CREATE TABLE diagnosis (
        task TEXT PRIMARY KEY, active INTEGER NOT NULL,
        visible INTEGER, answer TEXT,
        CHECK ((visible IS NULL) = (answer IS NULL))
    )''')
    old.execute('INSERT INTO diagnosis(task, active) VALUES (?, ?)', (TASK, OLD.version))
    old_answer, new_answer = _candidate(OLD), _candidate(NEW)
    steps = []
    for event in order:
        if event == 'A':
            allowed = _state(old)[0] == OLD.version
            accepted = allowed
            reason = 'current' if allowed else 'outdated'
        elif event == 'B':
            # Activate the new snapshot and invalidate the previous answer
            # together. Even an answer correctly saved before B must expire.
            changed = new.execute(
                '''UPDATE diagnosis SET active = ?, visible = NULL, answer = NULL
                   WHERE task = ? AND active = ?''',
                (NEW.version, TASK, OLD.version),
            )
            accepted = changed.rowcount == 1
            reason = 'advance'
        elif event == 'C':
            # If A already found an obsolete version, C does not attempt SQL.
            accepted = allowed and _publish(old, OLD, old_answer, guarded=method == 'guarded')
            reason = 'published' if accepted else ('guard_rejected' if allowed else 'skipped')
        else:  # D
            accepted = _publish(new, NEW, new_answer, guarded=True)
            reason = 'published'
        if event in ('B', 'D') and not accepted:
            raise RuntimeError(f'{event} 未更新目标行，请核对初始状态和操作顺序')
        reader = new if event in ('A', 'C') else old
        active, visible, answer = _state(reader)
        stale = visible is not None and visible != active
        if stale and accepted and event == 'C':
            reason = 'stale_write'
        steps.append(dict(event=event, active=active, visible=visible, answer=answer,
                          accepted=accepted, reason=reason, stale=stale))
    ever = any(step['stale'] for step in steps)
    final = steps[-1]['stale']
    return dict(steps=steps, ever_stale=ever, final_stale=final, missed=ever and not final)


def replay(order: str, method: str) -> dict:
    """Use a new temporary database per run. Only the two connections share it."""
    if order not in ORDERS or method not in METHODS:
        raise ValueError('顺序必须满足 A 先于 C、B 先于 D，方法限 split 或 guarded')
    with TemporaryDirectory() as folder:
        db = Path(folder) / 'r57.db'
        with (closing(sqlite3.connect(db, isolation_level=None)) as old,
              closing(sqlite3.connect(db, isolation_level=None)) as new):
            return _run(old, new, order, method)


def material() -> dict:
    cases = [dict(order=order, **{m: replay(order, m) for m in METHODS}) for order in ORDERS]
    summary = {m: {k: sum(c[m][k] for c in cases) for k in FLAGS} for m in METHODS}
    return dict(schema='turnlab/commit-race/1', task=TASK, cases=cases, summary=summary)


def verify(report: dict) -> None:
    """Check every observed row using only the order and the version intervals."""
    cases = report['cases']
    if (report['schema'] != 'turnlab/commit-race/1' or report['task'] != 'R57'
            or tuple(c['order'] for c in cases) != ORDERS or len(cases) != 6):
        raise ValueError('需提供 R57 的六种合法顺序')
    for case in cases:
        order = case['order']
        a, b, c, d = map(order.index, 'ABCD')
        for method in METHODS:
            row = case[method]
            race = method == 'split' and a < b < c
            reasons = dict(A='current' if a < b else 'outdated', B='advance', D='published')
            if b < a:
                reasons['C'] = 'skipped'
            elif c < b:
                reasons['C'] = 'published'
            else:
                reasons['C'] = 'stale_write' if race else 'guard_rejected'
            flags = (race, race and d < c, race and c < d)
            if len(row['steps']) != 4 or any(row[k] is not v for k, v in zip(FLAGS, flags)):
                raise ValueError(f'{order} {method} 的过程标记有误')
            for i, step in enumerate(row['steps']):
                # A valid v1 result lives on [C, B). An invalid write remains
                # visible until D, or until the end if D has already happened.
                invalid = race and c <= i and (i < d or d < c)
                visible = 1 if c <= i < b or invalid else (2 if d <= i else None)
                answer = {None: None, 1: 'queue', 2: 'prefill'}[visible]
                accepted = {'A': a < b, 'B': True, 'C': c < b or race, 'D': True}[order[i]]
                if (step['event'] != order[i] or step['reason'] != reasons[order[i]]
                        or type(step['active']) is not int or step['active'] != (1 if i < b else 2)
                        or type(step['visible']) is not type(visible) or step['visible'] != visible
                        or step['answer'] != answer
                        or step['stale'] is not invalid or step['accepted'] is not accepted):
                    raise ValueError(f'{order} {method} 第 {i+1} 步记录有误')
    if report['summary'] != {'split': dict(zip(FLAGS, (2, 1, 1))),
                             'guarded': dict(zip(FLAGS, (0, 0, 0)))}:
        raise ValueError('核对曾经错发、最终错发和只看终态漏检的顺序数')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--order', choices=ORDERS, help='逐步比较一种顺序')
    mode.add_argument('--json', action='store_true', help='输出完整记录')
    mode.add_argument('--verify', action='store_true', help='核对全部状态')
    args = parser.parse_args()
    if args.order:
        for method in METHODS:
            print(method, '事件  当前版本  可见版本  结论  处理')
            for step in replay(args.order, method)['steps']:
                print(' ', step['event'], step['active'], step['visible'] or '空',
                      step['answer'] or '空', step['reason'], sep='    ')
        return
    report = material()
    verify(report)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif args.verify:
        print('Verified 6 SQLite orders, 12 runs and 48 committed observations.')
    else:
        print('方法  曾经错发  最终错发  只看终态漏检')
        for method in METHODS:
            print(method, *('、'.join(c['order'] for c in report['cases'] if c[method][k]) or '无'
                            for k in FLAGS), sep='    ')


if __name__ == '__main__':
    main()
