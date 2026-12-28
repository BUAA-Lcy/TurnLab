"""Shared lesson source and typesetting for both offline readers."""
from dataclasses import dataclass
from html import escape
import re

from tools.catalog import COURSE


LEVELS = ('基础', '应用', '探究')


@dataclass(frozen=True)
class Exercise:
    question: str
    answer: str
    level: str
    heading: str
    hint: str


@dataclass
class Lesson:
    title: str
    text: str
    questions: list[Exercise]


def read_lesson(key):
    raw = (COURSE / f'{key}.md').read_text(encoding='utf-8').strip()
    title, rest = raw.split('\n', 1)
    body, exercises = rest.split('## 课后习题')
    if not title.startswith('# ') or body.count('## 本课小结') != 1 or '### 例 1' not in body:
        raise ValueError(f'missing title, worked example or summary in {key}')
    if key == '11':
        extra = (COURSE / 'tensor.md').read_text(encoding='utf-8').strip()
        body = body.replace('## 本课小结', extra + '\n\n## 本课小结')
    # Review links refer to the section title in the source. Reordering headings
    # therefore changes the compiled anchor without silently changing the topic.
    headings = re.findall(r'^## (.+)$', body.split('## 本课小结')[0], re.M)
    pairs = re.findall(r'^\[\[ask:(.*?)\]\][ \t]*\n'
                       r'\[\[guide:([^|\n]+)\|([^|\n]+)\|(.+?)\]\][ \t]*\n'
                       r'([\s\S]+?)^\[\[end\]\]\s*$', exercises, re.M)
    items = []
    for question, level, heading, hint, answer in pairs:
        if (level not in LEVELS or headings.count(heading) != 1 or not hint.strip()
                or not question.strip() or not answer.strip() or '[[ask:' in answer):
            raise ValueError(f'invalid exercise or review section in {key} / {question}')
        items.append(Exercise(question, answer.strip(), level, heading, hint))
    if not (3 <= len(items) == exercises.count('[[ask:') == exercises.count('[[guide:')
            == exercises.count('[[end]]') == len({q.question for q in items})):
        raise ValueError(f'incomplete or repeated exercise in {key}')
    return Lesson(title[2:], body.strip()+'\n\n## 课后习题', items)


def guided_exercise(body, level, anchor, number, heading, hint):
    """Two independent disclosures keep the hint usable without revealing the answer."""
    return (f'<div class="ed-problem" data-level="{escape(level)}">{body}'
            f'<div class="ed-guide"><span class="ed-level">{escape(level)}</span>'
            f'<details class="ed-hint"><summary>提示</summary><div>{escape(hint)}</div></details>'
            f'<a class="ed-review" href="#{escape(anchor)}" title="{escape(heading)}" '
            f'aria-label="复习 {escape(number)} {escape(heading)}">复习 {escape(number)}</a>'
            '</div></div>')


def render_guided_lesson(body, item, key, headings):
    index = headings.index(item.heading) + 1
    return guided_exercise(body, item.level, f'c{key}s{index}', f'{key}.{index}',
                           item.heading, item.hint)


def typography():
    # The principle volume must also work on its own without external CSS.
    book = (COURSE / 'textbook.html').read_text(encoding='utf-8')
    return book.split('/* course typography */')[1].split('/* end course typography */')[0]


def review_navigation():
    book = (COURSE / 'textbook.html').read_text(encoding='utf-8')
    return book.split('/* review navigation */')[1].split('/* end review navigation */')[0]
