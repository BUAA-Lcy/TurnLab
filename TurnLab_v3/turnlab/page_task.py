"""The page-address exercise. Numbers 0..31 are single tokens, not decimal strings."""
PAGE, POSITION, ASK, END = 32, 33, 34, 35
NAMES = {PAGE:'页长', POSITION:'位置', ASK:'求', END:'止'}


def prompt(page: int, pos: int):
    if type(page) is not int or not 2 <= page <= 8 or type(pos) is not int or not 0 <= pos < 32:
        raise ValueError('页长取整数 2 至 8，位置取整数 0 至 31')
    return PAGE, page, POSITION, pos, ASK


def answer(page: int, pos: int):
    prompt(page, pos)
    return (*divmod(pos, page), END)


def cases(split='all'):
    """Exactly one held-out page size per position. Order is part of the lesson."""
    if split not in ('train', 'test', 'all'):
        raise ValueError('请选 train、test 或 all')
    return [(p, i) for p in range(2, 9) for i in range(32)
            if split == 'all' or ((i+3*p) % 7 == 0) == (split == 'test')]


def render(ids):
    return ' '.join(NAMES.get(x, str(x) if 0 <= x <= 31 else f'〈{x}〉') for x in ids)

