"""Check course construction independently of the numerical and CUDA stacks."""
import copy
import json
from pathlib import Path
import unittest

from tools.catalog import COURSE, compile_catalog, load


class CourseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads((COURSE / "catalog.json").read_text(encoding="utf-8"))

    def test_complete_plans_with_ordered_dependencies(self):
        result = load()
        index = {c["id"]: c for c in result["lessons"]}
        for path in result["paths"]:
            order = path["order"]
            self.assertEqual(len(order), len(set(order)))
            self.assertEqual(path["minutes"], sum(index[k]["minutes"] for k in order))
            for i, k in enumerate(order):
                self.assertTrue(set(index[k]["needs"]) <= set(order[:i]))
            if path["targets"] == ["*"]:
                self.assertEqual(set(order), set(index))

    def test_unreachable_invalid_nodes_also_fail(self):
        for dependencies, reason in [(["01"], "cyclic"), (["unknown"], "unknown")]:
            raw = copy.deepcopy(self.raw)
            raw["lessons"][0]["needs"] = dependencies
            raw["paths"] = []
            with self.assertRaisesRegex(ValueError, reason):
                compile_catalog(raw)

    def test_duplicate_lesson_and_empty_rubric(self):
        raw = copy.deepcopy(self.raw)
        raw["lessons"].append(raw["lessons"][0])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            compile_catalog(raw)
        raw["lessons"].pop()
        raw["lessons"][-1]["rubric"] = []
        with self.assertRaisesRegex(ValueError, "teaching material"):
            compile_catalog(raw)

    def test_experiment_startup_is_explicit(self):
        from unittest.mock import patch
        import start
        import os
        self.addCleanup(os.chdir, os.getcwd())
        with patch("sys.argv", ["start.py", "--study"]), patch("webbrowser.open") as opened, \
                patch("subprocess.run", side_effect=AssertionError("must not launch a benchmark")):
            start.main()
        opened.assert_called_once_with((Path.cwd()/"TurnLab_v3_实验课.html").as_uri())


class ReadingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tools.reading import load_reading
        catalog = load()
        cls.lessons = {c["id"]: c for c in catalog["lessons"]}
        cls.reader = load_reading(catalog)

    def test_book_links_are_reciprocal(self):
        import re
        book = self.reader["book"]
        cards = {k: row["refs"] for k, row in self.reader["rows"].items()}
        cards.update(self.reader["labRefs"])
        expected = sorted((ref, k) for k, refs in cards.items() for ref in refs)
        actual = []
        for ref, group in re.findall(r'<h2 id="(ch\d+-\d+)">[^\n]*?</h2><div class="turnlab-links">(.*?)</div>', book):
            actual.extend((ref, k) for k in re.findall('data-join="([^"]+)"', group))
        self.assertEqual(expected, sorted(actual))
        self.assertEqual(book.count('/* initial-reading-state */null'), 1)
        self.assertNotIn("localStorage.", book)

    def test_missing_section_source_or_card_rejected(self):
        from tools.reading import validate
        rows = list(self.reader["rows"].values())
        for field, bad in (("refs", ["ch99-9"]), ("source", "no-such-source.py"), ("verify", " ")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate([{**rows[0], field: bad}, *rows[1:]], self.lessons, self.reader["titles"])
        with self.assertRaisesRegex(ValueError, "missing book references"):
            validate(rows[1:], self.lessons, self.reader["titles"])
        with self.assertRaisesRegex(ValueError, "repeated"):
            validate(rows+rows[:1], self.lessons, self.reader["titles"])
        # Courses with no relevant section can be intentionally independent.
        independent = {**self.lessons, rows[0]["id"]: {"reading": False}}
        validate(rows[1:], independent, self.reader["titles"])

    def test_reading_launch_does_not_run_experiments(self):
        from unittest.mock import patch
        import os
        import start
        self.addCleanup(os.chdir, os.getcwd())
        with patch("sys.argv", ["start.py", "--reading"]), patch("webbrowser.open") as opened:
            start.main()
        opened.assert_called_once_with((Path.cwd()/"TurnLab_v3_实验课.html").as_uri()+"#reading")


class TextbookTests(unittest.TestCase):
    def test_lesson_structure_and_prior_self_assessments(self):
        from tools.edition import read_lesson
        keys = set()
        for item in load()['lessons']:
            key = item['id']
            chapter = read_lesson(key)
            self.assertEqual(chapter.title, item['title'])
            self.assertTrue(item['objective'].endswith('。'))
            self.assertLess(chapter.text.index('### 例 1'), chapter.text.index('## 本课小结'))
            self.assertEqual(chapter.text.rsplit('\n## ', 2)[1].splitlines()[0], '本课小结')
            for number, exercise in enumerate(chapter.questions, 1):
                self.assertTrue(exercise.question.strip() and exercise.answer.strip())
                self.assertIn(exercise.heading, chapter.text)
                self.assertNotEqual(exercise.hint, exercise.answer)
                keys.add(f'cq{key}-{number}')
        legacy = json.loads((COURSE/'legacy_ratings.json').read_text(encoding='utf-8'))
        self.assertEqual(len(legacy), len(set(legacy.values())))
        self.assertFalse(set(legacy.values()) - keys)

    def test_principle_chapter_prompts(self):
        import re
        from tools.edition import typography
        self.assertIn('.ed-start', typography())
        text = (COURSE/'textbook.html').read_text(encoding='utf-8')
        chapters = re.findall(r'<section class="chapter".*?</section>', text, re.S)
        self.assertEqual(len(chapters), 27)
        for ch in chapters:
            self.assertEqual(ch.count('class="ed-start"'), 1)
            self.assertEqual(ch.count('class="ed-think"'), 1)
            self.assertIn('<summary>分析与解答</summary>', ch)
            self.assertLess(ch.index('class="ed-think"'), ch.index('本章小结</h2>'))
            for example in re.split(r'<h3 class="example">例 [0-9]+　', ch)[1:]:
                first = re.split(r'<h[23]', example)[0]
                self.assertRegex(first, r'<strong>(分析|解)</strong>')
        self.assertEqual(text.count('class="quiz"'), 123)

    def test_guides_reference_real_sections(self):
        from tools.edition import LEVELS, read_lesson
        import re
        seen = set()
        for row in load()['lessons']:
            for ex in read_lesson(row['id']).questions:
                self.assertIn(ex.level, LEVELS)
                self.assertNotIn(ex.hint, seen)
                seen.add(ex.hint)
        text = (COURSE/'textbook.html').read_text(encoding='utf-8')
        for section in re.findall(r'<section class="chapter".*?</section>', text, re.S):
            targets = {ref for ref, title in re.findall(
                r'<h2 id="([^"]+)"><span>.*?</span>(.*?)</h2>', section)
                if title not in ('本章小结', '习题')}
            tips = re.findall(
                r'<div class="ed-problem" data-level="(.*?)">.*?<details class="ed-hint">'
                r'<summary>提示</summary><div>([^<>]+)</div></details>'
                r'<a class="ed-review" href="#([^"]+)"', section, re.S)
            self.assertEqual(len(tips), section.count('class="quiz"'))
            for level, hint, ref in tips:
                self.assertIn(level, LEVELS)
                self.assertTrue(hint.strip())
                self.assertNotIn(hint, seen)
                self.assertIn(ref, targets)
                seen.add(hint)

    def test_guide_validation_rejects_invalid_metadata(self):
        from unittest.mock import patch
        from tools.edition import read_lesson
        sample = (COURSE/'00.md').read_text(encoding='utf-8')
        for broken in ('[[guide:基础|本课小结|', '[[guide:未知|研究对象与实验假设|', ''):
            raw = sample.replace('[[guide:基础|研究对象与实验假设|', broken, 1)
            with patch.object(Path, 'read_text', return_value=raw), self.assertRaises(ValueError):
                read_lesson('00')


class MatrixLessonTests(unittest.TestCase):
    def test_handout_examples_match_program_and_exercise(self):
        """The same four matrices are used in the printed lesson and both readers."""
        from turnlab.gemm import EXAMPLES
        from practice.gemm_check import fixed
        path = COURSE.parent / 'docs/从内积到分块矩阵乘法.md'
        matrices = []
        for paragraph in path.read_text(encoding='utf-8').split('\n\n'):
            if not paragraph.startswith(('| A 的行号 |', '| B 的行号 |')):
                continue
            rows = []
            for line in paragraph.splitlines()[2:]:
                cells = line.replace('−', '-').replace('**', '').strip('|').split('|')
                self.assertEqual(int(cells[0]), len(rows))
                rows.append([int(x) for x in cells[1:]])
            matrices.append(rows)
        self.assertEqual(len(matrices), 4)
        cases = fixed()
        for i, name in enumerate(('basic', 'edge')):
            self.assertEqual(tuple(matrices[2*i:2*i+2]), EXAMPLES[name])
            self.assertEqual(next(cases)[1:3], EXAMPLES[name])

    def test_correct_product_with_extra_reads_is_rejected(self):
        from practice.gemm_check import fixed, judge
        from practice.gemm_solution import blocked

        def reread(a, b, block, depth):
            answer = blocked(a, b, block, depth)
            _ = b[1][0]  # Even an actual zero is a read.
            return answer

        with self.assertRaisesRegex(SystemExit, '多读了 1 个数'):
            judge(reread, *next(fixed()))


class ReceiptLessonTests(unittest.TestCase):
    def test_tables_refer_to_the_archived_run(self):
        """The printed timestamps belong to this recording, not to a future run."""
        from turnlab.common import read
        text = (COURSE.parent / 'docs/从工具回执到结论发布.md').read_text(encoding='utf-8')
        book = (COURSE / 'textbook.html').read_text(encoding='utf-8')
        run = read(COURSE.parent / 'examples/receipts.json')['runs']['after']
        times = {}
        for n, kind in [(2, 'tool_start'), (6, 'supersede'), (9, 'cancelled'),
                        (24, 'commit'), (25, 'stale_dropped')]:
            row = run['trace'][n-1]
            self.assertEqual(row['event'], kind)
            if 'tool' in row:
                self.assertEqual(row['tool'], 'queue')
            times[n] = row['t_ms']
            self.assertIn(f'| {n} | {times[n]:.4f} |', text)
            if n >= 9:
                self.assertIn(f'<td>{n}</td><td>{times[n]:.4f}</td>', book)
        for n in (9, 24):
            for document in (text, book):
                self.assertIn(f'{times[25]-times[n]:.4f} ms', document)
        self.assertIn(f"{run['drain_ms']:.4f} ms", text)

    def test_each_written_order_matches_every_observed_version(self):
        from turnlab.commit_race import material
        docs = COURSE.parent / 'docs'
        text = (docs / '从工具回执到结论发布.md').read_text(encoding='utf-8')
        lab = (docs / '回执与条件提交实验.md').read_text(encoding='utf-8')
        for case in material()['cases']:
            order = case['order']
            def versions(method):
                return ''.join(str(row['visible'] or '-') for row in case[method]['steps'])
            split = versions('split')
            table = ' | '.join(split.replace('-', '—'))
            self.assertIn(f'| {order} | {table} |', text)
            self.assertIn(f"| {order} | `{split}` | `{versions('guarded')}` |", lab)


class LeaseLessonTests(unittest.TestCase):
    def test_waiting_tables_and_numbered_answers(self):
        from turnlab import lease
        docs = COURSE.parent / 'docs'
        text = (docs / '取消请求后哪一页可以再用.md').read_text(encoding='utf-8')
        book = (COURSE / 'textbook.html').read_text(encoding='utf-8')
        for p, need in [(3, 1), (4, 1), (3, 2)]:
            x, y = [lease.experiment(p, 1, need, k) for k in ('held', 'barrier')]
            self.assertIn(f"| {p} | {need} | {x['wait']} | {y['wait']} |", text)
            cells = ''.join(f'<td>{v}</td>' for v in (p, need, x['admit'], y['admit']))
            self.assertIn(f'<tr>{cells}</tr>', book)
        fourth = text.split('## 参考解答')[1].strip().splitlines()[3]
        for k in ('held', 'barrier'):
            result = lease.experiment(4, 2, 2, k)
            self.assertIn(str(result['frames'][result['admit']]['tables']['C']), fourth)
            self.assertIn(f"等待 {result['wait']} 格", fourth)

    def test_tensors_and_slot_diagrams_show_the_same_values(self):
        from turnlab import lease, lease_device
        from turnlab.common import read
        manual = (COURSE.parent / 'docs/取消与物理页回收实验.md').read_text(encoding='utf-8')
        for device in ('cpu', 'mps'):
            run = read(COURSE.parent / f'examples/lease-{device}.json')
            lease_device.verify(run)
            self.assertEqual(run['device'], device)
            columns = []
            for i, name in [(5, 'A'), (7, 'B'), (8, 'C')]:
                values = []
                for k in lease_device.METHODS:
                    frames = lease.experiment(3, 1, 1, k)['frames']
                    self.assertEqual(run[k]['values'][name], frames[i]['observed']['values'])
                    self.assertEqual(run[k]['after_drop']['refs'], frames[3]['refs'])
                    values.append(f"{run[k]['outputs'][name]:.6f}".rstrip('0').rstrip('.'))
                columns.append('，'.join(values))
            line = f"| {device.upper()}（{run['hardware']}） | " + ' | '.join(columns) + ' |'
            self.assertIn(line, manual)



class StreamLessonTests(unittest.TestCase):
    def test_five_cards_and_examples(self):
        import re
        from turnlab import streams
        text = (COURSE.parent / 'docs/两次读取应该等哪一个事件.md').read_text()
        example = text.split('### 例 1')[1].split('## 二')[0]
        orders = []
        for line in example.splitlines():
            if line.startswith('| 第 '):
                place = int(line.split()[2])
                row = re.findall('[XYEFW]{5}', line)
                self.assertTrue(row)
                for order in row:
                    self.assertEqual(order.index('X') + 1, place)
                orders += row
        c = streams.scenario()
        self.assertCountEqual(c['orders'], orders)
        table = re.findall(r'^\| ([XYEFW]{5}) \| ([XYEFW]+) \| ([37]) \| 否 \|$', text, re.M)
        self.assertEqual(len(table), 3)
        for o, prefix, x in table:
            self.assertEqual(o[:c['release'][o]], prefix)
            self.assertNotIn('X', prefix)
            self.assertEqual(streams.replay(o)[0], int(x))
        answers = text.split('## 参考解答')[1].strip().splitlines()
        self.assertEqual(len(answers), 6)
        c = streams.scenario(early=True, wait='EF')
        self.assertCountEqual(re.findall('[XYEFW]{5}', answers[3]),
                              [o for o in c['orders'] if 7 in streams.replay(o)])

    def test_manual_and_device_methods(self):
        from turnlab import streams, stream_device
        text = (COURSE.parent / 'docs/执行流与事件实验.md').read_text()
        cases = streams.material()['cases']
        rows = [cases[i] for i in (0, 1, 4, 13)]
        self.assertIn('、'.join(str(len(c['orders'])) for c in rows) + ' 种', text)
        self.assertIn('、'.join(str(c['wrong']) for c in rows) + ' 种', text)
        for device in ('cpu', 'mps'):
            record = stream_device.load(COURSE.parent / f'examples/streams-{device}.json')
            self.assertEqual(record['device'], device)
            for method, row in zip(('direct','join'), rows[1:3], strict=True):
                self.assertEqual(record[method]['required'], list(row['wait']))
                self.assertEqual(record[method]['wait_e'], row['join'])
                self.assertTrue(all(row['paths'].values()))
                self.assertEqual(row['wrong'], 0)


class SyncLessonTests(unittest.TestCase):
    docs = COURSE.parent / 'docs'

    @staticmethod
    def numbers(text):
        """Read signed numbers, including nanoseconds grouped in threes."""
        import re
        text = re.sub(r'(?<=\d)[ \u202f\xa0,]+(?=\d{3}(?!\d))', '', text)
        return [float(v) for v in re.findall(r'[-+]?\d+(?:\.\d+)?', text.replace('−', '-'))]

    def assert_sequence(self, text, values):
        numbers = self.numbers(text)
        self.assertTrue(any(numbers[i:i+len(values)] == values for i in range(len(numbers))),
                        (values, numbers))

    def activity(self, key, number):
        import re
        from tools.edition import read_lesson
        section = re.split(r'(?m)^##\s+', read_lesson(key).text)[number]
        self.assertRegex(section, r'\[[^]]+\]\([^)]*#streams-time\)')
        return section.split('#streams-time', 1)[1]

    def test_six_answers_and_model_verification_command(self):
        import re
        text = (self.docs / '完成、发现与归还.md').read_text(encoding='utf-8')
        body, answers = re.split(r'(?m)^##\s+参考解答\s*$', text)
        self.assertRegex(body, r'python3?\s+-m\s+turnlab\.sync_model\s+--verify\b')
        item = re.compile(r'^\s*[(（]?(\d+)[.、．)）]\s*(\S.*)$', re.M)
        questions = item.findall(body)[-6:]
        solutions = item.findall(answers)
        self.assertEqual([int(n) for n, _ in questions], list(range(1, 7)))
        self.assertEqual([int(n) for n, _ in solutions], list(range(1, 7)))
        for (_, question), (_, solution) in zip(questions, solutions, strict=True):
            self.assertNotEqual(question, solution)

    def test_sync_links_and_two_timelines_in_lesson_09(self):
        from tools.reading import SUPPLEMENTS
        from turnlab import sync_model
        for ref in ('ch9-1', 'ch14-2', 'ch16-4'):
            with self.subTest(ref=ref):
                self.assertIn('streams-time', [target for target, label in SUPPLEMENTS[ref] if label.strip()])
        text = self.activity('09', 1)
        a, b = (sync_model.schedule(phase=p)['poll'] for p in (0, 2))
        self.assert_sequence(text, a['checks'])
        self.assert_sequence(text, b['checks'])
        self.assertEqual(a['drain'], b['drain'])
        self.assert_sequence(text, [a['release'], b['release'], a['reuse'], b['reuse'], a['drain']])

    def test_printed_times_are_paired_within_each_recorded_round(self):
        from statistics import median
        from turnlab import sync_bench
        text = (self.docs / '完成、发现与归还.md').read_text(encoding='utf-8')
        printed = self.numbers(text)
        data = sync_bench.load(COURSE.parent / 'examples/sync-mps.json')
        self.assertEqual(data['device'], 'mps')
        paired = self.activity('07', 3)
        endpoints = self.activity('17', 6)
        # The four methods occur in a different order in each block.
        rounds = [{r['method']: r for r in block['runs']}
                  for block in data['blocks'] if block['z_steps'] == 32]
        self.assertEqual(len(rounds), 24)
        for field in ('release_ns', 'reuse_ns', 'drain_ns'):
            with self.subTest(field=field):
                a = [r['all'][field] for r in rounds]
                b = [r['direct'][field] for r in rounds]
                delta = [x-y for x, y in zip(a, b, strict=True)]
                self.assertEqual(sync_bench.compare(data, 32, field, 'direct')['delta'], delta)
                self.assertIn(delta[0], printed)
                self.assertIn(round(median(delta)/1e6, 4), printed)
                if field in ('release_ns', 'reuse_ns'):
                    self.assert_sequence(endpoints, [v/1e6 for v in (a[0], b[0], delta[0])])
                if field == 'release_ns':
                    self.assert_sequence(paired, [a[0], b[0], delta[0]])
                    self.assert_sequence(paired, sorted(delta)[11:13])
                    for middle in sorted(delta)[11:13]:
                        self.assertIn(middle, printed)
                    marginal = median(a) - median(b)
                    self.assertNotEqual(marginal, median(delta))
                    self.assertIn(round(marginal/1e6, 4), printed)
                    self.assert_sequence(paired, [round(t/1e6, 4) for t in (median(delta), marginal)])

    def test_three_replications_match_the_narrative(self):
        from turnlab import sync_bench
        root = COURSE.parent / 'examples'
        sample = sync_bench.load(root / 'sync-mps.json')
        numbers = self.numbers((self.docs / '完成、发现与归还.md').read_text(encoding='utf-8').split('同一台机器又')[1].split('。书中')[0])
        copies = [sync_bench.load(root / f'sync-repeat/mps-{i}.json') for i in range(1, 4)]
        for trial in copies:
            for k in sample.keys() - {'blocks'}:
                self.assertEqual(sample[k], trial[k])
        self.assertEqual(len({str(d['blocks']) for d in [sample, *copies]}), 4)
        recorded = [round(sync_bench.compare(d, 32, field)['paired']/1e6, 4)
                    for field in ('release_ns','drain_ns') for d in copies]
        self.assertEqual(numbers, recorded)

    def test_previous_exercise_continues_into_the_polling_model(self):
        import re
        from turnlab import sync_model
        text = (self.docs / '两次读取应该等哪一个事件.md').read_text(encoding='utf-8')
        last = re.search(r'(?m)^6[.、．)）]\s*(.+)$', text.split('## 参考解答')[1])[1]
        # Exercise 6 gives X, Y and Z durations 4, 9 and 6. With an even
        # polling grid, the first discovery is one tick later than readiness.
        rows = sync_model.schedule(x=4, y=9, z=6, period=2, phase=0)
        self.assertEqual({rows[k]['release'] for k in ('all', 'direct', 'join')}, {9})
        self.assertEqual(rows['poll']['checks'], [0, 2, 4, 6, 8, 10])
        self.assertEqual(self.numbers(last), [rows['direct']['release'], rows['poll']['release']])


class PrefixLessonTests(unittest.TestCase):
    manual = COURSE.parent / 'docs/留下两页，能少算多少.md'

    def test_prefix_tables_follow_the_same_three_prompts(self):
        import re
        from tools.edition import read_lesson
        from turnlab import page_task, prefix_plan
        book = (COURSE / 'textbook.html').read_text(encoding='utf-8')

        def rows(ref):
            section = book.split(f'<h2 id="{ref}">')[1].split('<h2 ')[0]
            for row in re.findall(r'<tr>(.*?)</tr>', section, re.S):
                cells = re.findall(r'<td\b[^>]*>(.*?)</td>', row, re.S)
                yield [re.sub(r'<[^>]+>|\s+|[，,]', '', c) for c in cells]

        prompts, costs = list(rows('ch7-1')), list(rows('ch27-7'))
        cases = prefix_plan.groups()
        for name, case in cases.items():
            with self.subTest(edit=name):
                p = prefix_plan.plan(**case, keep=2)
                prompt = page_task.render(case['new']).replace(' ', '')
                self.assertIn([prompt, str(p['common']), str(p['reused']), str(p['prefill'])], prompts)
                self.assertIn([str(p[k]) for k in ('reused', 'rows', 'pairs', 'dense')], costs)

        # The timing exercise keeps the input fixed, unlike the three edited prompts.
        section = re.split(r'(?m)^##\s+', read_lesson('09').text)[4]
        table = re.findall(r'(?m)^\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|$', section)
        for keep in range(3):
            p = prefix_plan.plan(**cases['stable'], keep=keep)
            self.assertIn(tuple(str(p[k]) for k in ('reused', 'prefill', 'rows')), table)

    def test_six_sections_lead_to_prefix_experiment(self):
        import re
        from tools.edition import read_lesson
        from tools.reading import load_reading
        book = load_reading(load())['book']
        for ref in ('ch7-1', 'ch9-3', 'ch27-7'):
            with self.subTest(ref=ref):
                links = book.split(f'<h2 id="{ref}">')[1].split('</div>', 1)[0]
                self.assertIn('data-supplement="prefix"', links)
        for key, number in (('05', 3), ('09', 4), ('18', 5)):
            with self.subTest(lesson=key, section=number):
                section = re.split(r'(?m)^##\s+', read_lesson(key).text)[number]
                self.assertRegex(section, r'\[[^]]+\]\(\.\./TurnLab_v3_实验课\.html#prefix\)')

    def test_six_matching_exercises_and_both_verification_commands(self):
        import re
        text = self.manual.read_text(encoding='utf-8')
        for module in ('prefix_plan', 'prefix_bench'):
            self.assertRegex(text, rf'python3?\s+-m\s+turnlab\.{module}\s+--verify\b')
        _, exercise_title, exercises, answer_title, answers = re.split(
            r'(?m)^##[ \t]+(课后练习|参考解答)[ \t]*$', text)
        self.assertEqual((exercise_title, answer_title), ('课后练习', '参考解答'))
        item = re.compile(r'^[ \t]*[(（]?(\d+)[.、．)）][ \t]*(\S.*)$', re.M)
        questions, solutions = (item.findall(s.split('\n## ')[0]) for s in (exercises, answers))
        for rows in (questions, solutions):
            self.assertEqual([int(n) for n, _ in rows], list(range(1, 7)))
        for (_, question), (_, answer) in zip(questions, solutions, strict=True):
            self.assertNotEqual(question, answer)

    def test_printed_endpoints_and_paired_differences_by_clock(self):
        from statistics import median
        from turnlab import prefix_bench
        text = self.manual.read_text(encoding='utf-8')
        printed = SyncLessonTests.numbers(text)
        ref = prefix_bench.book_reference()
        for device in ('cpu', 'mps'):
            data = json.loads((COURSE.parent / f'examples/prefix-{device}.json').read_text(encoding='utf-8'))
            proof = prefix_bench.audit(data, ref)
            self.assertEqual(data['device'], device)
            self.assertIn(proof['components'], printed)
            self.assertRegex(text, rf"\b{proof['exact']}\s*/\s*{len(ref['questions'])}\b")
            for mode in (('end',) if device == 'cpu' else ('split', 'end')):
                with self.subTest(device=device, mode=mode):
                    times = [{r['reuse']: r['end_ns'] for r in b['runs']}
                             for b in data['blocks'] if b['mode'] == mode]
                    self.assertEqual(len(times), 24)
                    delta = [t[0] - t[4] for t in times]
                    self.assertEqual(prefix_bench.compare(data, 4, mode)['delta'], delta)
                    self.assertIn(round(median(delta) / 1e6, 4), printed)
                    if device == 'mps' and mode == 'end':
                        for reused in (0, 4):
                            self.assertIn(times[0][reused], printed)


    def test_edit_example_checks_task_answer_separately_from_model_agreement(self):
        from turnlab import prefix_edit, page_task
        text = (COURSE.parent / 'docs/留下两页，能少算多少.md').read_text(encoding='utf8')
        example = text.split('### 例 5')[1].split('## 四')[0]
        for device in ('cpu','mps'):
            rows = prefix_edit.load(COURSE.parent / f'examples/prefix-edit-{device}.json')['rows']
            for r in rows:
                self.assertIn((r['page'],r['old']),page_task.cases('train'))
                self.assertIn((r['page'],r['new']),page_task.cases('test'))
                self.assertEqual(r['stale_path'],r['old']//r['page'])
                self.assertEqual(r['stale_path']==r['target'], r['new']%r['page']!=0)
            counts = [sum(r['outside']>0 for r in rows),
                      sum(r['correct_path']==r['stale_path'] for r in rows),
                      sum(r['correct_path']==r['target'] for r in rows),
                      sum(r['stale_path']==r['target'] for r in rows)]
            self.assertEqual(counts,[32,16,11,21])
            for n in counts:
                self.assertIn(f'| {n} / 32 |',example)
            if device == 'mps':
                for field in ('reference','observed'):
                    self.assertIn(f"{rows[7][field]:.5f}".replace('-','−'),example)


class PrestudyTests(unittest.TestCase):
    """Recompute both answers and the two misconceptions from each printed table."""

    @classmethod
    def setUpClass(cls):
        from tools import prestudy
        from tools.reading import sections
        cls.titles = sections((COURSE / 'textbook.html').read_text(encoding='utf-8'))
        cls.topics = {t['slug']: t for t in prestudy.material(cls.titles)}

    def check_pair(self, slug, answers, mistakes):
        questions = self.topics[slug]['questions']
        self.assertEqual(tuple(q['key'] for q in questions), answers, slug)
        self.assertEqual(tuple(q['error'] for q in questions), mistakes, slug)

    def test_addresses_transfer_and_matrix(self):
        from fractions import Fraction

        header, *rows = self.topics['offset']['table']
        locations = {label: (int(row[0]), col)
                     for row in rows for col, label in enumerate(row[1:])}
        width = len(header) - 1

        def address(label, padding=0):
            row, col = locations[label]
            return row * (2 * width + padding) + 2 * col

        self.assertEqual(address('甲'), 0)
        self.check_pair('offset', (address('戊'), address('己', 2)), (address('戊') // 2, address('己')))

        # At decimal rates a GB/s is exactly one MB/ms.
        def time_ms(rate):
            number, unit = rate.split()
            return Fraction(600 * {'GB/s': 1, 'Gb/s': 8}[unit], int(number))

        a, b = map(time_ms, self.topics['rate']['table'][1][1:])
        self.check_pair('rate', (a, b - a), (a * 8, b))

        a = [[int(n) for n in row[1:]] for row in self.topics['dot']['table'][1:]]
        b = list(zip(*a, strict=True))

        def dot(x, y):
            return sum(i * j for i, j in zip(x, y, strict=True))

        ab = dot(a[0], a[1])
        self.check_pair('dot', (ab, dot(b[0], b[1])), (dot(a[0], a[0]), ab))

    def test_attention_and_cached_pages(self):
        from fractions import Fraction
        from turnlab import page_task, prefix_plan

        exp, values = [[Fraction(x) for x in row[1:]] for row in self.topics['weight']['table'][1:]]
        numerator = sum(e * v for e, v in zip(exp, values, strict=True))
        half = [e / 2 for e in exp]
        scaled = sum(e * v for e, v in zip(half, values, strict=True)) / sum(half)
        self.check_pair('weight', (numerator / sum(exp), scaled), (numerator, numerator / 2 / sum(exp)))

        labels, spans = self.topics['pages']['table']
        pages = []
        for label, span in zip(labels[1:], spans[1:], strict=True):
            start, end = map(int, span.split('至'))
            self.assertEqual(start, len(pages))
            self.assertEqual(end - start + 1, 4)
            pages.extend([int(label)] * 4)
        self.assertEqual(pages, [page_task.answer(4, i)[0] for i in range(len(pages))])
        self.check_pair('pages', (pages[7], len(set(pages[:9]))), (len(set(pages[:8])), pages[8]))

        old, new = [[ord(x) for x in row[1:]] for row in self.topics['reuse']['table'][1:]]
        edited = prefix_plan.plan(old, new, page=2, keep=2, outputs=1)
        unchanged = prefix_plan.plan(old, old, page=2, keep=2, outputs=1)
        self.check_pair('reuse', (edited['reused'], unchanged['prefill']),
                        (edited['common'], len(old) - unchanged['saved']))

    def test_waiting_and_estimation(self):
        from fractions import Fraction

        a, b, c = map(int, self.topics['paths']['table'][1][1:])
        elapsed = max(a, b) + c
        shorter = max(a, 2) + c
        self.check_pair('paths', (elapsed, elapsed - shorter), (a + b + c, b - 2))

        start, ready, read = map(int, self.topics['arrival']['table'][1][1:])
        poll = next(t for t in range(0, ready + 6, 6) if t >= ready)
        self.check_pair('arrival', (ready - start, poll - ready), (read - start, read - ready))

        times, probabilities = [[Fraction(x) for x in row[1:]] for row in self.topics['mean']['table'][1:]]
        self.assertEqual(sum(probabilities), 1)
        expected = sum(t * p for t, p in zip(times, probabilities, strict=True))
        # The update weight is specified independently of the probability of a slow call.
        updated = 8 * Fraction(3, 4) + times[1] * Fraction(1, 4)
        self.check_pair('mean', (expected, updated), (sum(times) / len(times), expected))

    def test_ranks_paired_differences_and_transitions(self):
        from statistics import median
        from turnlab.common import quantile

        values, counts = self.topics['rank']['table']
        sample = [int(v) for v, n in zip(values[1:], counts[1:], strict=True) for _ in range(int(n))]
        self.assertEqual(len(sample), 20)
        p95 = quantile(sample, .95)
        self.check_pair('rank', (p95, quantile(sample + [40], .95)), (max(sample), p95))

        a, b = [[int(x) for x in row[1:]] for row in self.topics['paired']['table'][1:]]
        difference = median(a) - median(b)
        paired = median(i - j for i, j in zip(a, b, strict=True))
        self.check_pair('paired', (difference, paired), (paired, difference))

        labels, *rows = self.topics['switch']['table']
        cases = [(row[0], col) for row in rows for col, count in zip(labels[1:], row[1:], strict=True)
                 for _ in range(int(count))]
        self.assertEqual(len(cases), 20)
        net = sum(b == '按时' for a, b in cases) - sum(a == '按时' for a, b in cases)
        changed = sum(a != b for a, b in cases)
        improved = cases.count(('超时', '按时'))
        self.check_pair('switch', (net, changed), (improved, net))

    def test_preparatory_links_and_paper_answers(self):
        from html import escape
        from tools import prestudy

        targets = {
            'offset': ('ch1-3', '17'), 'rate': ('ch1-4', '17'), 'dot': ('ch3-1', '01'),
            'weight': ('ch6-2', '01'), 'pages': ('ch7-3', '02'), 'reuse': ('ch7-1', '05'),
            'paths': ('ch14-2', '04'), 'arrival': ('ch9-1', '13'), 'mean': ('ch10-2', '13'),
            'rank': ('ch9-1', '09'), 'paired': ('ch9-3', '14'), 'switch': ('ch13-2', '14'),
        }
        self.assertEqual({slug: (t['section'], t['lesson']) for slug, t in self.topics.items()}, targets)
        for slug, t in self.topics.items():
            with self.subTest(slug=slug):
                ref, lesson = targets[slug]
                self.assertEqual(t['book'], self.titles[ref])
                lines = (COURSE / f'{lesson}.md').read_text(encoding='utf-8').splitlines()
                headings = [line[3:] for line in lines if line.startswith('## ')]
                index = headings.index(t['heading']) + 1
                self.assertEqual(t['target'], f'c{lesson}s{index}')
                self.assertEqual(t['lab'], f'{lesson}.{index}　{t["heading"]}')
                paper = prestudy.static([t])
                for anchor in (ref, t['target']):
                    self.assertIn(f'href="#{anchor}"', paper)
                for q in t['questions']:
                    self.assertIn(escape(q['ask']), paper)
                    self.assertIn(escape(q['solution']), paper)

    def test_reject_invalid_topics_tables_and_keys(self):
        from tools import prestudy

        item = prestudy.PAIRS[0]
        with self.assertRaises(ValueError):
            prestudy.material(self.titles, [item, item])
        for field, value in [('slug', 'a/b'), ('group', '?'), ('section', 'ch1'), ('section', 'ch0-0'),
                             ('lesson', '99'), ('heading', '不存在'), ('name', ' '), ('stem', ''),
                             ('table', []), ('table', [['a'], ['b', 'c']]), ('table', [['a'], [' ']]),
                             ('questions', item['questions'][:1])]:
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                prestudy.material(self.titles, [{**item, field: value}])
        for field, value in [('key', True), ('error', 0.5), ('key', -1), ('error', 1_000_000),
                             ('error', item['questions'][1]['key']), ('hint', ' '), ('ask', ''),
                             ('solution', ''), ('why', ' ')]:
            invalid = copy.deepcopy(item)
            invalid['questions'][1][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                prestudy.material(self.titles, [invalid])


class TensorParallelLessonTests(unittest.TestCase):
    manual = (COURSE.parent / 'docs/两台设备怎样合算一层.md').read_text(encoding='utf-8')

    def test_both_books_link_to_the_experiment(self):
        import re
        from tools.edition import read_lesson
        from tools.reading import load_reading
        book = load_reading(load())['book']
        for ref, route in (('ch3-1','tp'), ('ch5-2','tp'), ('ch5-4','tp-read'), ('ch8-4','tp-run')):
            links = book.split(f'<h2 id="{ref}">')[1].split('</div>', 1)[0]
            self.assertIn(f'data-supplement="{route}"', links)
        for key, n in (('05',2),('10',3)):
            section = re.split(r'(?m)^##\s+', read_lesson(key).text)[n]
            self.assertIn('(../TurnLab_v3_实验课.html#tp)', section)

    def test_examples_experiments_questions_and_answers(self):
        import re
        for heading in ('例 ', '实验'):
            self.assertEqual(len(re.findall('^### '+heading, self.manual, re.M)), 4)
        questions, answers = self.manual.split('## 课后练习')[1].split('## 参考解答')
        for part in (questions, answers):
            self.assertEqual(re.findall(r'^(\d+)\. \S', part, re.M), list('123456'))
        for mod in ('tp', 'tp_run'):
            self.assertIn(f'python -m turnlab.{mod} --verify', self.manual)

    def test_manual_counts_bytes_separately_from_values(self):
        import math
        from turnlab import tp, tp_run
        for mode in tp_run.MODES:
            sizes = [4*math.prod(shape) for _, _, shape in tp_run.plan(mode)]
            self.assertIn(f'{sum(sizes):,} B', self.manual)
            self.assertIn(f'{sum(sizes[:4]):,} B', self.manual)
            self.assertIn(f'{tp.parameter_count(mode):,}', self.manual)
        self.assertIn(f'{32*7*96*4:,} 个数', self.manual)
        self.assertIn('28 KiB', self.manual)
