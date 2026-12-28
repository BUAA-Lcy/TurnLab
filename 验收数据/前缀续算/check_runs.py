"""按文件复核配对差。支持随书记录和一组自己的采集文件。"""
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1] / 'TurnLab_v3'
sys.path.insert(0, str(LAB))
from turnlab import prefix_bench


def runs():
    for device in ('cpu','mps'):
        yield LAB/'examples'/f'prefix-{device}.json'
        for suffix in ('1','2','3','check','check2','check3'):
            yield HERE/f'{device}-{suffix}.json'


def summary(filename):
    data = prefix_bench.load(filename)
    result = prefix_bench.compare(data, 4, 'end')
    a, b = zip(*result['pairs'], strict=True)
    # 只在最后换算单位。用显示时已经舍入的数字相减会损失精度。
    return (median(a), median(b), median(a)-median(b), result['paired'], result['earlier'])


if __name__ == '__main__':
    sources = [Path(p) for p in sys.argv[1:]] or list(runs())
    print('只在第三步同步，R=4，单位 ms。')
    print('文件　从头算　续算　两列中位数之差　配对差中位数　续算较早的轮数')
    for source in sources:
        a, b, diff, paired, earlier = summary(source)
        print(source.name, f'{a/1e6:.4f}', f'{b/1e6:.4f}', f'{diff/1e6:+.4f}',
              f'{paired/1e6:+.4f}', f'{earlier}/24')

