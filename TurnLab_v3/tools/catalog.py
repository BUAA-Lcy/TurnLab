"""The same prerequisites drive the offline textbook and the CLI study plan."""
import argparse
import json
from pathlib import Path
import re

COURSE = Path(__file__).resolve().parents[1] / "course"


def compile_catalog(raw):
    if raw.get("schema") != "turnlab/course/1":
        raise ValueError("expected turnlab/course/1")
    lessons = {}
    for lesson in raw["lessons"]:
        key = lesson["id"]
        if not re.fullmatch(r"[0-9]{2,}", key) or key in lessons:
            raise ValueError(f"invalid or duplicate lesson {key}")
        if not all(lesson.get(f) for f in ("title", "objective", "deliver", "question", "rubric", "follow")):
            raise ValueError(f"missing teaching material in {key}")
        if type(lesson["minutes"]) is not int or lesson["minutes"] <= 0:
            raise ValueError(f"invalid study time in {key}")
        if not isinstance(lesson["rubric"], list) or len(lesson["rubric"]) != 3:
            raise ValueError(f"expected three checks for {key}")
        lessons[key] = lesson
    if not lessons or next(iter(lessons)) not in raw["units"] or not raw["units"].keys() <= lessons.keys():
        raise ValueError("invalid unit boundary")

    def expand(targets):
        order, visiting = [], set()

        def visit(key):
            if key not in lessons:
                raise ValueError(f"unknown lesson {key}")
            if key in visiting:
                raise ValueError(f"cyclic dependency at {key}")
            if key in order:
                return
            visiting.add(key)
            for dep in lessons[key]["needs"]:
                visit(dep)
            visiting.remove(key)
            order.append(key)
        for target in targets:
            visit(target)
        return order

    expand(lessons)
    paths = {}
    for row in raw["paths"]:
        code = row["id"]
        if code in paths or not row["targets"]:
            raise ValueError(f"invalid path {code}")
        if row["targets"] == ["@stages"]:
            order = []
            for stage in raw["stages"]:
                if type(stage["weeks"]) is not int or stage["weeks"] < 1 or not stage["lessons"]:
                    raise ValueError("invalid study duration or empty stage")
                if not set(stage.get("review", [])) <= set(order):
                    raise ValueError("review must follow first study")
                order.extend(stage["lessons"])
            if set(order) != set(lessons) or expand(order) != order:
                raise ValueError("stage order must cover each lesson once and respect prerequisites")
            if sum(stage["weeks"] for stage in raw["stages"]) != 12:
                raise ValueError("expected a 12-week plan")
        else:
            order = expand(lessons if row["targets"] == ["*"] else row["targets"])
        paths[code] = {**row, "order": order, "minutes": sum(lessons[k]["minutes"] for k in order)}
    if not paths:
        raise ValueError("missing study paths")
    return {**raw, "paths": list(paths.values())}


def load():
    result = compile_catalog(json.loads((COURSE / "catalog.json").read_text(encoding="utf-8")))
    ids = {item["id"] for item in result["lessons"]}
    if ids != {p.stem for p in COURSE.glob("*.md") if p.stem.isdigit()}:
        raise ValueError("numbered lessons and catalog.json differ")
    return result


if __name__ == "__main__":
    data = load()
    plans = {row["id"]: row for row in data["paths"]}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", choices=plans)
    choice = parser.parse_args().path
    index = {c["id"]: c for c in data["lessons"]}
    for plan in [plans[choice]] if choice else plans.values():
        print(plan["id"], plan["name"], f'课文初读约 {plan["minutes"]} 分钟', " → ".join(plan["order"]))
        if choice == "main":
            print("每周 10 小时，含实践共 120 小时")
            for stage in data["stages"]:
                print(stage["title"], "·", stage["weeks"], "周", "、".join(stage["lessons"]))
                print("  本机", stage["local"])
                print("  单卡", stage["gpu"])
        if choice:
            for i in plan["order"]:
                print(f'{i}　{index[i]["title"]}　{index[i]["deliver"]}')
