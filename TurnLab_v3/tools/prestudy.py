"""The same worked pairs, lesson anchors and answer keys for both offline readers."""
from html import escape
from pathlib import Path
import re

from tools.catalog import COURSE
from tools.edition import read_lesson

HERE = Path(__file__).with_name('prestudy')
GROUPS = ['数表与计量', '注意力与缓存', '观测与决策', '样本与比较']


def asset(name):
    return (HERE / name).read_text(encoding='utf-8')


def question(ask, unit, key, hint, error, why, solution):
    return dict(ask=ask, unit=unit, key=key, hint=hint, error=error, why=why, solution=solution)


def topic(group, slug, name, section, lesson, heading, stem, table, first, change):
    return dict(group=GROUPS[group], slug=slug, name=name, section=section, lesson=lesson,
                heading=heading, stem=stem, table=table, questions=[first, change])


# A second question changes the interpretation of a quantity, not just the digits.
PAIRS = [
    topic(0, 'offset', '下标与地址', 'ch1-3', '17', '并行计算与地址映射',
          '数表按行连续存放，行尾没有空隙。行号、列号都从 0 起，每个元素占 2 字节。',
          [['行号', '列 0', '列 1', '列 2'], ['0', '甲', '乙', '丙'], ['1', '丁', '戊', '己']],
          question('戊的首字节与甲的首字节相距多少字节？', '字节', 8,
                   '从甲开始，每越过一个元素就前进 2 字节。',
                   4, '4 是越过的元素个数。再看看每个元素有多宽。',
                   '戊前面有完整的一行和第二行的一个元素。共越过 1 × 3 + 1 = 4 个元素，故相距 4 × 2 = 8 字节。'),
          question('若每行末尾另留 2 字节空隙，己的首字节与甲的首字节相距多少字节？', '字节', 12,
                   '从上一行的开头到下一行的开头，要经过几个元素和几段空隙？',
                   10, '按连续存放计算会得 10。到达己以前还经过了一段空隙。',
                   '第一行连同空隙共占 3 × 2 + 2 = 8 字节。再越过丁、戊，相距 8 + 2 × 2 = 12 字节。第二行末的空隙在己之后。')),
    topic(0, 'rate', '传输量与时间', 'ch1-4', '17', '有效数据量、分配容量与访存量',
          '将一份 600 MB 的数据从甲地送往乙地。按十进制换算，1 GB = 1 000 MB，1 B = 8 bit。约定全程达到给定速率，其他开销忽略。',
          [['线路', '甲线', '乙线'], ['速率', '12 GB/s', '12 Gb/s']],
          question('经甲线传完这份数据，要多少毫秒？', 'ms', 50,
                   '先求 1 ms 内能传多少 MB。',
                   400, '甲线的 B 表示字节，与 MB 中的 B 一致。',
                   '12 GB/s = 12 000 MB/s = 12 MB/ms。600 ÷ 12 = 50，故需 50 ms。'),
          question('改用乙线，用时比走甲线多多少毫秒？', 'ms', 350,
                   '先把小写 b 表示的位换成字节，再求两次用时的差。',
                   400, '400 ms 是乙线的用时，题目问比甲线多用的时间。',
                   '12 Gb/s = 1.5 GB/s = 1.5 MB/ms。乙线用时为 600 ÷ 1.5 = 400 ms。两次相差 400 − 50 = 350 ms。')),
    topic(0, 'dot', '内积与转置', 'ch3-1', '01', '查询头与共享键值头',
          '矩阵 A 如表。B 是 A 的转置，即 A 的每一行按原顺序写成 B 的一列。行、列的编号从 1 起。',
          [['A', '第 1 列', '第 2 列', '第 3 列'], ['第 1 行', '2', '1', '3'], ['第 2 行', '1', '4', '2']],
          question('求乘积 AB 的第 1 行第 2 列的数。', '', 12,
                   '把 B 的第 2 列抄在 A 的第 1 行下方，再对齐相乘。',
                   14, '14 是 A 的第 1 行与它自身的内积。B 的第 2 列取自哪一行？',
                   'B 的第 2 列来自 A 的第 2 行。对应相乘再相加，得 2 × 1 + 1 × 4 + 3 × 2 = 12。'),
          question('若交换两个矩阵的次序，求 BA 的第 1 行第 2 列的数。', '', 6,
                   '先写 B 的第 1 行。现在每一组内积只有两项。',
                   12, '12 来自两行的内积。交换次序以后，要取 A 的两列。',
                   'B 的第 1 行是（2，1），A 的第 2 列是（1，4）。2 × 1 + 1 × 4 = 6。AB 是二阶方阵，BA 是三阶方阵。')),
    topic(1, 'weight', '分数与权重', 'ch6-2', '01', '分块计算与在线归一化',
          '某个查询能看见甲、乙两个位置。把各位置分数的指数值除以指数值之和，便得到权重。表中每个值只有一个分量。',
          [['位置', '甲', '乙'], ['指数值', '1', '3'], ['值', '4', '12']],
          question('用两个权重分别乘对应的值，再相加。结果是多少？', '', 10,
                   '两项权重的和应等于 1。',
                   40, '1 × 4 + 3 × 12 只是分子，还须除以指数值之和。',
                   '甲、乙的权重为 1/4 和 3/4。输出为 (1 × 4 + 3 × 12) ÷ 4 = 10，介于 4 和 12 之间。'),
          question('两个分数同时减去同一个常数，两个指数值都缩小为原来的一半。输出变为多少？', '', 10,
                   '分子和分母分别变为原来的几分之几？',
                   5, '若只把分子减半会得到 5。归一化时分母也变了。',
                   '新的分子为 20，分母为 2，商仍为 10。分数同时平移，指数值乘上同一个正数，权重不变。')),
    topic(1, 'pages', '页号与页数', 'ch7-3', '02', '从词元位置到存储地址',
          '每页存放 4 个词元。逻辑页号和位置编号均从 0 起。各页顺次写满，最后一页可以不满。',
          [['页号', '0', '1', '2'], ['位置', '0 至 3', '4 至 7', '8 至 11']],
          question('已写入 8 个词元。最后一个词元所在的逻辑页号是多少？', '号', 1,
                   '写出第 8 个词元的位置编号。',
                   2, '2 是已占用的页数，也是下一页的编号。最后写入的是位置 7。',
                   '第 8 个词元的编号为 8 − 1 = 7。由 7 = 4 × 1 + 3，页号为 1，页内偏移为 3。'),
          question('再写入 1 个词元。此时一共占用几页？', '页', 3,
                   '末页只写了一个位置，仍须分给它一整页。',
                   2, '2 是新词元的页号。页号从 0 起，数页时从 1 起。',
                   '第 9 个词元占据位置 8，落在第 2 号页。0、1、2 号页共 3 页。')),
    topic(1, 'reuse', '相同与可复用', 'ch7-1', '05', '复用长度的计算',
          '每页两个位置。旧输入已保存两页键和值，未保存输出分数。恢复时只沿用从左起完整相同的页。模型和位置编号不变。',
          [['输入', '0', '1', '2', '3'], ['旧', '甲', '乙', '丙', '丁'], ['新', '甲', '乙', '丙', '戊']],
          question('按表中的新输入恢复，最多能沿用多少个位置？', '个', 2,
                   '把连续相同的位置每两个圈在一起，剩下的单格不算。',
                   3, '前三格相同，但丙和戊在同一页。只允许整页复用。',
                   '相同前缀有三格。第一页上的甲、乙均未变，第二页的丁改成了戊。可沿用 2 个位置。'),
          question('另做一次试验，新输入与旧输入完全相同。仍须用末位的输出选择下一个词元，至少要重算几个位置？', '个', 2,
                   '缓存中有末位的词表分数吗？重算范围以页为单位。',
                   0, '虽然两页相同，键和值中却没有可以直接选取下一个词元的分数。',
                   '必须重新得到末位的输出。恢复时只能按整页截取，所以重算含丙、丁的一页，共 2 个位置。若另存末位分数，结论可能改变。')),
    topic(2, 'paths', '并行与等待', 'ch14-2', '04', '从依赖关系推算时间',
          '甲、乙两项查询都从时刻 0 开始。丙要用两项查询的结果。每项工作一旦具备开始条件就立即执行，资源充足。',
          [['工作', '甲', '乙', '丙'], ['用时（ms）', '4', '9', '3']],
          question('从发出查询到丙完成，一共用多少毫秒？', 'ms', 12,
                   '在一条时间轴上标出甲和乙的完成时刻。丙最早何时能开始？',
                   16, '16 是三项用时之和。甲与乙有一段时间在同时工作。',
                   '到第 9 ms，甲、乙都已完成。丙再用 3 ms，故总用时为 9 + 3 = 12 ms。'),
          question('若乙缩短为 2 ms，其他条件不变，总用时比原来减少多少毫秒？', 'ms', 5,
                   '乙变快后，丙最后要等哪一个结果？',
                   7, '乙自身节省了 7 ms，丙却还要等甲。',
                   '乙在第 2 ms 完成，甲在第 4 ms 完成。丙在第 7 ms 完成。总用时缩短 12 − 7 = 5 ms。')),
    topic(2, 'arrival', '发生与得知', 'ch9-1', '13', '一次调用的三个时刻',
          '下列时刻都取自同一时钟，以毫秒为单位。工具一收到请求就开始工作，工作完成时结果立即就绪。',
          [['事件', '工具收到', '结果就绪', '调度器读到'], ['时刻', '8', '20', '27']],
          question('调度器读到结果时，应给工具执行本身记多少毫秒？', 'ms', 12,
                   '在三个时刻中选取工具实际开始和结束的两个时刻。',
                   19, '19 ms 包含调度器尚未读到结果的那一段时间。',
                   '工具执行用时为 20 − 8 = 12 ms。结果随后又等了 27 − 20 = 7 ms。'),
          question('改为从 0 时刻起每隔 6 ms 查一次。忽略检查用时，结果就绪后还要等多少毫秒才会被发现？', 'ms', 4,
                   '找出不早于 20 的第一个检查时刻。',
                   7, '7 ms 对应原表。现在检查时刻已经改变。',
                   '第 18 ms 时结果尚未就绪，第 24 ms 首次发现，需等 24 − 20 = 4 ms。')),
    topic(2, 'mean', '平均数中的权重', 'ch10-2', '13', '工具耗时的指数移动平均',
          '一次工具调用只有快、慢两种可能。下表给出每种情形的用时和发生概率。',
          [['情形', '快', '慢'], ['耗时（ms）', '4', '20'], ['概率', '3/4', '1/4']],
          question('按表中概率计算，一次调用的期望耗时是多少毫秒？', 'ms', 8,
                   '设有四次调用，其中三次快、一次慢。先求这四次的平均耗时。',
                   12, '直接算两个数的平均，相当于假设两种情形等可能。',
                   '4 × 3/4 + 20 × 1/4 = 8。期望为 8 ms，单次调用却只可能用 4 ms 或 20 ms。'),
          question('把预计耗时初值定为 8 ms。刚测得一次慢调用，用旧估计的 3/4 加上新观测的 1/4 作更新。新估计是多少毫秒？', 'ms', 11,
                   '旧估计是一个数，新观测是另一个数。把它们分别写在两个权重下面。',
                   8, '若仍以 4 和 20 作加权平均，算出的是原来的期望。这里已给出旧估计。',
                   '8 × 3/4 + 20 × 1/4 = 11。这里的 1/4 是本次更新给新观测的权重，由算法规定。它恰好与表中的慢调用概率相等。')),
    topic(3, 'rank', '排序与百分位数', 'ch9-1', '09', '实验一　并发数与吞吐量的关系',
          '20 次成功请求的用时见下表。按最近秩法，从小到大排列后，P95 取第 ⌈0.95 × 样本数⌉ 项。第一项从 1 起计，⌈ ⌉ 表示向上取整。',
          [['用时（ms）', '2', '5', '9', '30'], ['次数', '10', '8', '1', '1']],
          question('这 20 次请求用时的 P95 是多少毫秒？', 'ms', 9,
                   '用时不超过 5 ms 的共有几次？',
                   30, '30 ms 是最大值，先求 P95 在有序样本中排第几。',
                   '0.95 × 20 = 19。前 18 项至多为 5 ms，第 19 项是 9 ms，第 20 项才是 30 ms。'),
          question('另有 1 次成功请求用时 40 ms。把它也计入后，P95 变为多少毫秒？', 'ms', 30,
                   '样本总数变为 21，向上取整后位次怎样变？',
                   9, '原第 19 项仍是 9 ms，但确定 P95 的位次要重新计算。',
                   '0.95 × 21 = 19.95，向上取整为 20。新表的第 20 项为 30 ms。')),
    topic(3, 'paired', '先相减还是先排序', 'ch9-3', '14', '实验四　测量调度代码的成本',
          '同一轮的甲、乙两种方法处理相同的输入。用时单位为毫秒。以下两种算法都按甲减乙，用三个数按大小排列后居中的数作中位数。',
          [['轮次', '一', '二', '三'], ['甲', '4', '8', '20'], ['乙', '2', '9', '5']],
          question('先分别求甲、乙的中位数，再相减。结果是多少毫秒？', 'ms', 3,
                   '分别把两行的三个数排序，记下居中的两个数各来自哪一轮。',
                   2, '2 是三个逐轮差的中位数。这一问要求先分别排序。',
                   '甲的中位数为 8，来自第二轮。乙的中位数为 5，来自第三轮。两数之差为 8 − 5 = 3 ms。'),
          question('改为每轮先相减，再求三个差的中位数。结果是多少毫秒？', 'ms', 2,
                   '用同一列中的两个数相减，保留负号。',
                   3, '若分别排序，相减的两个数可能来自不同的轮次。',
                   '按轮得 2、−1、15，排序后为 −1、2、15。中位数为 2 ms。这一算法保留了每轮的配对关系。')),
    topic(3, 'switch', '净增数与改变数', 'ch13-2', '14', '专题讨论　按时任务总数与个体差异',
          '对同样的 20 个任务，先后试用甲、乙两种策略。表中行表示甲的结果，列表示乙的结果，格中是任务数。',
          [['甲＼乙', '按时', '超时'], ['按时', '10', '2'], ['超时', '5', '3']],
          question('由甲换成乙，按时完成的任务净增几个？', '个', 3,
                   '先算两种策略各自按时完成的总数。',
                   5, '5 个由超时变为按时，同时也有任务向相反方向变化。',
                   '甲按时完成 10 + 2 = 12 个，乙为 10 + 5 = 15 个。净增 15 − 12 = 3 个。'),
          question('无论变好还是变差，按时与超时之间发生变化的一共有几个任务？', '个', 7,
                   '在表中找出行名和列名不同的两个格子。',
                   3, '净增数抵消了两个方向的部分变化。这里要统计所有发生变化的任务。',
                   '2 个原先按时的任务变为超时，另有 5 个由超时变为按时，共 2 + 5 = 7 个。仅凭两次按时总数无法还原这两个数。')),
]


def material(titles, pairs=PAIRS):
    """Resolve headings by name so reordering the practical lessons is safe."""
    topics, seen = [], set()
    for item in pairs:
        slug, lesson = item['slug'], item['lesson']
        rows = item['table']
        if (not re.fullmatch('[a-z]+', slug) or slug in seen
                or not re.fullmatch(r'\d{2}', lesson) or item['section'] not in titles
                or not re.fullmatch(r'ch[0-9]+-[0-9]+', item['section'])
                or not (COURSE / f'{lesson}.md').is_file()
                or not all(item[k].strip() for k in ('name','heading','stem'))
                or any(not c.strip() for row in rows for c in row)
                or item['group'] not in GROUPS or len(rows) < 2 or not rows[0]
                or any(len(row) != len(rows[0]) for row in rows)
                or len(item['questions']) != 2):
            raise ValueError(f'bad preparatory pair {slug}')
        for q in item['questions']:
            if (not all(type(q[k]) is int and 0 <= q[k] <= 999999 for k in ('key', 'error'))
                    or q['error'] == q['key'] or not all(q[k].strip() for k in ('ask', 'hint', 'solution', 'why'))):
                raise ValueError(f'bad key or explanation for {slug}')
        seen.add(slug)
        headings = re.findall('^## (.+)$', read_lesson(lesson).text, re.M)
        if headings.count(item['heading']) != 1:
            raise ValueError(f'unknown experimental section for {slug}')
        i = headings.index(item['heading']) + 1
        topics.append(dict(item, book=titles[item['section']], target=f'c{lesson}s{i}',
                           lab=f'{lesson}.{i}　{item["heading"]}'))
    return topics


def static(topics):
    """Paper-like fallback on phones that cannot run JavaScript."""
    parts = ['<details class="ps-print"><summary>课前自测　基础题与变式</summary>']
    for i, t in enumerate(topics, 1):
        parts.append(f'<h3>{i}　{escape(t["name"])}</h3><p>{escape(t["stem"])}</p><table>')
        for row in t['table']:
            parts.append('<tr>'+''.join(f'<td>{escape(c)}</td>' for c in row)+'</tr>')
        parts.append('</table>')
        for index, q in enumerate(t['questions']):
            parts.append(f'<p>（{index+1}）{escape(q["ask"])}</p>'
                         f'<details><summary>解答</summary><p>{escape(q["solution"])}</p></details>')
        parts.append(f'<a href="#{t["section"]}">原理篇 {escape(t["book"])}</a><br>'
                     f'<a href="#{t["target"]}">实验篇 {escape(t["lab"])}</a>')
    return ''.join(parts) + '</details>'
