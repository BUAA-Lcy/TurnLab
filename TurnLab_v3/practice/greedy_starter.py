"""现场编程　从哪一步起，两次生成出现差别（建议 15 分钟）

只修改本文件。用 python -m practice.greedy_check 检验。
追加 --hint 1、--hint 2 或 --hint 3 查看提示，追加 --solution 检验参考解。
完成后可加 --model 核对两层解码器的输出。该项需要 NumPy。
"""


def first_diff(reference: list[list[float]], candidate: list[list[float]],
               atol: float = 3e-5, rtol: float = 3e-5
               ) -> tuple[tuple[int, int] | None, tuple[int, int, int] | None]:
    """返回 (首次分数超差, 首次选择分歧)。未发生的事件用 None 表示。

    两次生成从相同的提示开始，各自把刚选出的词元作为下一步输入。
    两表均有 T 行、V 列。第 t 行第 j 列表示第 t 步词元 j 的分数。
    步号和词元号从 0 开始，分数为 softmax 前的 logits。

    1. 设参照分数为 x，待测分数为 y。若 |y−x| > atol + rtol × |x|，
       则该项超差。按步号、词元号从小到大，记录首个超差项 (t, j)。
    2. 每行选择分数最大的词元，并列取编号最小者。首次选择不同时记录
       (t, 参照词元号, 待测词元号)。两表在这一步的分数仍须比较。
       此后的输入历史已不同，余下的行只检查格式和数值合法性。
    3. 两张表和各行都须为非空列表。分数与两项容差必须是可表示为
       有限浮点数的 int 或 float，不接受 bool。容差还须非负。
       任一约定不符都抛出 ValueError。不得改动输入。

    例　参照为 [[4, 1], [2, 2], [1, 5]]，待测为 [[4, 0], [2, 2.25], [6, 1]]。
    取 atol=0.25、rtol=0。第 0 步编号 1 的分数超差，选择相同。
    第 1 步各项均在容差内，选择却不同。应返回 ((0, 1), (1, 0, 1))。

    口试　如何改变实验方法，使第 2 步的分数也能在同一输入下比较？
    """
    raise NotImplementedError
