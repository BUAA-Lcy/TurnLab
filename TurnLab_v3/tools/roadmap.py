"""Build the same stage plan, replay and project manuals for both readers."""
from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / 'docs/联读指南.md'


def asset(name):
    return (ROOT / 'tools' / name).read_text(encoding='utf-8')


def timeline(catalog):
    start = 1
    for stage in catalog["stages"]:
        end = start + stage["weeks"] - 1
        yield {**stage, "span": str(start) if start == end else f"{start}–{end}"}
        start = end + 1


def next_lesson(catalog, key):
    order = next(p["order"] for p in catalog["paths"] if p["id"] == "main")
    index = order.index(key) + 1
    return order[index] if index < len(order) else None


def guide_table(catalog):
    lines = [
        "每周预留 10 小时，共 120 小时，含阅读、编程、测量与复盘。课号按首次学习顺序列出，复习不重复计课。两列任选一列验收，单卡实验另需相应硬件和软件。", "",
        "| 周次 | 主题与实验课 | 本机验收 | 单卡验收 |", "|---|---|---|---|"
    ]
    for stage in timeline(catalog):
        ids = "、".join(stage["lessons"])
        if stage.get("review"):
            ids += "，重访 " + "、".join(stage["review"])
        lines.append(f'| {stage["span"]} | {stage["title"]} · {ids} | {stage["local"]} | {stage["gpu"]} |')
    lines.extend(["", "在[两端共用的学习计划](../TurnLab_v3_实验课.html#roadmap)中打开对应课文。先做[首周实验](../TurnLab_v3_实验课.html#diagnose)，最后按[项目讲义](诊断实验.md)独立评测。[进阶实验](进阶实验.md)任选一项，不计入 120 小时。"])
    return "\n".join(lines)


def material(catalog, convert, *, phone=False):
    def manual(name):
        source = (ROOT / 'docs' / name).read_text(encoding='utf-8')
        body = convert(source)
        if phone:
            body = body.replace('href="#read-ch', 'href="#ch')
        for href in re.findall(r'<a href="([^"]+)"', body):
            if not href.startswith(('#', 'https://')):
                raise ValueError(f'{name} has a non-portable link: {href}')
        return body

    # Derive the interactive cost exercise from the actual blinded decisions.
    # Elapsed times would make the output depend on the build machine.
    from turnlab import diagnose
    diagnose.packaged()
    sample = json.loads(diagnose.SAMPLE.read_text(encoding="utf-8"))
    cost = {}
    for label, policy in (("fixed", diagnose.fixed), ("adaptive", diagnose.rule)):
        score = diagnose.evaluate(diagnose.synthetic("holdout"), policy, 1)
        cost[label] = {k: score[k] for k in ("n", "probes", "wrong", "abstain")}
    return dict(stages=list(timeline(catalog)), intro=sample["intro"], cost=cost,
                project=manual("诊断实验.md"), extensions=manual("进阶实验.md"))


if __name__ == '__main__':
    from catalog import load
    text = GUIDE.read_text(encoding='utf-8')
    a, b = '## 分阶段学习计划', '## 实验条件与符号约定'
    before, middle = text.split(a)
    _, after = middle.split(b)
    GUIDE.write_text(before + a + '\n\n' + guide_table(load()) + '\n\n' + b + after, encoding='utf-8')
