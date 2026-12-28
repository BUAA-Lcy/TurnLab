"""参考解　从没有后继的节点开始，逐次删去已处理的节点。"""
from collections import deque


def unprotected(nodes: tuple[str, ...], edges: tuple[tuple[str, str], ...],
                reads: tuple[str, ...], write: str) -> tuple[str, ...]:
    """逆拓扑顺序判定可达性。有限长度名称、常数平均字典操作下，
    每个节点至多入队一次，每条边登记一次、处理一次，总计 O(V + E)。
    """
    if any(type(seq) is not tuple for seq in (nodes, edges, reads)):
        raise ValueError("节点、边和读取均须用元组给出")
    if (any(type(v) is not str or not v.strip() for v in nodes)
            or len(set(nodes)) != len(nodes)):
        raise ValueError("节点名无效或重复")
    predecessors = {v: set() for v in nodes}
    if (type(write) is not str or write not in predecessors
            or any(type(r) is not str or r not in predecessors or r == write for r in reads)
            or len(set(reads)) != len(reads)):
        raise ValueError("覆盖或读取节点无效或重复")

    degree = dict.fromkeys(nodes, 0)
    for edge in edges:
        if (type(edge) is not tuple or len(edge) != 2
                or any(type(v) is not str or v not in predecessors for v in edge)):
            raise ValueError("边须由图中的两个节点组成")
        a, b = edge
        if a in predecessors[b]:
            raise ValueError("边重复")
        predecessors[b].add(a)
        degree[a] += 1

    ready = deque(v for v in nodes if degree[v] == 0)
    reaches = {write}
    while ready:
        # 取出 v 时，它的所有后继都已处理。只要一个后继通向覆盖点，
        # v 就也通向覆盖点。覆盖点本身可能还有后继。
        v = ready.popleft()
        for a in predecessors[v]:
            if v in reaches:
                reaches.add(a)
            degree[a] -= 1
            if degree[a] == 0:
                ready.append(a)
    # 若仍有节点，每个剩余节点都能再走一步，有限步内必有节点重复。
    if any(degree.values()):
        raise ValueError("先后关系中存在有向环")
    return tuple(r for r in reads if r not in reaches)
