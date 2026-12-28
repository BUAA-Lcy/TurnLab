"""Generate a local report from validated TurnLab data. No network assets needed."""
import argparse
import json
from pathlib import Path
from .common import read, write_text

ASSETS=Path(__file__).parent / "assets"


def markdown(d):
    m=d["meta"]
    rows=["# TurnLab · 实验记录", "",
          f"Python {m['python']} | {m['system']} {m['machine']} | {m['started_utc']}",
          "", "## 异步工具实验", "", "本机实测，合成工具、规则策略。", ""]
    for name,stat in d["agent"].items():
        rows.append(f"- {name} 通过 {stat['correct']}/{stat['n']}，中位数 {stat['median_ms']:.2f} ms。")
    rows+=["", "## 调度仿真", "", f"种子 {m['seed']}，{m['count']} 个任务，暂停池 {m['blocks']} 页。",
           "", "|策略|按时率|P95 毫秒|有效吞吐 任务/秒|", "|---|---:|---:|---:|"]
    for k,dataset in d["sim"].items():
        s=dataset["stats"]
        rows.append(f"|{k}|{s['ontime_rate']:.1%}|{s['p95_ms']:.1f}|{s['goodput']:.2f}|")
    rows+=["",f"固定 EDF 比较 value 与 LRU，共 {m['seeds']} 个配对种子。以下单位为百分点。",""]
    for r in d["sweep"]:
        if (r["test"],r["base"])==("value_edf","lru_edf"):
            e=r["effects"]["ontime_rate"]
            rows.append(f"- {r['preset']}  平均变化 {100*e['delta']:+.2f}，95% 重采样区间"
                        f" [{100*e['lo']:+.2f}, {100*e['hi']:+.2f}]。")
    if d.get("online"):
        o=d["online"]
        rows+=["","## 在线估计与独立种子评测","",
               f"预设 α = {o['alpha']}，开发集选择 α = {o['winner']}。"
               f"留出种子 {o['heldout'][0]} 至 {o['heldout'][-1]}，固定 EDF，按时率单位为百分点。","",
               "|负载|比较|按时率差|95% 配对区间|胜 / 平 / 负|",
               "|---|---|---:|---:|---:|"]
        for row in o["comparisons"]:
            e=row["effects"]["ontime_rate"]
            rows.append(f"|{row['preset']}|{row['test']} − {row['base']}|{e['delta']*100:+.2f}|"
                        f"{e['lo']*100:+.2f} 至 {e['hi']*100:+.2f}|"
                        f"{e['positive']} / {e['ties']} / {e['negative']}|")
        rows+=["","fixed 为固定先验，ema 使用预设权重，selected 使用开发集权重。"
               "请用 online.csv 复核配对结果，用 decision.json 检查首次准入分歧。"]
    rows+=["","模拟单服务台的条件性结果。硬件实测和模型质量需要另行验证。",""]
    return "\n".join(rows)


def render(d, lessons="", nav="", code="", reader="", *, home="", extra_css=""):
    data=json.dumps(d,ensure_ascii=False,allow_nan=False,separators=(",",":")).replace("<","\\u003c")
    parts={"style":(ASSETS/"layout.css").read_text(encoding="utf-8")+extra_css, "home":home,
           "engine":(ASSETS/"online.js").read_text(encoding="utf-8")+"\n"+(ASSETS/"dashboard.js").read_text(encoding="utf-8"),
           "nav":nav, "data":data, "lessons":lessons, "reader":reader, "code":code,
           "kind":("book desk" if home else "book") if lessons else "report",
           "title":"项目实验课" if lessons else "本次实验报告"}
    raw=(ASSETS/"template.html").read_text(encoding="utf-8")
    import re
    return re.sub(r'@@(\w+)@@',lambda m:parts[m[1]],raw)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("results")
    p.add_argument("--out",default="runs/report.html")
    a=p.parse_args()
    data=read(a.results)
    if data.get("schema")!="turnlab/1":
        p.error("expected results.json from python -m turnlab")
    write_text(a.out,render(data))

