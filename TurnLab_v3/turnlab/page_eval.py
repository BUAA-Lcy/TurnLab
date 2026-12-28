"""Score the fixed page task independently of checking the execution engine."""
import argparse
import json
from pathlib import Path

import numpy as np

from . import batching, checkpoint
from .page_task import answer, cases, prompt, render
from .resume import ATOL, RTOL, VOCAB


def reference(model, questions):
    """Uncached single-request path. One row contains logits, K and V.

    For each prefix, append the prediction only once the prompt has ended.
    The correct answer does not enter the input, even after a mistake.
    """
    records = []
    for page, pos in questions:
        ids = list(prompt(page,pos))
        rows = []
        for end in range(1, 8):
            y = model.full(ids[:end])
            rows.append(np.concatenate([y.logits, y.k[:,:, -1].ravel(), y.v[:,:, -1].ravel()]))
            if end >= 5:
                ids.append(int(y.logits.argmax()))
        records.append(rows)
    return np.asarray(records, dtype=np.float32)


def choices(row):
    return tuple(int(t) for t in row[4:, :VOCAB].argmax(axis=1))


def inspect_answer(page, pos, row):
    target = answer(page,pos)
    got = choices(row)
    q,r,_ = got
    first = next((i for i in range(3) if target[i] != got[i]), None)
    stats = []
    for step, (values, token) in enumerate(zip(row[4:,:VOCAB],got,strict=True)):
        exp = np.exp(values.astype(np.float64)-values.max())
        stats.append(dict(step=step, cached=step+5, choice=token, probability=float(exp[token]/exp.sum()),
                          top=[(int(t),float(values[t])) for t in np.argsort(-values,kind='stable')[:3]]))
    return dict(page=page, pos=pos, split='test' if (page,pos) in cases('test') else 'train',
                prompt=prompt(page,pos), target=target, got=got, first_wrong=first,
                equation=page*q+r == pos, offset=0 <= r < page, steps=stats)


def score(questions, rows):
    items = [inspect_answer(*pair,row) for pair,row in zip(questions,rows,strict=True)]
    counts = {}
    for split in ('train','test'):
        group = [r for r in items if r['split']==split]
        counts[split] = dict(count=len(group), exact=sum(r['first_wrong'] is None for r in group),
                             wrong_offset=sum(not r['offset'] for r in group),
                             misleading=sum(r['equation'] and not r['offset'] for r in group),
                             first_wrong=[sum(r['first_wrong']==s for r in group) for s in range(3)])
    return counts


def cached_run(model, questions, rows, share=True):
    """Two consecutive positions use the same page length, but a different prompt."""
    if len(questions) != len(rows) or len(questions)%2:
        raise ValueError('请提供成对的题目和全量记录')
    cfg = batching.Config(page=2,pages=8,slots=2,budget=4,chunk=3,share=share)
    totals = dict(pairs=0,rows=0,logits=0,copies=0,max_logits_error=0.,max_kv_error=0.)
    for i in range(0,len(questions),2):
        req = [batching.Request(k,j,prompt(*questions[i+j]),3) for j,k in enumerate('AB')]
        result = batching.execute(req, cfg, verify=True, decoder=model)
        for j, call in enumerate(result['calls']):
            if tuple(call['tokens']) != choices(rows[i+j]):
                raise AssertionError(f'{questions[i+j]} 的全量计算和分页贪心输出不同')
        m = result['model']
        totals['pairs'] += 1
        totals['copies'] += result['copies']
        for field in ('rows','logits'):
            totals[field] += m[field]
        for field in ('max_logits_error','max_kv_error'):
            totals[field] = max(totals[field],m[field])
    return totals


def run_one(model, page, pos):
    pair = (page,pos)
    rows = reference(model,[pair])[0]
    result = inspect_answer(page,pos,rows)
    seq = list(result['prompt'])
    snapshot,_,_ = model.pause(seq[:4],page=2)
    for step in range(3):
        # Fixed common prefix. For a growing live KV cache see cached_run.
        trace = model.resume(seq, snapshot)
        expected = rows[len(seq)-1,:VOCAB]
        np.testing.assert_allclose(trace.logits, expected, atol=ATOL, rtol=RTOL, equal_nan=False)
        if int(trace.logits.argmax()) != result['got'][step]:
            raise AssertionError(f'第 {step} 步贪心选择不一致')
        result['steps'][step].update(reused=trace.start,
            max_logits_error=float(np.max(np.abs(trace.logits-expected))))
        seq.append(int(trace.logits.argmax()))
    return result


def run_all(model):
    questions = cases()
    rows = reference(model, questions)
    return dict(scores=score(questions,rows),
                separate=cached_run(model,questions,rows,False),
                shared=cached_run(model,questions,rows,True),
                batch_cases=batching.check(model))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--weights', type=Path, default=checkpoint.BUNDLED)
    parser.add_argument('--page', type=int, help='题面页长，和物理 KV 页容量分别设置')
    parser.add_argument('--pos', type=int)
    parser.add_argument('--verify', action='store_true', help='全量、共享和独立执行全部 224 题')
    parser.add_argument('--out', type=Path)
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()
    if args.verify and (args.page is not None or args.pos is not None):
        parser.error('单题和整套验证请分开运行')
    try:
        model = checkpoint.load(args.weights)
        if args.verify:
            data = run_all(model)
        else:
            data = run_one(model,4 if args.page is None else args.page,13 if args.pos is None else args.pos)
        data['checkpoint_sha256'] = model.checkpoint_sha256
        text = json.dumps(data,allow_nan=False,ensure_ascii=False,indent=2)
        if args.out:
            args.out.parent.mkdir(parents=True,exist_ok=True)
            with args.out.open('x',encoding='utf8') as f:
                print(text, file=f)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if args.verify or args.json:
        print(text)
    else:
        print('留出题' if data['split']=='test' else '训练题',render(data['prompt']))
        for r in data['steps']:
            print(f"第 {r['step']} 步  已写 {r['cached']} 项  选择 {render([r['choice']])}  "
                  f"概率 {r['probability']:.6f}  复用前 {r['reused']} 项后分数最大绝对差 {r['max_logits_error']:.3g}")
        print('模型',render(data['got']),'  正解',render(data['target']))
        print('三项全对' if data['first_wrong'] is None else f"第 {data['first_wrong']} 步首次答错")
        print('等式成立',data['equation'],'  偏移合法',data['offset'])


if __name__ == '__main__':
    main()
