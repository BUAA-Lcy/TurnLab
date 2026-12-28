"""先后关系判题。小图直接排列全部节点，检查能否让覆盖先于某次读取完成。"""
import argparse
from copy import deepcopy
from itertools import permutations
import random


HINTS = (
    "若去掉 E → F，试写出一个符合其余箭头、却把 W 排在 X 之前的顺序。",
    "将所有箭头反向，从 W 走一次即可找出所有能到达 W 的节点。别忘了检查其余分支有没有环。",
    "也可从所有出度为零的节点开始反向删点。每删一个节点便更新其前驱的出度，"
    "同时把能到达 W 的标记传给前驱。最后按 reads 的顺序筛选。",
)


def samples():
    nodes = ("X", "Y", "E", "F", "W")
    reads = ("X", "Y")
    xe, yf, ef, fw = ("X", "E"), ("Y", "F"), ("E", "F"), ("F", "W")
    edges = (xe, yf, ef, fw)
    return [
        ("两次读取都受保护", (nodes, edges, reads, "W"), ()),
        ("少一次等待", (nodes, (xe, yf, fw), reads, "W"), ("X",)),
        ("记录事件过早", (nodes, (("E", "X"), yf, ef, fw), reads, "W"), ("X",)),
        ("直接连到覆盖", (nodes, (("X", "W"),), reads, "W"), ("Y",)),
        ("节点排列不能作证", (nodes, (), ("Y", "X"), "W"), ("Y", "X")),
        ("覆盖先于读取", (nodes, (("W", "X"), yf, fw), reads, "W"), ("X",)),
        ("覆盖还有后继", (nodes, (("W", "F"), ("E", "W"), xe), reads, "W"), ("Y",)),
        ("只有一支通向覆盖", (nodes, (xe, ("X", "F"), fw), reads, "W"), ("Y",)),
        ("读取间也有依赖", (nodes, (("X", "Y"), yf, fw), reads, "W"), ()),
        ("没有读取", (("W",), (), (), "W"), ()),
        ("名称按原字符匹配", ((" A ", "A", "B"), (), (" A ", "A"), "B"), (" A ", "A")),
        ("空节点集", ((), (), (), "W"), ValueError),
        ("节点名不能重复", (nodes + ("W",), edges, reads, "W"), ValueError),
        ("空白节点名", (nodes + ("  ",), edges, reads, "W"), ValueError),
        ("非字符串名称", (nodes + ([],), edges, reads, "W"), ValueError),
        ("节点须用元组", (list(nodes), edges, reads, "W"), ValueError),
        ("边集须用元组", (nodes, list(edges), reads, "W"), ValueError),
        ("边须用元组", (nodes, (list(xe),), reads, "W"), ValueError),
        ("边端点不足", (nodes, (("X",),), reads, "W"), ValueError),
        ("未知起点", (nodes, (("Z", "X"),), reads, "W"), ValueError),
        ("未知终点", (nodes, (("X", "Z"),), reads, "W"), ValueError),
        ("不能重复登记边", (nodes, edges + (xe,), reads, "W"), ValueError),
        ("自环", (nodes, (("Y", "Y"),), reads, "W"), ValueError),
        ("覆盖在环中", (nodes, edges + (("W", "X"),), reads, "W"), ValueError),
        ("环不经过覆盖", (nodes, (xe, ("E", "X"), ("Y", "W")), ("Y",), "W"), ValueError),
        ("空读取也须检查环", (nodes, (xe, ("E", "X")), (), "W"), ValueError),
        ("读取须用元组", (nodes, edges, list(reads), "W"), ValueError),
        ("重复读取", (nodes, edges, ("X", "X"), "W"), ValueError),
        ("未知读取", (nodes, edges, ("Z",), "W"), ValueError),
        ("覆盖也是读取", (nodes, edges, ("W",), "W"), ValueError),
        ("未知覆盖", (nodes, edges, reads, "Z"), ValueError),
        ("覆盖须用字符串", (nodes, edges, reads, ["W"]), ValueError),
    ]


def oracle(nodes, edges, reads, write):
    """仅用于格式正确的小图。若没有合法全序，则有环。

    在无环图中，r 不能到达 write 时补上 write → r 仍无环，
    因而至少存在一个把 write 排在 r 以前的合法全序。
    """
    possible = False
    late = set()
    for order in permutations(nodes):
        pos = {v: i for i, v in enumerate(order)}
        if all(pos[a] < pos[b] for a, b in edges):
            possible = True
            late.update(r for r in reads if pos[write] < pos[r])
    if not possible:
        return ValueError
    return tuple(r for r in reads if r in late)


def exhaustive():
    """四个指定节点间有 12 条可能的非自环边。每条边可取或不取。"""
    nodes = ("X", "Y", "E", "W")
    options = tuple(permutations(nodes, 2))
    for mask in range(1 << len(options)):
        edges = tuple(e for i, e in enumerate(options) if mask & (1 << i))
        args = (nodes, edges, ("Y", "X"), "W")
        yield args, oracle(*args)


def random_case(seed):
    rng = random.Random(seed)
    nodes = tuple(map(str, range(rng.randint(1, 6))))
    order = rng.sample(nodes, len(nodes))
    edges = [(a, b) for i, a in enumerate(order) for b in order[i+1:] if rng.random() < 0.4]
    if edges and rng.randrange(4) == 0:
        a, b = rng.choice(edges)
        edges.append((b, a))
    rng.shuffle(edges)
    write = rng.choice(nodes)
    reads = tuple(rng.sample([v for v in nodes if v != write], rng.randrange(len(nodes))))
    args = (nodes, tuple(edges), reads, write)
    return args, oracle(*args)


def long_case(size=4096):
    """一条长链，覆盖位于中间，链的后半段都不能提前到覆盖以前。"""
    nodes = tuple(map(str, range(size)))
    middle = size // 2
    edges = tuple(zip(nodes, nodes[1:]))
    reads = nodes[:middle] + nodes[middle+1:]
    return (nodes, edges, reads, nodes[middle]), nodes[middle+1:]


def judge(fn, args, want):
    inputs = deepcopy(args)
    try:
        got = fn(*inputs)
    except NotImplementedError:
        return "请在 practice/dependency_starter.py 作答，可用 --hint 1 查看提示"
    except ValueError:
        error = "" if want is ValueError else "合法输入被拒绝"
    except Exception as exc:
        error = f"意外异常 {type(exc).__name__} {exc}"
    else:
        if want is ValueError:
            error = "非法输入应抛出 ValueError"
        elif type(got) is not tuple or any(type(v) is not str for v in got) or got != want:
            error = f"得到 {repr(got)[:180]}\n    期望 {repr(want)[:180]}"
        else:
            error = ""
    if inputs != args:
        error = "输入被改动，请保留原始数据"
    return f"输入 {repr(args)[:400]}\n    {error}" if error else ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", action="store_true")
    parser.add_argument("--trials", type=int, default=500)
    parser.add_argument("--seed", type=int, default=1505)
    parser.add_argument("--hint", type=int, choices=range(1, len(HINTS) + 1))
    args = parser.parse_args()
    if args.hint:
        print(HINTS[args.hint - 1])
        return 0
    if args.trials < 0:
        parser.error("trials must be nonnegative")
    if args.solution:
        from .dependency_solution import unprotected
    else:
        from .dependency_starter import unprotected

    cases = samples()
    for i, (name, inputs, want) in enumerate(cases):
        error = judge(unprotected, inputs, want)
        if error:
            print(f"定例 {i}/{len(cases)}，首个失败项为「{name}」\n    {error}")
            return 1
    print(f"定例 {len(cases)}/{len(cases)}")
    for n, case in enumerate(exhaustive(), 1):
        error = judge(unprotected, *case)
        if error:
            print(f"四节点穷举第 {n} 例失败\n    {error}")
            return 1
    print(f"四节点穷举 {n}/{n}")
    for seed in range(args.seed, args.seed + args.trials):
        error = judge(unprotected, *random_case(seed))
        if error:
            print(f"随机对照失败，复现时加 --seed {seed} --trials 1\n    {error}")
            return 1
    print(f"随机对照 {args.trials}/{args.trials}")
    inputs, want = long_case()
    error = judge(unprotected, inputs, want)
    if error:
        print(f"长链检验失败\n    {error}")
        return 1
    print(f"长链 {len(inputs[0])} 个节点通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
