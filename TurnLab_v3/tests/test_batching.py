"""Paper answers for chapter 8. This file also runs without NumPy."""
from dataclasses import replace
import json
import unittest

from practice import batch_check, batch_solution
from turnlab import batching as b


def execute(name, **kwargs):
    jobs, c = b.example(name)
    return b.run(jobs, replace(c, **kwargs))


class BatchingLesson(unittest.TestCase):
    def test_classroom_pairs(self):
        pairs = b.material()
        self.assertEqual({k: [(r['end'], r['rows']) for r in pair] for k,pair in pairs.items()}, {
            'mixed': [(9,12),(6,12)], 'equal': [(9,18),(9,18)],
            'chunk': [(8,29),(5,29)], 'small': [(7,29),(5,29)],
            'solo': [(7,12),(6,8)], 'agent': [(8,25),(7,21)],
            'tight': [(8,25),(7,21)], 'fork': [(5,12),(4,9)], 'cancel': [(4,9),(4,7)]})
        self.assertEqual(pairs['mixed'][0]['frames'][2]['slots'], ['A',None])
        self.assertEqual(pairs['mixed'][1]['frames'][2]['slots'], ['A','C'])
        self.assertEqual(sum(len(r['frames']) for pair in pairs.values() for r in pair), 116)
        self.assertEqual(sum(r['rows'] for pair in pairs.values() for r in pair), 325)
        json.dumps(pairs, allow_nan=False)

    def test_first_token_and_gaps(self):
        for chunk, parts, gap in [(8,[8]*3,4),(7,[7,7,7,3],1),(6,[6]*4,1),
                                  (5,[5]*4+[4],1),(4,[4]*6,1)]:
            r = execute('chunk', priority='prefill', chunk=chunk)
            self.assertEqual([w['n'] for f in r['frames'] for w in f['work'] if w['name']=='B'], parts)
            a, other = r['calls']
            self.assertEqual((a['ttft'],a['max_gap'],other['ttft'],other['max_gap']), (1,gap,len(parts),None))
        self.assertEqual(execute('chunk')['calls'][0]['emits'], [1,2,3,4,5])
        jobs, c = b.example('chunk')
        jobs[1] = replace(jobs[1], prompt=jobs[1].prompt[:21])
        for priority in ('decode', 'prefill'):
            self.assertEqual(b.run(jobs, replace(c,priority=priority))['calls'][1]['emits'], [4])

    def test_input_history_and_idle_gap(self):
        for retain, first, reused, blocks in [(True,5,4,[3]), (False,6,0,[4,3])]:
            r = execute('solo',retain=retain)
            x, y = r['calls']
            self.assertEqual(x['emits'], [1,2])
            self.assertEqual((y['ready'],y['admit'],y['reused'],y['emits']), (4,4,reused,[first,first+1]))
            idle = r['frames'][2]
            self.assertEqual((idle['start'],idle['end'],idle['used']), (2,4,reused//2))
            self.assertEqual([f['work'][0]['n'] for f in r['frames'][3:]], blocks+[1])
        job = b.Request('A',10**8,(1,),1,0,(),1)
        result = b.run([job])
        self.assertEqual(len(result['frames']), 3)
        self.assertEqual(result['end'], 10**8+2)

    def test_pressure_and_fifo(self):
        for pages, evictions, ttft in [(8,1,3), (9,0,2)]:
            r = execute('agent',pages=pages)
            self.assertEqual(r['evictions'], evictions)
            y = r['calls'][-1]
            self.assertEqual((y['ready'],y['admit'],y['ttft']), (4,5,ttft))
            frame = r['frames'][2]
            self.assertEqual((frame['reserved'],frame['used']), (9-2*evictions,7-2*evictions))
        r = execute('mixed',pages=3)
        self.assertEqual(r['frames'][0]['ready'], ['B','C','D'])
        self.assertEqual(r['calls'][1]['admit'], 6)
        # A candidate that cannot enter must not cost an idle job its prefix.
        jobs = [b.Request('A',0,(1,),1,5,(),1), b.Request('B',0,(1,),4), b.Request('C',1,(3,),3)]
        s = b.run(jobs, b.Config(pages=3))
        self.assertEqual(s['frames'][1]['ready'], ['C'])
        self.assertIn('A', s['frames'][1]['tables'])
        self.assertEqual(s['evictions'], 0)

    def test_prefix_sharing_requires_exact_context(self):
        r = execute('cancel')
        self.assertEqual(r['frames'][1]['tables'], {'A':[0,2], 'B':[0,1]})
        self.assertEqual(r['frames'][2]['tables'], {'A':[0,2,1]})
        self.assertEqual([f['refs'][0] for f in r['frames']], [1,2,1,1])
        self.assertEqual((r['copies'],r['free'],r['calls'][1]['emits']), (1,6,[2]))
        self.assertEqual(execute('cancel',share=False)['calls'][1]['emits'], [])
        jobs, c = b.example('fork')
        for seq in ((1,2,3),(1,2,4,9),(1,2),(3,2,1,9)):
            result = b.run([jobs[0],replace(jobs[1],prompt=seq)],c)
            self.assertEqual(result['calls'][1]['reused'], 0)

    def test_visible_decisions_do_not_depend_on_future_tool_latency(self):
        jobs, c = b.example('agent')
        def past(wait):
            r = b.run([replace(jobs[0],wait=wait),*jobs[1:]],replace(c,pages=8))
            return r['frames'][:4]
        self.assertEqual(past(2), past(20))
        self.assertEqual(past(2)[2]['events'][0], '收回 A 的暂停缓存')

    def test_input_contract(self):
        r = b.Request('A', 0, (0,), 1)
        self.assertEqual(b.run([])['end'], 0)
        self.assertEqual(b.run([replace(r,cancel=0)])['calls'], [])
        for kwargs in (dict(policy='switch'),dict(priority='fifo'),dict(share=0),dict(retain=None),
                       dict(slots=False),dict(budget=-2),dict(chunk=0),dict(page=1.5),dict(pages=0)):
            with self.assertRaises(ValueError):
                b.run([r], b.Config(**kwargs))
        for kwargs in (dict(name=' '),dict(prompt=()),dict(prompt=[0]),dict(prompt=(64,)),
                       dict(arrival=-1),dict(arrival=2,cancel=1),dict(cancel=True),dict(outputs=0),
                       dict(outputs=17),dict(reply=1),dict(wait=-1,reply=2),dict(wait=1),
                       dict(wait=0,reply=16,observation=(1,)),dict(observation=(6,))):
            with self.assertRaises(ValueError):
                b.run([replace(r,**kwargs)])
        with self.assertRaises(ValueError):
            b.run([r,r])

    def test_stable_priority_matches_interview_problem(self):
        for seed in range(500):
            args, expected = batch_check.random_case(seed)
            self.assertEqual(b.plan(*args), expected)
            self.assertEqual(batch_solution.plan(*args), expected)


if __name__ == '__main__':
    unittest.main()
