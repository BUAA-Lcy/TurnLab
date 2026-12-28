# 单卡实验操作手册 · 越过一页需要付出什么代价

目标是在一台 NVIDIA 机器上复现同一查询在三个上下文长度下的数值和延迟，再到另一台机器重复。无需下载模型或启动推理服务。先在纸上写下页数、空槽、字节数与延迟的预测。前三项可以精确计算，最后一项需要测量。

初学线程编号时，建议先读[从矩阵转置到合并访存](从矩阵转置到合并访存.md)，再做[转置实验](转置实验.md)。该实验直接使用 `nvcc` 编译 CUDA C++ 源码，不依赖 PyTorch 或 Triton。下文的 `can_try_cuda` 字段针对分页注意力实验，不能用来判断 `nvcc` 能否编译转置程序。

学习多个输入如何复用权重时，先做[矩阵乘法实验](矩阵乘法实验.md)。实验三只需 C++17 编译器，实验四用 Linux 上的 nvcc、cuBLAS、NumPy 和 CUDA 版 PyTorch 比较五种写法，程序要求计算能力至少为 8.0。第六种 Triton 写法可选。可按[学案](../output/pdf/TurnLab_矩阵乘法学案.pdf)第 2 页分别在两台机器上记录，勿把两张卡的计时合为一组。

在讨论显存带宽前，建议先完成[从读写量到计算时间](从读写量到计算时间.md)和[屋顶线实验](屋顶线实验.md)。记录实际的精度、实现、硬件和测量范围。下面的分页计时没有单独测量显存接口的传输字节数，不能以分配容量除以中位时间充当实际带宽。

## 可选预备实验　新查询应与哪些键配对

先完成[因果分块实验](因果分块实验.md)的第一至四项。第五项用 PyTorch SDPA 检查方形与长方形掩码。重新采集只需要支持对应设备的 PyTorch 和 NumPy，无需模型权重或 Triton。项目未把 PyTorch 列入基础依赖。可按 [PyTorch 安装选择页](https://pytorch.org/get-started/locally/)选择操作系统和设备环境。运行前检查 `python -c "import torch; print(torch.__version__, torch.cuda.is_available())"`。

```bash
python -m turnlab.sdpa --read examples/sdpa-cpu.json
python -m turnlab.sdpa --read examples/sdpa-mps.json
python -m turnlab.sdpa --device cuda --out runs/4070/sdpa.json
python -m turnlab.sdpa --read runs/4070/sdpa.json
```

前两条只需 NumPy。第三条需要 CUDA 版 PyTorch。有可用 MPS 的 Mac 可将 `cuda` 改成 `mps`，并更换记录路径。在 5070 上把目录换为 `runs/5070/`。本项固定 FP32，比较数值正确性，没有强制启用 FlashAttention，也不报告设备加速比。

## 可选预备实验　同一份权重在不同设备上怎样核对

读[从词元编号到模型输出](从词元编号到模型输出.md)，再做[逐词元生成实验](权重与逐词元生成实验.md)。先复核随书的两份 FP32 记录。第一份由 PyTorch 在 CPU 上生成，第二份由 Apple M3 Pro 的 MPS 设备生成。下列命令在本机用 NumPy 重新计算参照值，无需安装 PyTorch。

```bash
python -m turnlab.page_device --read examples/page_model/cpu.json
python -m turnlab.page_device --read examples/page_model/mps.json
python -m turnlab.page_device --check
```

若在 RTX 4070 上采集，先按照下节检查驱动、PyTorch 和可用设备。这个实验使用随书的 `examples/page_model/model.npz`，无需 Triton。选取一个新文件保存原始记录。

```bash
python -m turnlab.page_device --device cuda --out runs/4070.json
python -m turnlab.page_device --read runs/4070.json
```

在 5070 上改用 `runs/5070.json`。在具备 MPS 的 Mac 上重新采集时，关闭 MPS 的 CPU 回退选项，改用 `--device mps --out runs/mps.json`。若指定设备不可用，程序报告错误。文件名便于区分实验，实际型号应查看记录中的 `hardware`。请另记驱动版本、当前解释器和运行命令。

**怎样读数**　设备每一步读入自己刚选出的词元，重算当前完整序列。NumPy 另作逐题计算。若 672 次选择都相同，每份记录可核对 1 568 行、200 704 个分量。分数、键和值各自的最大绝对差见 `max_abs`。逐项判断时，以参照分量 x 为准，允许的绝对差为 0.00003 × (1 + |x|)。第一次出现超差的分量和第一次选择不同的词元分别见 `first_value`、`first_token`。从下一步起，选择发生分歧的那道题已失去共同输入，不能再直接比较后续分数。出现数值分歧时，保留原始文件和终端输出，按相同前缀复验。

**讨论**　设备全量计算、NumPy 分页增量计算与下文的 Triton 单查询计时各检验什么？随书 CPU 和 MPS 记录只用于对照模型计算结果。两者都没有测量 NVIDIA 设备上的时延或吞吐量。

## 1　先让环境说话

在每台机器的工程根目录运行。使用全新的输出路径，或省略 `--out` 只看终端。

```bash
python -m turnlab.boundary doctor --out runs/probe.json
```

命令本身只依赖 Python 标准库。探测时会尝试导入现有包、查询当前进程可用的 CUDA 设备。不会安装依赖、下载模型或启动计时。诊断完成时返回 0，即使机器上没有 CUDA。做自动化判断时读 JSON 字段。

| 检查顺序 | 证据 | 如何定位 |
|---|---|---|
| 主机驱动 | `smi.cards`、`smi.error` | 检查主机能否运行 `nvidia-smi`，容器能否访问 GPU。此项独立记录，不作为唯一判据 |
| 当前解释器 | `python`、`packages`、`errors` | 用同一个 `python -m pip` 核对 NumPy、PyTorch 和 Triton。导入失败会保留原始原因 |
| CUDA 构建 | `torch_cuda.build` | 为空时先确认导入是否成功以及是否选择了 CUDA 构建 |
| 设备可见性 | `torch_cuda.available`、`current`、`devices` | 核对当前进程中的逻辑设备号、型号和总显存。可见设备受环境变量和容器映射影响，编号可能与主机不同 |
| 可尝试执行 | `can_try_cuda`、`can_try_cpu` | 前者要求依赖可导入且 CUDA 设备可见。后者仅检查 NumPy。真正的编译、执行和数值校验在下一步 |

**有现成环境就先测。** 需要新建时，建议在 NVIDIA 主机的 Linux 环境使用独立的 Python 3.11 或 3.12 虚拟环境。以下命令在 Bash 中执行。

```bash
python3 -m venv .venv-gpu
source .venv-gpu/bin/activate
python -m pip install -r requirements.txt
```

然后按[第 02 课的设备实验](../course/02.md)选择与机器和驱动适配的 [PyTorch CUDA 构建](https://pytorch.org/get-started/locally/)。核对 [Triton 安装条件](https://triton-lang.org/main/getting-started/installation.html) 及与该 PyTorch 环境的依赖关系。完成后保留一次依赖检查与新的探测结果。

```bash
python -m pip check
python -m turnlab.boundary doctor --out runs/probe-ready.json
```

在多卡主机上可对单次命令设置 `CUDA_VISIBLE_DEVICES=0`，例如 `CUDA_VISIBLE_DEVICES=0 python -m turnlab.boundary doctor`。实验时保持相同设置。不要根据显卡名称推断可用显存，两台机器应分别记录环境。探测结果包含版本和设备信息，错误文本还可能包含用户目录，分享前自行审阅。

## 2　先做算术，再运行内核

单层、单序列，8 个查询头共享 2 个 KV 头，头维度为 64。每个位置存 K 和 V，CUDA 路径用 FP16，合计 2 × 2 × 64 × 2 = 512 字节。每页 32 个位置。第 513 个位置需要一张新页，页中的其余位置保持空闲。

| 长度 T | 页数 P | 空槽 P × 32 − T | CUDA 有效字节 | CUDA 分配字节 | 页表字节 |
|---:|---:|---:|---:|---:|---:|
| 511 | 16 | 1 | 261632 | 262144 | 64 |
| 512 | 16 | 0 | 262144 | 262144 | 64 |
| 513 | 17 | 31 | 262656 | 278528 | 68 |

表中均为按布局推导的容量，不含额外工作区、框架分配器和输入副本。CPU 实验为 FP32，K/V 字节数翻倍，页表保持 int32。若把查询头数量 8 错代入 KV 头数量，预测值会放大到正确值的四倍。

```bash
python -m turnlab.boundary run --backend cuda --out runs/gpu-edge
```

输出目录必须未创建。省略目录时按时间生成。默认参数为 `--length 512 --page 32 --repeat 100 --layout shuffle --order asc`。中心长度至少为 2，CUDA 页大小可取 16、32、64。命令默认选择 CUDA。如果暂时在没有 CUDA 的开发机上做数值对照，需要显式指定 CPU。

```bash
python -m turnlab.boundary run --backend cpu --out runs/cpu-edge
```

## 3　怎样读实验目录

- `doctor.json` 仅 CUDA 路径生成，记录该次运行的设备可见性和软件环境。
- `511.json`、`512.json`、`513.json` 各保留一个长度的完整原始报告。看 `cache.table` 的最后一个元素，找到尾页真正的物理页号。再核对 `methods` 中的误差、容差和每次计时。
- `report.md` 给人读。`summary.json` 给程序读。只在三组计算全部通过数值对照后写出成功摘要。协议为 `turnlab/boundary/1`。按 `config` 确认参数，再按长度读取 `rows`。每行的 `raw` 指向对应的原始报告，`tail_tokens` 表示空槽数。
- 若环境检查、计算或精度校验报错，命令以非零状态退出。查看 `failure.json` 和已落盘的分组数据。参数错误或目录冲突会在启动前拒绝执行。遇到进程被强制中止导致目录不完整时，缺少成功摘要的实验一律不进入对照表。

**CUDA 计时。** `turnlab/gpu_attention.py` 先将输入舍入为 FP16，再用 FP64 生成参考。GPU 上的单查询 Triton 算子用 FP32 累加。每个长度预热十次，再在同一条 CUDA 流中依次提交起始事件、内核和结束事件。每个样本是设备记录的两个事件之间的时间，排除了装页、数据传输与首次编译。若内核极短，设备可能在主机提交下一条指令前就完成了上一条。事件间隔会计入这段空档，不能直接当作纯内核执行时间。

**CPU 计时。** `turnlab/attention.py` 先预热两轮，再随机交错 dense、online、paged 三个方法。在 Python 端用 `perf_counter_ns()` 测量每次调用的墙钟时间，包含 Python 调用开销，装页另行计时。成功摘要只提取分页方法。中位数和 P95 来自相应样本的 NumPy 统计。两条路径的精度、实现和计时机制不同，不能将两者的中位数相除作为 CUDA 加速比。

## 4　用对照实验挑战自己的解释

先写下你的推断。如果跨页后延迟上升，至少有执行顺序、页表布局、增加一次循环这几种可能影响。分开改变它们。

```bash
python -m turnlab.boundary run --order desc --out runs/gpu-reverse
python -m turnlab.boundary run --layout identity --out runs/gpu-linear
python -m turnlab.boundary run --length 500 --out runs/gpu-inside
python -m turnlab.boundary run --length 500 --order desc --out runs/gpu-inside-reverse
```

1. 比较 512 到 513 的中位数差，颠倒顺序后差值是否仍同向？`desc` 改变执行顺序，摘要仍按长度升序呈现。
2. 使用 `identity` 后物理页按逻辑顺序排列。查看误差是否仍合格、延迟差是否变化。即使输出正确，也不能单靠它断言每个位置的映射正确。运行 `python -m unittest tests.test_attention.AttentionTests.test_permutation_invariance_does_not_prove_correct_mapping` 查看反例。
3. 长度 499、500、501 同在 16 页内。比较两组相邻差值，记录运行间波动。同一随机种子可复现每个长度的输入，但不同形状不保证共享相同 K/V 前缀。
4. 每种条件重新启动多次，交替实验顺序。一次调用中的 100 个计时样本来自相同进程、相同输入和同一张卡。不能当作 100 次独立环境复现。
5. 将完整实验目录迁回开发机，按机器分组。先在每台机器内做对照，再讨论差异。记录驱动、软件版本和其他负载。该算子默认每个查询头启动一个 Triton 程序，共 8 个程序，其结果不能代表整卡峰值、模型吞吐或 Agent 任务成功率。

## 5　面试复述检查

用 90 秒回答「只多一个位置，为什么显存和延迟的变化不成比例？」要求同时给出一项可推导的量、一个实测差值、一种替代解释和一个验证动作。

可以先答「在本实验的 FP16 布局中，512 到 513 多分配了 16 KiB 的 K/V 数据区，其中 15.5 KiB 是空槽。有效数据只增加 512 字节。」然后引用你自己的中位数与 P95，说明是否在反序和页内对照中复现。没有设备实测时只讲容量推导，并给出下一步测量设计。
