"""Check host timing boundaries independently of the actual incremental decoder."""
from contextlib import ExitStack
import unittest
from unittest.mock import Mock, patch

torch = None
try:
    import numpy as np
except ImportError:
    np = None
else:
    from turnlab import checkpoint, page_eval, page_task, page_train
    from turnlab import prefix_bench as bench, prefix_device as lab
    try:
        import torch
    except ImportError:
        pass


@unittest.skipUnless(np is not None, '导入设备实验模块需要 NumPy')
class PrefixClockTests(unittest.TestCase):
    def test_split_fences_first_choice_and_end_only_fences_the_batch(self):
        for mode in ('split', 'end'):
            calls = []
            ticks = iter([100, 130, 260] if mode == 'split' else [100, 260])

            def clock():
                calls.append('clock')
                return next(ticks)

            def step(weights, ids, prefix):
                self.assertEqual(prefix, ('k'+ids, 'v'+ids))
                calls.append('step'+ids)
                logits = Mock(shape=(32, 3 if ids == '0' else 1, 64))
                logits.__getitem__ = Mock(return_value=logits)

                def choose(dim, keepdim):
                    self.assertEqual((dim, keepdim), (-1, True))
                    logits.__getitem__.assert_called_once_with((slice(None), -1))
                    calls.append('choose'+ids)
                    return str(int(ids)+1)

                logits.argmax.side_effect = choose
                nxt = str(int(ids)+1)
                return logits, 'k'+nxt, 'v'+nxt

            with patch.object(page_train, 'forward_suffix', step), patch.object(lab, 'time') as timer:
                timer.perf_counter_ns.side_effect = clock
                row, _, kv, tokens = lab._run({}, ('0', ('k0', 'v0')), mode, lambda: calls.append('sync'))
            first = ['sync', 'clock'] if mode == 'split' else []
            self.assertEqual(calls, ['sync', 'clock', 'step0', 'choose0', *first,
                                     'step1', 'choose1', 'step2', 'choose2', 'sync', 'clock'])
            self.assertEqual(row, dict(reuse=2, first_ns=30 if first else None, end_ns=160))
            self.assertEqual((kv, tokens), (('k3', 'v3'), ['1', '2', '3']))

    def test_invalid_mode_and_failed_initial_fence_never_submit(self):
        with patch.object(page_train, 'forward_suffix') as submit:
            with self.assertRaises(ValueError):
                lab._run({}, (None, None), 'other', lambda: None)
            with self.assertRaisesRegex(RuntimeError, 'sync'):
                lab._run({}, (None, None), 'split', Mock(side_effect=RuntimeError('sync')))
            submit.assert_not_called()


@unittest.skipUnless(torch is not None, '前缀生成实验需要 NumPy 和 PyTorch')
class PrefixDeviceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.addClassCleanup(torch.set_num_threads, torch.get_num_threads())
        torch.set_num_threads(1)
        cls.model = checkpoint.load()
        cls.weights = {k: torch.tensor(v) for k, v in checkpoint.arrays(cls.model).items()}
        questions = page_task.cases('test')
        cls.new = [page_task.prompt(*pair) for pair in questions]
        cls.old = [seq[:-1] for seq in cls.new]
        ref = page_eval.reference(cls.model, questions)
        cls.truth = np.concatenate((ref[:, :, :64], ref[:, :, 64:]), axis=1)

    def test_fixed_new_prompts_and_three_kinds_of_history(self):
        for edit, allowed in [('stable', 4), ('position', 2), ('page', 0)]:
            old = [list(t) for t in self.old]
            for seq in old:
                if edit == 'position':
                    seq[3] = (seq[3] - 1) % 32
                if edit == 'page':
                    seq[1] = 8 if seq[1] == 2 else seq[1] - 1
            for keep in (0, 1, 2):
                r = min(2*keep, allowed)
                inputs = lab.prepare(self.weights, 'cpu', old, self.new, keep)
                self.assertEqual(inputs[0].tolist(), [list(t[r:]) for t in self.new])
                self.assertEqual(inputs[1] is None, r == 0)
                for mode in ('split', 'end'):
                    with self.subTest(edit=edit, keep=keep, mode=mode):
                        run = lab._run(self.weights, inputs, mode, lambda: None)
                        self.assertEqual([t.shape for t in run[1]],
                                         [(32, 5-r, 64), (32, 1, 64), (32, 1, 64)])
                        self.assertEqual([t.shape for t in run[2]], [(32, 2, 2, 7, 8)] * 2)
                        actual = lab._check(run, self.truth, r, 'cpu')
                        np.testing.assert_allclose(actual, self.truth[:, r:], atol=3e-5, rtol=3e-5,
                                                   equal_nan=False)
                        np.testing.assert_array_equal(torch.cat(run[-1], 1).numpy(),
                                                      self.truth[:, 4:7].argmax(-1))

    def test_only_retained_slots_own_memory(self):
        full = page_train.forward(self.weights, torch.tensor(self.old))
        with patch.object(page_train, 'forward', return_value=full) as forward:
            _, empty = lab.prepare(self.weights, 'cpu', self.old, self.new, 0)
            self.assertIsNone(empty)
            forward.assert_not_called()
            stored = []
            for keep in (1, 2):
                _, cache = lab.prepare(self.weights, 'cpu', self.old, self.new, keep)
                for original, saved in zip(full[1:], cache, strict=True):
                    self.assertTrue(torch.equal(saved, original[:, :, :, :2*keep]))
                    self.assertTrue(saved.is_contiguous())
                    storage = saved.untyped_storage()
                    self.assertNotEqual(storage.data_ptr(), original.untyped_storage().data_ptr())
                    self.assertEqual(storage.nbytes(), saved.numel() * saved.element_size())
                    stored.append(saved)
            self.assertEqual(len({t.untyped_storage().data_ptr() for t in stored}), 4)

    def test_invalid_or_mixed_reuse_is_rejected_before_prefill(self):
        a, b = self.old[:2]
        new = self.new[:2]
        changed = (*b[:3], (b[3]-1) % 32)
        with patch.object(page_train, 'forward') as forward:
            for old, prompts, keep in [
                    ([], [], 0), ([a], new, 2), ([a, b[:2]], new, 2),
                    ([a, changed], new, 2), ([a, b], [new[0], b], 2),
                    ([a, (64, *b[1:])], new, 0), ([a, b], [new[0], (*b, -1)], 0),
                    ([a, b], new, True)]:
                with self.assertRaises(ValueError):
                    lab.prepare(self.weights, 'cpu', old, prompts, keep)
            forward.assert_not_called()

    def test_timed_path_and_validation_of_all_positions_and_choices(self):
        inputs = lab.prepare(self.weights, 'cpu', self.old, self.new, 2)
        with ExitStack() as stack:
            for op in ('item', 'tolist', 'cpu', 'numpy'):
                stack.enter_context(patch.object(torch.Tensor, op, side_effect=AssertionError(op)))
            run = lab._run(self.weights, inputs, 'split', lambda: None)
        row, scores, kv, selected = run
        lab._check(run, self.truth, 4, 'cpu')

        def reject(s=scores, cache=kv, tokens=selected):
            with self.assertRaises(ValueError):
                lab._check((row, s, cache, tokens), self.truth, 4, 'cpu')

        for wrong_reuse, wrong_device in ((2, 'cpu'), (4, 'cuda')):
            with self.assertRaises(ValueError):
                lab._check(run, self.truth, wrong_reuse, wrong_device)
        reject(s=[scores[0][:, :0], *scores[1:]])
        reject(s=[scores[0].double(), *scores[1:]])
        for i in range(3):
            changed = list(scores)
            changed[i] = changed[i].clone()
            changed[i][0, 0, 0] += 1
            reject(s=changed)
        for i in range(2):
            for pos in (0, 6):
                changed = list(kv)
                changed[i] = changed[i].clone()
                changed[i][0, 0, 0, pos, 0] += 1
                reject(cache=tuple(changed))
        reject(tokens=[selected[0]+1, *selected[1:]])
        reject(tokens=[t.float() for t in selected])
        reject(tokens=[torch.cat(selected, 1)])
        reject(tokens=[t.flatten() for t in selected])

    def test_packing_cannot_hide_a_layer_head_or_vocabulary_layout_error(self):
        inputs = lab.prepare(self.weights, 'cpu', self.old, self.new, 2)
        row, scores, kv, tokens = lab._run(self.weights, inputs, 'end', lambda: None)
        # These cache values have exactly the original flattened component order.
        merged = tuple(t.flatten(1, 2).unsqueeze(1) for t in kv)
        for t, altered in zip(kv, merged, strict=True):
            self.assertTrue(torch.equal(t.flatten(), altered.flatten()))
        for bad_scores, bad_kv in [
                (scores, merged), (scores, kv[:1]), (scores, (*kv, kv[0])),
                (scores, (None, kv[1])), ([s.unflatten(-1, (8, 8)) for s in scores], kv),
                ([scores[0][:1], *scores[1:]], kv)]:
            with self.assertRaises(ValueError):
                lab._check((row, bad_scores, bad_kv, tokens), self.truth, 4, 'cpu')

    def test_capture_checks_each_warmup_and_measured_run(self):
        ref = dict(model=self.model.checkpoint_sha256, questions=bench.QUESTIONS,
                   data=bench.pack(self.truth))
        with patch.object(bench, 'book_reference', return_value=ref), \
                patch.object(lab, '_check', wraps=lab._check) as check:
            data = lab.capture('cpu')
        self.assertEqual(check.call_count, 12 + 144)
        proof = bench.audit(data, ref)
        self.assertEqual(proof['components'], 32 * (14 + 12 + 10) * 64)
        self.assertEqual(proof['choices'], self.truth[:, 4:7].argmax(-1).tolist())


if __name__ == '__main__':
    unittest.main()
