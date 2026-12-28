"""第 16 课　乱序回执。作答后在根目录执行 python -m practice.stream_check。

只读一遍 events。其中每项是四元组 (id, kind, start, release)。
kind 为 'index' 或 'scan'。id、lag_ms、now、start、release 都是非负 int，
拒绝 bool，start <= release <= min(now, 10**15)，now 允许相同，禁止回退。
违规或同 ID 内容冲突抛 ValueError，整个批次不修改状态。

W = now - lag_ms。相同 ID 的全部重投只计重复。首次到达且 release < W
的回执仅记为迟到，其他回执保留。每个 ID 的首份内容永远记住，包括迟到件。
按 (release, id) 顺序提交已缓存且 release < W 的回执。等于 W 仍须等待。
每类估计从 index=110、scan=1100 毫秒开始，提交时更新为
max(1.0, 0.8 * old + 0.2 * (release - start))。不做中途舍入。
返回 (本次更新列表, 本批重复件数, 本批迟到件数)，更新列表的每项都是
(release, id, kind, gap, 更新后的估计)。空批次也会推进 W。
"""


class CallbackBuffer:
    def __init__(self, lag_ms=20):
        # 先写构造函数与输入验证，再做批内去重、保留或丢弃、按序提交。
        raise NotImplementedError

    def tick(self, now, events=()):
        raise NotImplementedError
