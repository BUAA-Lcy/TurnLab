"""Assemble the same offline experiment, calculations and test in both readers."""
from html import escape
from itertools import product
from pathlib import Path
import re

from tools.edition import read_lesson
from tools import page_book
from turnlab.axes import material as axes_material
from turnlab.common import read
from turnlab import tp, tp_run, prefix_edit, prefix_bench, prefix_plan, sync_bench, streams, stream_device, lease, lease_device, receipts, commit_race, batching, tiles, gemm, gemm_bench, roofline, kv_traffic
from turnlab.transpose import FLAGS, METHODS, ORDERS, SCHEMA, source_id

ROOT = Path(__file__).resolve().parents[1]


def asset(name):
    return (ROOT / 'tools/journey' / name).read_text(encoding='utf-8')


def scripts():
    return '\n;'.join(asset(n) for n in ('exam.js', 'dispatch.js', 'tiles.js', 'axes.js', 'records.js', 'warp.js', 'roof.js', 'gemm.js', 'batch.js', 'page_net.js', 'weights.js', 'position.js', 'receipts.js', 'lease.js', 'prefix.js', 'tp.js', 'sync.js', 'streams.js', 'lesson.js'))


def document(name, convert):
    text = (ROOT / 'docs' / (name + '.md')).read_text(encoding='utf-8')
    return convert(text.split('\n', 1)[1])


def handout(name, convert, answers=True):
    text = document(name, convert).replace('<button>复制</button>', '')
    if not answers:
        return text
    question, solution = text.split('<h2>参考解答</h2>')
    return question + '<details><summary>参考解答</summary>' + solution + '</details>'


def blank_timeline():
    """Millisecond grid for pencil work, visible only in the printout."""
    labels = ('整体淘汰 · 甲', '整体淘汰 · 乙', '裁尾 · 甲', '裁尾 · 乙')
    marks = ''.join(f'<i>{i if i % 2 == 0 else ""}</i>' for i in range(25))
    rows = ''.join(f'<span>{label}</span>' + '<i></i>' * 24 for label in labels)
    return ('<div class="j-grid"><p><strong>作图</strong>　每格 1 ms。标出两轮服务、工具用时、排队和各自的截止时刻。</p>'
            + '<div><span>时刻（ms）</span>' + marks + rows + '</div></div>')


def material(convert, book):
    lab = read(ROOT / 'examples/journey.json')
    axes = list(product([2, 3, 4, 5], [2, 8, 9], [True, False], [False, True]))
    actual = [(x['blocks'], x['gap_ms'], x['valid'], x['trim']) for x in lab['cases']]
    if lab['schema'] != 'turnlab/journey/1' or sorted(actual) != sorted(axes):
        raise ValueError('incomplete experiment grid')
    exam = read(ROOT / 'course/journey_exam.json')
    titles = {ref: book[ref] for ref in ('ch2-2', 'ch2-4', 'ch2-5', 'ch25-5', 'ch3-1', 'ch3-2', 'ch3-3', 'ch3-4', 'ch6-1', 'ch6-2', 'ch10-3', 'ch10-4', 'ch7-1', 'ch9-3', 'ch9-1', 'ch16-4', 'ch14-2', 'ch27-7', 'ch14-4', 'ch15-4', 'ch20-5', 'ch6-3', 'ch6-4', 'ch7-3', 'ch8-1', 'ch8-2', 'ch8-3', 'ch5-2', 'ch5-4', 'ch8-4')}
    for key in ('01', '02', '03', '04', '05', '06', '07', '09', '10', '11', '17', '18'):
        headings = re.findall(r'^## (.+)$', read_lesson(key).text, re.M)
        for n, label in enumerate(headings, 1):
            titles[f'c{key}s{n}'] = f'{key}.{n}　{label}'
    for group in exam['groups']:
        for q in group['items']:
            if q['ref'] not in titles:
                raise ValueError('missing review target ' + q['ref'])
    math, n = re.subn(r'<p><strong>解</strong>(.*?)</p>',
                      r'<details><summary>核对解答</summary><p>\1</p></details>',
                      document('数学准备', convert))
    if n != 3:
        raise ValueError('expected three worked solutions')
    sheet = document('综合实验', convert).replace('<button>复制</button>', '')
    for label in ('实验一', '实验二', '复现实验'):
        before, after = sheet.split('<h2>' + label, 1)
        grid = blank_timeline() if label == '实验一' else ''
        sheet = before + grid + '<h2 class="j-break">' + label + after
    body, answers = sheet.split('<h2>参考推导</h2>')
    sheet = body + '<details class="j-solutions"><summary>参考推导</summary>' + answers + '</details>'
    dispatch = read(ROOT / 'examples/dispatch.json')
    single = read(ROOT / 'examples/intervention.json')
    if (dispatch.get('schema') != 'turnlab/dispatch/1'
            or dispatch['fields'] != ['id', 'turn', 'ready', 'start', 'end', 'hit']
            or [r['seed'] for r in dispatch['records']] != list(range(101, 133))
            or single.get('schema') != 'turnlab/intervention/1'
            or [r['seed'] for r in single['records']] != [101, 108]
            or any(len(r['whole']) != 192 or len(r['trim']) != 192 or len(r['deadlines']) != 96
                   for r in dispatch['records'])
            or any(len(r['trials']) != 96 or any('patches' not in t for t in r['trials'])
                   for r in single['records'])):
        raise ValueError('check the paired dispatch and intervention archives')
    proof = handout('单次干预', convert)
    primer = handout('从点积到分组查询', convert)
    # Only the four worked examples enter the offline reader. The archive tests
    # reconstruct all eight cases, including unequal queries, without PyTorch.
    devices = {}
    for device in ('cpu', 'mps'):
        record = read(ROOT / f'examples/sdpa-{device}.json')
        if record['device'] != device or record['schema'] != 'turnlab/sdpa/1':
            raise ValueError('invalid stored SDPA example')
        devices[device] = dict(hardware=record['hardware'], version=record['torch'],
                               results=[{key: [row[0] for row in item[key][0]]
                                         for key in ('square','offset','upper_left')}
                                        for item in record['results'][:4]])
    tiled = dict(**tiles.material(), devices=devices,
                 text=handout('从一行到整幅注意力图', convert),
                 manual=handout('因果分块实验', convert, answers=False))
    warp = dict(text=handout('从矩阵转置到合并访存', convert),
                manual=handout('转置实验', convert, answers=False),
                version=source_id(), schema=SCHEMA, flags=FLAGS, methods=METHODS, orders=ORDERS)
    roof = dict(text=handout('从读写量到计算时间', convert),
                manual=handout('屋顶线实验', convert, answers=False),
                kv=[kv_traffic.account(t, kv_heads=h) for t,h in product((511,512,513),(1,2,4,8))],
                times=[roofline.model(240000000, 6000000, time_us=t) for t in (1, 3, 4, 5)],
                columns=[roofline.gemm(n=n) for n in (16, 17)],
                squares=[dict(roofline.square(n, r, p, b), device=i)
                         for i, (p, b) in enumerate(((120, 1.5), (240, 1.5), (120, 3), (240, 3)))
                         for n, r in product((384, 480, 768), (1, 2, 4))])
    weights = dict(**page_book.material(),
                   text=handout('从词元编号到模型输出', convert),
                   manual=handout('权重与逐词元生成实验', convert, answers=False))
    record = read(ROOT / 'examples/position.json')
    if (record.get('schema') != 'turnlab/position/1' or record['shift'] != 7
            or record['checkpoint_sha256'] != weights['digest']
            or [(r['reuse'],r['count']) for r in record['groups']] != [(4,224),(2,224)]):
        raise ValueError('请用本课权重复核旋转位置实验')
    position = dict(record=record, text=handout('从平面旋转到相对位置', convert),
                    manual=handout('旋转位置实验', convert, answers=False))
    archive = read(ROOT / 'examples/receipts.json')
    receipts.verify(archive)
    race = commit_race.material()
    commit_race.verify(race)
    diagnostic = dict(runs=archive['runs'], race=race,
                      text=handout('从工具回执到结论发布', convert),
                      manual=handout('回执与条件提交实验', convert, answers=False))
    lifetime = lease.material()
    lease.verify(lifetime)
    observed = []
    for device in ('cpu', 'mps'):
        row = read(ROOT / f'examples/lease-{device}.json')
        lease_device.verify(row)
        if row['device'] != device:
            raise ValueError('物理页实验记录的设备不符')
        observed.append(row)
    lifetime.update(devices=observed, text=handout('取消请求后哪一页可以再用', convert),
                    manual=handout('取消与物理页回收实验', convert, answers=False))
    flow = streams.material()
    streams.verify(flow)
    observed = []
    for device in ('cpu', 'mps'):
        row = stream_device.load(ROOT / f'examples/streams-{device}.json')
        if row['device'] != device:
            raise ValueError('执行流实验记录的设备不符')
        observed.append(row)
    flow.update(devices=observed, text=handout('两次读取应该等哪一个事件', convert),
                manual=handout('执行流与事件实验', convert, answers=False))
    timed = [sync_bench.load(ROOT / f'examples/sync-{device}.json') for device in ('cpu', 'mps')]
    if [d['device'] for d in timed] != ['cpu', 'mps']:
        raise ValueError('计时实验记录的设备不符')
    flow['timing'] = dict(devices=timed, text=handout('完成、发现与归还', convert))
    ref = prefix_bench.book_reference()
    records = []
    for device in ('cpu','mps'):
        raw = read(ROOT / f'examples/prefix-{device}.json')
        checked = prefix_bench.audit(raw, ref)
        if raw['device'] != device:
            raise ValueError('续算实验的设备不符')
        raw.pop('traces')
        fault = prefix_edit.load(ROOT / f'examples/prefix-edit-{device}.json')
        if (fault['device'] != device or fault['model'] != ref['model']
                or [r['correct_path'] for r in fault['rows']] != [y[0] for y in checked['choices']]):
            raise ValueError('错页实验与全量参照不一致')
        records.append(dict(info=raw, proof=checked, edits=fault['rows']))
    prefix = dict(ref=ref, records=records, groups=prefix_plan.groups(),
                  text=handout('留下两页，能少算多少', convert))
    sample = tp_run.load(tp_run.SAMPLE, ref)
    if sample['backend'] != 'gloo':
        raise ValueError('张量并行样本须来自 Gloo')
    parallel = dict(info=sample, proof=tp_run.audit(sample, ref),
                    examples=[tp.example(b) for b in range(-30, 1)],
                    text=handout('两台设备怎样合算一层', convert))
    # The browser needs the shapes and timings. Raw shards remain in the archive.
    for item in sample['ranks']:
        for run in item['runs']:
            del run['data']
    batch = dict(runs=batching.material(),
                 text=handout('从一批请求到每一轮计算', convert),
                 manual=handout('连续批处理实验', convert, answers=False))
    matrix = dict(**gemm.material(), roof=roof, text=handout('从内积到分块矩阵乘法', convert),
                  manual=handout('矩阵乘法实验', convert, answers=False),
                  seed=gemm_bench.SEED, warmup=gemm_bench.WARMUP, maxFlops=gemm_bench.MAX_FLOPS,
                  schema=gemm_bench.SCHEMA, version=gemm_bench.source_id(),
                  runner=gemm_bench.runner_id(), flags=gemm_bench.FLAGS,
                  orders=[gemm_bench.orders(methods, 2*len(methods))
                          for methods in (gemm_bench.METHODS, gemm_bench.TRITON_METHODS)])
    return dict(lab=lab, math=math, exam=exam, titles=titles, sheet=sheet, gemm=matrix,
                primer=primer, axes=axes_material(), batch=batch, weights=weights, position=position, receipts=diagnostic,
                lease=lifetime, streams=flow, prefix=prefix, tp=parallel, tiled=tiled, warp=warp,
                dispatch=dispatch, single=single, proof=proof)


def _static_times(sample):
    rows = []
    for n, order in enumerate(sample['orders']):
        times = [rank['runs'][m]['ns'][n] for m in range(2) for rank in sample['ranks']]
        cells = ''.join(f'<td>{t/1e6:.6f}</td>' for t in times)
        rows.append(f'<tr><td>{n+1}</td>{cells}</tr>')
    return ('<p>CPU · Gloo。单位为毫秒。奇数轮先全收集，偶数轮先全规约。</p>'
            '<div class="j-table"><table><thead><tr><th>轮次</th>'
            '<th>收集 0</th><th>收集 1</th><th>规约 0</th><th>规约 1</th>'
            '</tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div>')


def static_study(data):
    """Keep new chapter links useful in phone viewers without script execution."""
    parts = ['<div class="j-book"><details class="a-text"><summary id="axes">从点积到分组查询</summary>',
             '<div id="axes-read">',data['primer'],'</div>',
             '<p id="axes-check">可用例 2 比较两种算法，再做迁移练习。在电脑上用 practice/axes_starter.py 作答。</p>',
             '</details><details class="a-text t-reading"><summary id="axes-tiles">从一行到整幅注意力图</summary>',
             data['tiled']['text'], '<div class="t-manual">', data['tiled']['manual'], '</div>',
             '</details><details class="a-text"><summary id="warp-read">从矩阵转置到合并访存</summary>',
             '<div id="warp">', data['warp']['text'], '</div></details>',
             '<details class="a-text"><summary id="warp-run">转置实验</summary>', data['warp']['manual'],
             '</details><details class="a-text"><summary id="gemm-read">从内积到分块矩阵乘法</summary>',
             '<div id="gemm" class="g-theory">', data['gemm']['text'], '</div>',
             '<p id="gemm-scale">请比较 16 列与 17 列所需的输出块数。在电脑上使用 python -m turnlab.gemm count --n 17 复算。</p></details>',
             '<details class="a-text rf-reading"><summary id="gemm-roof">从读写量到计算时间</summary>',
             data['gemm']['roof']['text'], '<div class="rf-manual">', data['gemm']['roof']['manual'], '</div></details>',
             '<details class="a-text"><summary id="gemm-run">矩阵乘法实验</summary>', data['gemm']['manual'],
             '</details><details class="a-text p-handout"><summary id="weights">从词元编号到模型输出</summary>',
             data['weights']['text'], '<div><h2>权重与逐词元生成实验</h2>', data['weights']['manual'], '</div>',
             '</details><details class="a-text p-handout"><summary id="position">从平面旋转到相对位置</summary>',
             '<div id="position-read">', data['position']['text'], '</div>',
             '<p id="position-lab">可按例 4 在方格纸上比较旧键和新键，再根据下列读数复核。</p>',
             '<div id="position-run"><h2>旋转位置实验</h2>', data['position']['manual'], '</div>',
             '</details><details class="a-text p-handout"><summary id="receipts">从工具回执到结论发布</summary>',
             '<div id="receipts-read">', data['receipts']['text'], '</div>',
             '<p id="receipts-race">用纸条排列四个操作。按例 4 每做一步记一次结果，检查哪一步出现过期结论。</p>',
             '<div id="receipts-run"><h2>回执与条件提交实验</h2>', data['receipts']['manual'], '</div>',
             '</details><details class="a-text p-handout"><summary id="lease">取消请求后，哪一页可以再用</summary>',
             '<div id="lease-read">',data['lease']['text'],'</div>',
             '<p id="lease-compare">可在例 4 的表格中补上两次读取时的等待格数，再按下方手册核对三种方法。</p>',
             '<div id="lease-run"><h2>取消与物理页回收实验</h2>', data['lease']['manual'], '</div>',
             '</details><details class="a-text p-handout"><summary id="streams">两次读取，应该等哪一个事件</summary>',
             '<div id="streams-read">', data['streams']['text'], '</div>',
             '<p id="streams-check">请用五张纸片排出例 1 的十种次序，按例 2 核对提前归还与实际读错的次数。</p>',
             '<div id="streams-run"><h2>执行流与事件实验</h2>', data['streams']['manual'], '</div>',
             '<div id="streams-time"><h2>完成、发现与归还</h2>', data['streams']['timing']['text'], '</div>',
             '</details><details class="a-text p-handout"><summary id="prefix">留下两页，能少算多少</summary>',
             '<div id="prefix-read">', data['prefix']['text'], '</div>',
             '</details><details class="a-text p-handout"><summary id="tp">两台设备怎样合算一层</summary>',
             '<div id="tp-read">', data['tp']['text'], '</div>',
             '<p id="tp-run">请按实验四的方法，从随书记录中选取一对，计算两种方法的用时差。</p>',
             _static_times(data['tp']['info']),
             '</details><details class="a-text b-handout"><summary id="batch">从一批请求到每一轮计算</summary>',
             data['batch']['text'], '<div><h2>连续批处理实验</h2>', data['batch']['manual'], '</div>',
             '</details><details><summary id="journey-math">综合实验的数学准备</summary>',
             data['math'], '</details><details><summary id="journey">综合实验　两次推理之间</summary>',
             data['sheet'], '</details><details><summary id="journey-exam">',
             escape(data['exam']['title']), '</summary>']
    for group in data['exam']['groups']:
        parts.append(f'<h3>{escape(group["title"])}</h3><p>{escape(group["given"])}</p>')
        for q in group['items']:
            parts.append(f'<p>{escape(q["prompt"])}（{escape(q["unit"])}）</p>'
                         f'<details><summary>核对解答</summary><p>{escape(q["solution"])}</p>'
                         f'<a href="#{q["ref"]}">复习本题</a></details>')
    return (''.join(parts) + '</details><details><summary id="dispatch">调度实验　单次干预与派发次序</summary>'
            + '<p id="dispatch-108-35-queue">阅读第 18 课的两组逐次记录后，在下方计算只改变一次申请的结果。</p>'
            + '<div id="dispatch-101-59-once">' + data['proof'] + '</div></details></div>')
