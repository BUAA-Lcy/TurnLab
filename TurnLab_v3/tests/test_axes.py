"""Exact textbook statements and counterexamples, independent of browser rendering."""
import ast
from fractions import Fraction as F
from pathlib import Path
import re
import unittest

from turnlab.axes import INPUTS, MASKS, MODES, calculate, material


class AxesTests(unittest.TestCase):
    def test_masked_row_in_the_principle_volume(self):
        row = calculate()
        self.assertEqual(row["powers"], [0, 1, 0, 3])
        self.assertEqual(row["raw"], [1, 2, 1, 8])
        self.assertEqual(row["weights"], [F(1,4), F(1,2), F(1,4), 0])
        self.assertEqual(row["out"], [5, F(9,4), 2, F(7,4)])
        late = calculate(mode="late")
        self.assertEqual(late["denom"], 12)
        self.assertEqual(late["total"], F(1,3))
        self.assertEqual(late["out"], [v/3 for v in row["out"]])

    def test_omitting_transpose_preserves_two_components(self):
        row = calculate(mode="transpose")
        self.assertEqual(row["powers"], [1, 0, 1, 0])
        self.assertEqual(row["out"], [5, F(18,5), 2, F(2,5)])
        self.assertEqual(row["weights"], [F(2,5), F(1,5), F(2,5), 0])

    def test_hand_exercises(self):
        self.assertEqual(calculate(1)["powers"], [1,0,0,1])
        self.assertEqual(calculate(1)["out"][0], F(17,4))
        self.assertEqual(calculate(2)["out"], [F(30,7), F(19,7), F(-2,7), 1])
        self.assertEqual(calculate(3, skip=1)["weights"], [F(2,3), 0, F(1,3), 0])
        self.assertEqual(calculate(3, skip=1)["out"][0], F(8,3))

    def test_all_prefixes_and_single_gaps(self):
        for head in range(4):
            for r in range(4):
                for skip in (None, *range(r)):
                    row = calculate(head,r,skip=skip)
                    self.assertEqual(row["total"],1)
                    self.assertEqual([t for t,w in enumerate(row["weights"]) if w],
                                     [i for i in range(r+1) if i!=skip])
                    late = calculate(head,r,'late',skip=skip)
                    self.assertEqual(late["total"] == 1, r == 3 and skip is None)
                    self.assertEqual(late["out"], [v * late["total"] for v in row["out"]])
                    alternate = calculate(head,r,'interleave',skip=skip)
                    self.assertEqual(row == alternate, head in (0,3))
                    self.assertEqual(row["kv"], head // 2)

    def test_invalid_case_rejected(self):
        for kwargs in (dict(head=True),dict(head=-1),dict(head=4),dict(through=0.5),
                       dict(through=4),dict(mode='other'),dict(skip=2),dict(skip=False)):
            with self.subTest(args=kwargs), self.assertRaises(ValueError):
                calculate(**kwargs)

    def test_all_rows_in_lesson_match_program_input(self):
        doc = Path(__file__).resolve().parents[1] / "docs/从点积到分组查询.md"
        src = doc.read_text(encoding='utf-8').split('## 一次查询的完整数据')[1].split('### 例 1')[0]
        rows = [line for line in src.splitlines() if re.match(r'^\| [0-3] \|',line)]
        self.assertEqual(len(rows), 12)
        for n, line in enumerate(rows):
            values = [list(ast.literal_eval(s)) for s in re.findall(r'\([0-9, -]+\)', line.replace('−','-'))]
            part, i = divmod(n, 4)
            self.assertTrue(line.startswith(f'| {i} |'))
            self.assertEqual(values, [INPUTS["u"][i]] if not part else
                             [INPUTS[key][part-1][i] for key in ('k','v')])

    def test_browser_values_are_exact_fractions(self):
        data = material()
        self.assertEqual(data["masks"], MASKS)
        for name in MODES:
            for head in range(4):
                for i,(r,s) in enumerate(MASKS):
                    case = data["grid"][name][head][i]
                    self.assertEqual(list(map(F,case["out"])),calculate(head,r,name,skip=s)["out"])
                    self.assertEqual(sum(map(F,case["weights"])),F(case["total"]))
