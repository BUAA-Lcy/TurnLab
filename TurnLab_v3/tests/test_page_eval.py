"""Independent arithmetic and cache checks for the trained classroom model."""
from collections import Counter
from hashlib import sha256
import json
import unittest

from turnlab import page_task as task
try:
    import numpy as np
except ImportError:
    np = None
else:
    from turnlab import checkpoint as cp, page_eval as ev
    from turnlab.resume import Decoder


class PageQuestions(unittest.TestCase):
    def test_one_holdout_per_position_and_offset_bias(self):
        train, test = map(task.cases, ('train','test'))
        self.assertEqual((len(train),len(test)), (192,32))
        self.assertEqual(sorted(train+test), [(p,i) for p in range(2,9) for i in range(32)])
        self.assertFalse(set(train)&set(test))
        self.assertEqual(Counter(i for p,i in test), Counter(range(32)))
        self.assertEqual([i for p,i in test if p==7], [0,7,14,21,28])
        self.assertEqual([i for p,i in test if p==4], [2,9,16,23,30])
        for p,i in train+test:
            self.assertEqual(task.prompt(p,i), (32,p,33,i,34))
            q,r,stop = task.answer(p,i)
            self.assertTrue(q*p+r==i and 0<=r<p and stop==35)
        self.assertEqual(task.render([32,4,33,16,34,4,0,35]),'页长 4 位置 16 求 4 0 止')

    def test_domain_of_the_questions(self):
        for args in ((1,1),(9,0),(True,1),(4,-1),(3,32),(2,0.0),(2,True)):
            for f in (task.prompt,task.answer):
                with self.assertRaises(ValueError):
                    f(*args)
        with self.assertRaises(ValueError):
            task.cases('unknown')


@unittest.skipUnless(np is not None,'NumPy is required for model checks')
class PageEvaluation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = cp.load()
        cls.pairs = task.cases()
        cls.rows = ev.reference(cls.model,cls.pairs)

    def test_fixed_training_split_and_artifact(self):
        meta = json.loads((cp.EXAMPLE/'training.json').read_bytes())
        self.assertEqual(meta['sha256'],sha256(cp.BUNDLED.read_bytes()).hexdigest())
        trained = list(map(tuple,meta['train_pairs']))
        self.assertEqual(trained,[pair for pair in self.pairs if (pair[1]+3*pair[0])%7])
        self.assertEqual(meta['loss_rows'],[4,5,6])
        self.assertEqual(meta['batch_size'],192)
        self.assertEqual(meta['steps'],240)
        self.assertEqual([row['step'] for row in meta['curve']],[0,10,30,60,120,240])
        self.assertEqual([row['train_exact'] for row in meta['curve']],[0,5,74,189,192,192])
        initial = cp.arrays(Decoder(7))
        self.assertTrue(all(not np.array_equal(w,initial[k]) for k,w in cp.arrays(self.model).items()))

    def test_count_complete_answers_and_first_mistake(self):
        report = ev.score(self.pairs,self.rows)
        self.assertEqual(report['train']['exact'],192)
        self.assertEqual(report['test'],dict(count=32,exact=3,wrong_offset=2,misleading=2,first_wrong=[21,8,0]))
        wrong = []
        for pair, row in zip(self.pairs,self.rows,strict=True):
            p,i = pair
            q,r,stop = ev.choices(row)
            if q*p+r==i and r>=p:
                wrong.append(pair)
            self.assertEqual(stop,35)
        self.assertEqual(wrong,[(5,6),(7,7)])

    def test_teacher_input_and_generated_input_are_distinct(self):
        p,i = 4,16
        seq = task.prompt(p,i)
        q,_,_ = task.answer(p,i)
        row = self.rows[self.pairs.index((p,i))]
        self.assertEqual(ev.choices(row),(3,1,35))
        np.testing.assert_array_equal(self.model.full(seq+(3,)).logits, row[5,:64])
        self.assertGreater(np.max(np.abs(self.model.full(seq+(q,)).logits-row[5,:64])),1)
        result = ev.run_one(self.model,p,i)
        self.assertEqual((result['first_wrong'],result['split']), (0,'test'))
        self.assertEqual([x['cached'] for x in result['steps']],[5,6,7])
        self.assertEqual([x['reused'] for x in result['steps']],[4,4,4])

    def test_paired_generation_preserves_errors(self):
        pairs = [(4,13),(4,16),(7,6),(7,7)]
        rows = self.rows[[self.pairs.index(pair) for pair in pairs]]
        for share,n in [(True,22),(False,28)]:
            s = ev.cached_run(self.model,pairs,rows,share)
            self.assertEqual((s['copies'],s['rows'],s['logits']),(2*share,n,n*64))
        broken = rows.copy()
        broken[0,4,36]=1000
        with self.assertRaises(AssertionError):
            ev.cached_run(self.model,pairs,broken)
        with self.assertRaises(ValueError):
            ev.cached_run(self.model,pairs[:-1],rows[:-1])

    def test_softmax_and_chosen_label_are_separate(self):
        x = np.zeros((7,128),dtype=np.float32)
        x[4,:64] = -3000
        x[4,[3,4]] = 2000
        x[5,1] = 1
        result = ev.inspect_answer(4,13,x)
        self.assertEqual(result['steps'][0]['probability'], .5)
        self.assertEqual(result['steps'][0]['choice'], 3)
        self.assertEqual(result['first_wrong'],2)
        self.assertTrue(result['equation'] and result['offset'])


if __name__ == '__main__':
    unittest.main()
