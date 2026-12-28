"""工具返回后，哪些整页可以沿用？计算首轮预填充与逐词元解码的工作量。

假定模型、位置编号和注意力规则不变。暂停时只保留前缀的整页 K、V，
不保存输出分数。恢复后，后续各步均能读到先前写入的所有位置。
"""
import argparse
from itertools import product

from .page_task import prompt, render


def reusable_prefix(available, length, page):
    """对已核验的可用前缀取整页。最后一个输入须参与本轮计算，才能得到输出分数。"""
    return min(available, length - 1) // page * page


def plan(old, new, page, keep, outputs=3):
    """page 是物理页容量，keep 是暂停时最多保留的页数，outputs 是要生成的词元数。

    返回的 pairs 和 dense 都按一层中的一个查询头计数。前者只数因果掩码
    允许的分数，后者假定首轮先构造完整的矩形分数阵，再施加掩码。
    """
    for name, ids in (('old', old), ('new', new)):
        if type(ids) not in (list, tuple) or any(type(t) is not int or t < 0 for t in ids):
            raise ValueError(f'{name} 应由非负整数词元编号组成，使用列表或元组')
    if not new:
        raise ValueError('新输入至少要有一个词元')
    for name, value, lower in (('page', page, 1), ('keep', keep, 0), ('outputs', outputs, 1)):
        if type(value) is not int or value < lower:
            raise ValueError(f'{name} 应为不小于 {lower} 的整数')

    common = 0
    for a, b in zip(old, new):
        if a != b:
            break
        common += 1
    saved = page * min(keep, len(old) // page)
    reused = reusable_prefix(min(common, saved), len(new), page)

    # 首轮最后一行给出第一个输出。以后每轮只需处理上轮生成的一个词元。
    prefill = len(new) - reused
    rows = prefill + outputs - 1
    # 从第一行到最后一行，可见键数依次为 reused+1 到 len(new)+outputs-1。
    first, last = reused + 1, len(new) + outputs - 1
    pairs = (first + last) * rows // 2
    # 逐词元解码时没有未来位置。只有首轮多算了右上角的三角形。
    dense = pairs + prefill * (prefill - 1) // 2
    return dict(common=common, saved=saved, reused=reused, prefill=prefill,
                rows=rows, pairs=pairs, dense=dense)


def groups():
    """三次试算只改变新输入。题面中的页长 4 或 5 不影响物理页容量 2。"""
    old = prompt(4, 13)[:-1]
    return {key: dict(old=old, new=prompt(p, pos), page=2)
            for key, p, pos in (('stable', 4, 13), ('position', 4, 14), ('page', 5, 13))}


def _count(old, new, page, keep, outputs):
    """小例子的独立检验。逐页比较，再逐行、逐格数出可见与被遮住的分数。"""
    common = 0
    for n in range(1, len(new) + 1):
        if old[:n] == new[:n]:
            common = n
    pages = []
    for start in range(0, len(old), page):
        block = old[start:start + page]
        if len(block) == page and len(pages) < keep:
            pages.append(block)
    reused = 0
    for block in pages:
        end = reused + page
        if end >= len(new) or new[reused:end] != block:
            break
        reused = end

    prefill = rows = pairs = dense = 0
    for step in range(outputs):
        width = len(new) + step
        for row in range(reused if step == 0 else width - 1, width):
            rows += 1
            if step == 0:
                prefill += 1
            for key in range(width):
                dense += 1
                if key <= row:
                    pairs += 1
    return dict(common=common, saved=sum(map(len, pages)), reused=reused,
                prefill=prefill, rows=rows, pairs=pairs, dense=dense)


def verify():
    """穷举长度至多为 4、编号为 0 或 1 的序列，再检验课文的三组例题。"""
    def check(*args):
        if plan(*args) != _count(*args):
            raise ValueError(f'整页复用计划与逐格计数不符，参数为 {args}')

    seqs = [s for n in range(5) for s in product((0, 1), repeat=n)]
    count = 0
    for args in product(seqs, seqs[1:], range(1, 5), (0, 1, 2, 4), (1, 3)):
        check(*args)
        count += 1
    for case in groups().values():
        for keep in range(3):
            check(case['old'], case['new'], case['page'], keep, 3)
            count += 1
    return count


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify', action='store_true', help='逐页、逐格复核计算结果')
    if parser.parse_args(argv).verify:
        print(f'已逐格核对 {verify()} 组整页复用计划。')
        return
    for case in groups().values():
        print(render(case['old']), '→', render(case['new']))
        print('留页数\t共同\t存留\t复用\t预填充\t总行数\t可见\t含掩码')
        for keep in range(3):
            print(keep, *plan(**case, keep=keep).values(), sep='\t')


if __name__ == '__main__':
    main()
