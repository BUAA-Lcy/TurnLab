"""探测设备或对比页边界两侧的单查询 GQA。默认运行 CUDA，不会自动改用 CPU。"""
import argparse
import csv
from datetime import datetime, timezone
from importlib import import_module
import json
from pathlib import Path
import platform
import subprocess

from . import __version__
from .common import save, write_text


def _nvidia_smi():
    """Driver visibility is independent of devices available to this Python."""
    command = ["nvidia-smi", "--query-gpu=index,name,memory.total,driver_version",
               "--format=csv,noheader,nounits"]
    try:
        result = subprocess.run(command, capture_output=True, text=True,
                                timeout=8, check=True, errors="replace")
        cards = []
        for index, name, memory, driver in csv.reader(result.stdout.splitlines(),
                                                       skipinitialspace=True):
            cards.append(dict(index=int(index), name=name, driver=driver,
                              memory_mib=int(memory) if memory.isdigit() else None))
        return dict(cards=cards, error=None)
    except (OSError, ValueError, csv.Error, subprocess.SubprocessError) as exc:
        return dict(cards=[], error=str(exc))


def doctor():
    """Read-only probe. No installs, model downloads, compilation or test kernels."""
    smi = _nvidia_smi()
    packages, errors = {}, {}
    cuda = dict(build=None, available=False, devices=[], current=None)
    for name in ("numpy", "torch", "triton"):
        try:
            module = import_module(name)
            if name == "triton":
                import_module("triton.language")
            packages[name] = module.__version__
        except Exception as exc:  # Missing packages and broken native libraries differ.
            errors[name] = str(exc)
            continue
        if name == "torch":
            try:
                cuda["build"] = module.version.cuda
                if cuda["build"] and module.cuda.is_available():
                    for index in range(module.cuda.device_count()):
                        props = module.cuda.get_device_properties(index)
                        cuda["devices"].append(dict(index=index, name=props.name,
                                                    memory_bytes=props.total_memory,
                                                    capability=[props.major, props.minor]))
                    cuda["current"] = module.cuda.current_device()
                    cuda["available"] = bool(cuda["devices"])
            except Exception as exc:
                errors["torch.cuda"] = str(exc)
    guidance = []
    if smi["error"] or not smi["cards"]:
        guidance.append("nvidia-smi 未读到显卡。检查驱动、命令路径和容器设备映射。")
    if "numpy" in errors:
        guidance.append("当前 Python 无法导入 NumPy。检查虚拟环境和 requirements.txt。")
    if "torch" in errors or not cuda["build"]:
        guidance.append("需要能导入的 CUDA 版 PyTorch。按 docs/gpu.md 核对安装环境。")
    elif not cuda["available"]:
        guidance.append("PyTorch 无法使用 CUDA。检查驱动、CUDA_VISIBLE_DEVICES 和设备权限。")
    if "triton" in errors:
        guidance.append("需要能导入 triton.language 的 Triton。请检查与 PyTorch 的版本组合。")
    can_try = cuda["available"] and not errors
    if can_try:
        guidance.append("可以尝试 CUDA 实验。仍需实际编译、执行并核对数值。")
    return dict(schema="turnlab/doctor/1", system=platform.system(), machine=platform.machine(),
                python=platform.python_version(), smi=smi, packages=packages, errors=errors,
                torch_cuda=cuda, can_try_cpu="numpy" in packages, can_try_cuda=can_try,
                guidance=guidance)


def _report(summary):
    cfg = summary["config"]
    device = summary["device"] if summary["backend"] == "cuda" else "CPU"
    lines = ["# 页边界实验", "",
             f'设备 {device} · {summary["dtype"]}',
             f'每页 {cfg["page"]} 个位置，布局 {cfg["layout"]}，测量顺序 {cfg["order"]}，'
             f'每种长度 {cfg["repeat"]} 次。三个长度均通过数值对照。', "",
             "| 长度 | 页数 | 空槽 | K/V 分配字节 | 中位数 ms | P95 ms | 最大绝对误差 |",
             "|---:|---:|---:|---:|---:|---:|---:|"]
    for row in summary["rows"]:
        lines.append("| {length} | {pages} | {tail_tokens} | {allocated_bytes} | "
                     "{median_ms:.6g} | {p95_ms:.6g} | {max_abs_error:.3g} |".format(**row))
    timing = ("CUDA 测量同一流中 start 与 stop 两个事件之间的时间，不含装页、数据传输和首次编译。"
              "极短内核可能让设备等候主机提交后续指令，所以不能把事件间隔等同于纯内核执行时间。"
              if summary["backend"] == "cuda" else
              "CPU 测量 Python 端调用分页注意力的墙钟时间，包含调用开销，不含装页。")
    lines += ["", "K/V 字节只计单层单序列数据区。页表、临时张量和分配器开销另计。",
              timing, "一次三点测量无法证明延迟变化由多一页引起。",
              "保持其余配置不变，反转执行顺序并换用页内三点复测。详见 docs/gpu.md。"]
    return "\n".join(lines) + "\n"


def run(out=None, *, backend="cuda", length=512, page=32, repeat=100,
        layout="shuffle", order="asc"):
    """Reserve a fresh directory and publish summary.json only after all checks."""
    if (backend not in ("cpu", "cuda") or layout not in ("identity", "shuffle")
            or order not in ("asc", "desc")):
        raise ValueError("请检查 backend、layout 和 order。")
    if length < 2 or page < 1 or not 1 <= repeat <= 10000:
        raise ValueError("中心长度至少为 2，页大小为正，重复次数为 1 至 10000。")
    if backend == "cuda" and page not in (16, 32, 64):
        raise ValueError("CUDA 教学内核支持的页大小为 16、32、64。")
    started = datetime.now(timezone.utc)
    dest = Path(out) if out is not None else Path("runs") / f"boundary-{backend}-{started:%Y%m%d-%H%M%S-%f}"
    dest.mkdir(parents=True, exist_ok=False)
    config = dict(length=length, page=page, repeat=repeat, layout=layout, order=order)
    current = None
    try:
        if backend == "cuda":
            info = doctor()
            save(dest / "doctor.json", info)
            if not info["can_try_cuda"]:
                raise RuntimeError(" ".join(info["guidance"]) + " 未切换到 CPU。")
            from .gpu_attention import benchmark
        else:
            try:
                from .attention import benchmark
            except ImportError as exc:
                raise RuntimeError("CPU 路径需要 NumPy。请在当前虚拟环境安装 requirements.txt。") from exc
        from .attention import parser, check_config
        args = parser(gpu=backend == "cuda").parse_args([])
        args.page, args.repeat, args.layout = page, repeat, layout
        args.length = length + 1
        check_config(args)
        config.update(heads=args.heads, kv_heads=args.kv_heads, dim=args.dim, seed=args.seed)
        method = "triton_paged" if backend == "cuda" else "paged"
        rows = []
        lengths = [length - 1, length, length + 1]
        if order == "desc":
            lengths.reverse()
        for current in lengths:
            args.length = current
            raw = benchmark(args)
            filename = f"{current}.json"
            save(dest / filename, raw)
            if not all(m["passed"] for m in raw["methods"]):
                raise RuntimeError(f"{filename} 中有数值对照失败，请先检查误差和尾页掩码。")
            stats = next(m for m in raw["methods"] if m["name"] == method)
            row = {k: raw["cache"][k] for k in ("pages", "tail_tokens", "valid_bytes", "allocated_bytes")}
            rows.append(dict(length=current, raw=filename, **row, **stats))
        summary = dict(schema="turnlab/boundary/1", status="ok", version=__version__,
                       started_utc=started.isoformat(), backend=backend, device=raw["device"],
                       dtype=raw.get("dtype", "fp32 storage, fp32 accumulation"),
                       config=config, runtime=raw["runtime"], atol=raw["atol"], rtol=raw["rtol"],
                       rows=sorted(rows, key=lambda row: row["length"]))
        write_text(dest / "report.md", _report(summary))
        save(dest / "summary.json", summary)
    except Exception as exc:
        save(dest / "failure.json", dict(status="failed", backend=backend, config=config,
                                         length=current, error=type(exc).__name__, detail=str(exc)))
        raise RuntimeError(f"{exc}\n诊断记录见 {dest / 'failure.json'}") from exc
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    probe = commands.add_parser("doctor", help="检查驱动、Python 包和 CUDA 可见性")
    probe.add_argument("--out", type=Path, help="可选的新文件路径")
    lab = commands.add_parser("run", help="测量中心长度及其前后各一个位置",
                              formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    lab.add_argument("--backend", choices=("cuda", "cpu"), default="cuda", help="测量设备")
    lab.add_argument("--out", type=Path, help="新的输出目录，默认按时间创建")
    lab.add_argument("--length", type=int, default=512, help="中心长度")
    lab.add_argument("--page", type=int, default=32, help="每页位置数")
    lab.add_argument("--repeat", type=int, default=100, help="每种长度的计时次数")
    lab.add_argument("--layout", choices=("shuffle", "identity"), default="shuffle", help="页表布局")
    lab.add_argument("--order", choices=("asc", "desc"), default="asc", help="长度执行顺序")
    args = vars(parser.parse_args())
    try:
        if args.pop("command") == "doctor":
            report = json.dumps(doctor(), ensure_ascii=False, indent=2)
            if path := args["out"]:
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("x", encoding="utf-8") as out:
                    out.write(report + "\n")
            print(report)
        else:
            dest = run(**args)
            print((dest / "report.md").read_text(encoding="utf-8"))
            print(dest / "summary.json")
    except FileExistsError as exc:
        parser.error(f"{exc.filename} 已存在，请选择新路径。")
    except (ValueError, RuntimeError, OSError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
