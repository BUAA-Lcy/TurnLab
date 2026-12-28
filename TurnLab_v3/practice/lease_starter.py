"""限时编程　取消请求后，哪几页可以归还（15 分钟）

只修改本文件。在工程根目录执行下列命令。
python -m practice.lease_check --hint 1
python -m practice.lease_check --trials 0
python -m practice.lease_check
"""


def reclaim(pages: int, requests: dict[str, tuple[int, ...]],
            reads: dict[str, tuple[int, ...]],
            events: list[tuple[str, str]]) -> list[tuple[int, ...]]:
    """求每个事件发生后新近可以归还的物理页号。

    初始状态由两组页表给出。requests 记录各请求所用的页，
    reads 记录已登记但尚未完成的各次读取所用的页。
    一个请求取消后，已经登记的读取仍可能访问原来的物理页。
    题中只有解除引用的操作，没有新的分配或写入。

    pages 是正整数，物理页号 p 为整数且满足 0 ≤ p < pages，均不接受 bool。
    两组页表均为 dict，键为非空且非纯空白的字符串，按原名匹配。
    值为页号元组，允许空表。同一张表内页号不重复，各表之间可共享页。
    请求与读取各自编号，允许同名。空字典也合法。

    events 为有序列表，每项为二元组。('cancel', 名称) 移除指定请求的页表，
    ('finish', 名称) 移除相应读取的页表。允许只移除部分页表或没有事件。
    未知操作、找不到对应的表、重复移除及其他非法输入均抛出 ValueError。
    成功或失败都不得改动输入。

    返回一个列表。每步对应一个升序元组，列出本步才失去最后一个引用的页。
    没有新归还的页时记为 ()。初始空闲页不计入任何一步。

    例　每页有 2 个槽。取消 A，完成读取 X，最后取消 B。
    reclaim(3, {'A': (0, 1), 'B': (0, 2)}, {'X': (0, 1)},
            [('cancel', 'A'), ('finish', 'X'), ('cancel', 'B')])
    应返回 [(), (1,), (0, 2)]。

    要求　初始时扫描所有表一次。此后每次仅处理移除的表，不能逐步重扫全池。
    追问　若有 N 张表、R 个页引用、M 个事件，第 i 步归还 k_i 页，
    计入排序和输入检查的时间复杂度是多少？
    """
    raise NotImplementedError("请先用两种颜色标明请求和读取分别占用的页")
