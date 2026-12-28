"""限时编程　哪些读取尚无先于覆盖完成的保证（15 分钟）

只修改本文件。在工程根目录执行下列命令。
python -m practice.dependency_check --hint 1
python -m practice.dependency_check --trials 0
python -m practice.dependency_check
"""


def unprotected(nodes: tuple[str, ...], edges: tuple[tuple[str, str], ...],
                reads: tuple[str, ...], write: str) -> tuple[str, ...]:
    """一页存储空间将被覆盖。已知各操作的先后关系，找出仍须核查的读取。

    把每次读取完成、事件记录和开始覆盖分别看作一个节点。边 (a, b) 表示
    a 必须先于 b。由 a 经若干条边可以到达 b 时，也能断定 a 先于 b。
    节点列出的顺序不表示执行顺序。题中只采用所给的边及其推论。

    nodes 是互异节点名组成的元组。名称须为非空且非纯空白的字符串，
    按原名匹配。edges 是边的元组，每条边是两个节点名组成的元组。
    允许空边集。重复边、自环和有向环均非法，即使环与覆盖无关。
    reads 是各次读取完成时的节点名元组，允许为空，不得重名。
    write 是覆盖开始时的节点名，不得同时列为读取。所有名称都须在
    nodes 中。输入非法时抛 ValueError，不得修改输入。

    按 reads 原有次序，返回其中不能沿有向路径到达 write 的节点名元组。
    既包括与 write 先后未定的读取，也包括只能在 write 之后完成的读取。

    例　nodes = ('X', 'Y', 'E', 'F', 'W')，reads = ('X', 'Y')，write = 'W'。
    edges = (('X', 'E'), ('Y', 'F'), ('E', 'F'), ('F', 'W'))。
    此时 X 和 Y 都能到达 W，应返回 ()。
    若去掉边 ('E', 'F')，应返回 ('X',)。
    若保留原来的四条边，但将第一条改为 ('E', 'X')，也应返回 ('X',)。

    要求　设有 V 个节点、E 条边。平均时间和辅助空间均不超过 O(V + E)。
    可能有数万个节点。请说明怎样判断全图中是否存在环。
    """
    raise NotImplementedError("请先在图上从覆盖点 W 逆着箭头找出能到达它的节点")
