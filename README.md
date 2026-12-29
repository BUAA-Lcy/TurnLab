<a href="https://buaa-lcy.github.io/TurnLab/"><img src="site/cover.svg" width="100%" alt="TurnLab · Agent for Infra — 用智能体诊断推理系统"></a>

<p align="center">
  <b><a href="https://buaa-lcy.github.io/TurnLab/">在线学习首页</a></b>　·　
  <a href="https://buaa-lcy.github.io/TurnLab/desktop/">电脑学习版</a>　·　
  <a href="https://buaa-lcy.github.io/TurnLab/mobile/">手机学习版</a>　·　
  <a href="https://buaa-lcy.github.io/TurnLab/book/">原理篇</a>　·　
  <a href="https://github.com/BUAA-Lcy/TurnLab/archive/refs/heads/main.zip">下载工程</a>
</p>

## Agent for Infra · 从一次服务变慢开始

**[电脑端 12 周主线](https://buaa-lcy.github.io/TurnLab/desktop/#roadmap)　·　[手机端 12 周主线](https://buaa-lcy.github.io/TurnLab/mobile/#roadmap)　·　[首周诊断实验](https://buaa-lcy.github.io/TurnLab/mobile/#diagnose)**

甲、乙两个服务的首段文字都变慢了。一处减少执行槽，另一处增加固定等待。如果只能再测一次，你会怎么区分？先写下预测，再打开并发对照。首周实验回放 432 条本机 HTTP 请求，另有一组 80 → 164 ms 的教学案例练习分段归因。

每周建议 10 小时，共 120 小时。用本机完成主线，或切换到单卡任务做实测。两端使用同样的课号、测量数据和验收要求，学习记录保存在当前浏览器。手机适合演算与回放，运行 Python 需要电脑。

| 周次 | 实验课 | 验收成果 |
|---|---|---|
| 1 | 00、03、08、09 | 比较并发 2 和 1 的三轮首段 P95，区分观测、推断与缺失证据 |
| 2–3 | 01、02、05、11 | 独立写出跨页寻址，构造一次前缀误用 |
| 4–5 | 10、17，重访 09 | 从访存量预测耗时，核查计时偏差与缓存收益 |
| 6–7 | 04、06、07、15 | 回放过期回执，追踪引擎调度和等待 |
| 8–9 | 13、14、16、18 | 区分单次干预和全程改策略，复算种子 101 的 59 号任务 |
| 10–12 | 12 与[独立项目](TurnLab_v3/docs/诊断实验.md) | 冻结规则，比较同一补测预算下的错归、弃答和成本，复盘一个失败案例 |

[选修实验](TurnLab_v3/docs/进阶实验.md)包括 INT4 KV 缓存、投机解码、强化学习采样和 AI 优化提案验收，可任选一个深入。

TurnLab 用一套可运行的诊断智能体和一组推理系统实验，研究如何让智能体**根据观测提出判断、调用工具核查证据，并在证据不足时暂缓结论**。再沿工具调用向下追踪，研究等待期间如何保留 KV Cache，以及节省的计算时间能否抵消新增的排队时间。

| 学习问题 | 在线实验 | 对照源码 |
| :-- | :-- | :-- |
| 从 84 ms 的新增耗时中，如何确定先查哪一段？ | [第 03 课 · 比较两个窗口](https://buaa-lcy.github.io/TurnLab/#lab) | [诊断智能体](TurnLab_v3/turnlab/agent.py) |
| 新观测已经到来，旧回执能否覆盖新结论？ | [第 04 课 · 回放并发查询](https://buaa-lcy.github.io/TurnLab/desktop/#receipts) | [工具回执](TurnLab_v3/turnlab/receipts.py) |
| 多复用 1,536 个词元，为什么任务反而晚了 96.74 ms？ | [第 18 课 · 逐轮核算](https://buaa-lcy.github.io/TurnLab/desktop/#dispatch-101-59) | [调度轨迹](TurnLab_v3/turnlab/dispatch.py) |

原理篇 **27 章**，实验篇 **19 课**，两册共 **217 道习题**。诊断案例使用教学数据，调度案例来自离散事件仿真。实际运行环境和测量范围见[验收记录](验收记录.md)。

[两册联读指南](TurnLab_v3/docs/联读指南.md)　·　[面试自测](TurnLab_v3/docs/面试自测.md)　·　[GPU 实验手册](TurnLab_v3/docs/gpu.md)


## 快速开始

**在线阅读**　打开[学习首页](https://buaa-lcy.github.io/TurnLab/)，选择手机或电脑学习版。笔记和进度保存在当前浏览器中。

**离线阅读**　下载并解压仓库，用浏览器打开 `TurnLab_v3/TurnLab_v3_实验课.html`。也可以把根目录的 `TurnLab_手机学习版.html` 单独传到手机上阅读。在 GitHub 文件页可用 **Download raw file** 保存单个 HTML。章节跳转、交互演算和笔记功能在本地浏览器中使用。

**动手实验**　以下命令在 macOS 或 Linux 的终端中运行，建议使用 Python 3.11 或 3.12。先检查环境，再运行诊断智能体。默认采用规则决策与模拟的只读工具，使用真实的异步任务，无需模型密钥或 GPU。

```bash
git clone https://github.com/BUAA-Lcy/TurnLab.git
cd TurnLab/TurnLab_v3
python3 start.py --doctor
python3 tools/catalog.py main
python3 -m turnlab.diagnose --split dev --verify
python3 -m turnlab.extensions_lab kv
python3 -m turnlab.agent --case queue --out runs/queue.json
python3 -m turnlab.agent --case queue --fault conflict --out runs/conflict.json
```

比较两份记录。排队耗时的增量没有变化，为什么第二组实验的结论是 `inconclusive`？观察两次核查的 `pending_requests`，并区分暂缓结论和诊断正确率。可对照[第 03 课](https://buaa-lcy.github.io/TurnLab/desktop/#c03s1)检查证据。若要复核随书张量并行记录，执行 `python3 -m turnlab.tp_run --read examples/tp-gloo.json`。

需要完整的 CPU 实验和教材构建工具时，继续在 `TurnLab_v3` 目录中执行以下命令。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-docs.txt
make verify
```

## 两册教材

- [原理篇 · 独立课本](https://buaa-lcy.github.io/TurnLab/book/)　七篇 27 章。各章有章首问题、思考与讨论、章末小结及习题。新增的 27 组讨论题另附分析，未计入原有 123 道习题。
- [原理篇与实验篇 · 电脑联读版](https://buaa-lcy.github.io/TurnLab/desktop/)　首页分别进入上、下册。[章节对照表](https://buaa-lcy.github.io/TurnLab/desktop/#reading)列出原理章节、实验课次和联读练习。实验篇含第 00 至 18 课和 94 道课后题。
- [手机学习版](https://buaa-lcy.github.io/TurnLab/mobile/)　直接在线阅读，或保存[离线单文件](TurnLab_手机学习版.html)。书架包含两册、27 幅动态图和学习路线。阅读页可通过「联读」切换章节，「练习」中可复习错题、计时口试。
- [实验工程](TurnLab_v3/README.md)　含随书模型、示例数据、练习、测试及[四份 A4 学案](TurnLab_v3/output/pdf/)。[验收记录](验收记录.md)列出实验条件和实测范围。

离线版下载　[电脑联读版](TurnLab_v3/TurnLab_v3_实验课.html)　·　[原理篇](TurnLab_v3/course/textbook.html)

## 联读与实验索引

<details>
<summary><b>计算基础与先修知识</b>　张量并行、课前自测、点积与分组查询</summary>

### 最近修订　两台设备怎样合算一层

[手机课文](https://buaa-lcy.github.io/TurnLab/mobile/#tp-read)　·　[电脑演算](https://buaa-lcy.github.io/TurnLab/desktop/#tp)　·　[两进程实验](https://buaa-lcy.github.io/TurnLab/desktop/#tp-run)　·　[分步讲义](TurnLab_v3/docs/两台设备怎样合算一层.md)　·　[编程题](TurnLab_v3/practice/tp_starter.py)　·　[实测原表](验收数据/张量并行/README.md)

第 3.1 节中有一个两行三列的矩阵。把它乘以另一矩阵后，甲、乙各拿到积的一列。若还要接着乘一次，什么时候要把两列排在一起，什么时候要把两个数相加？[第 5.2 节](https://buaa-lcy.github.io/TurnLab/book/#ch5-2)和[第 5.4 节](https://buaa-lcy.github.io/TurnLab/book/#ch5-4)给出两种算法，[第 8.4 节](https://buaa-lcy.github.io/TurnLab/book/#ch8-4)用同样的方法分配一层模型中的注意力头。实验篇第 05、10 课分别考察键值的保存和权重的分配。

**建议用 40 分钟做一次联读。** 读例 1、例 2，先在纸上求出 Y[1,1]。到[手机演算页](https://buaa-lcy.github.io/TurnLab/mobile/#tp)把偏置改为 −27，再恢复 −21，比较抄错两列时的结果。随后读例 3、例 4，任选两笔通信，算出发送量。最后按[口试评分表](TurnLab_v3/docs/面试自测.md)闭卷复述。另有一题 15 分钟的编程练习。

| 最近几次修订 | 建议先回答的问题 | 读书和实验 |
|---|---|---|
| 课前自测 | 表格里改动一个条件，为什么结果有时不变？ | [12 组自测](https://buaa-lcy.github.io/TurnLab/mobile/#prep)和[纸笔学案](TurnLab_v3/output/pdf/TurnLab_课前自测学案.pdf) |
| 前缀续算 | 重用旧键值页后，选出的第一个词元相同，能否判定复用正确？ | [重画可见区域](https://buaa-lcy.github.io/TurnLab/mobile/#prefix)和[核对错页](https://buaa-lcy.github.io/TurnLab/desktop/#prefix-time) |
| 执行流与计时 | 设备完成、主机发现、物理页归还分别发生在什么时候？ | [两次读取](https://buaa-lcy.github.io/TurnLab/mobile/#streams)和[同步计时](https://buaa-lcy.github.io/TurnLab/desktop/#streams-time) |
| 张量并行 | 每个进程存的权重少了，发送的数据也会减少吗？ | [查 12 笔通信和 20 对读数](https://buaa-lcy.github.io/TurnLab/mobile/#tp-run) |

**初次运行**　进入 `TurnLab_v3/`。只查看双进程记录，可执行 `python3 -m turnlab.tp_run --read examples/tp-gloo.json`。实际运行方法见[工程说明](TurnLab_v3/README.md)。随书记录来自 CPU 的两个进程，显卡实验需要一台主机有两张可见的 CUDA 显卡和 NCCL，尚未实测。

### 读书前的准备　先算一问，再换一个条件

[手机自测](https://buaa-lcy.github.io/TurnLab/mobile/#prep)　·　[电脑自测](https://buaa-lcy.github.io/TurnLab/desktop/#prep)　·　[八页纸笔学案](TurnLab_v3/output/pdf/TurnLab_课前自测学案.pdf)　·　[联读指南](TurnLab_v3/docs/联读指南.md)

第一次阅读，可先做下面四组中的一组。每组共用一张表，做过第一问后，在变式中画出改变的条件，再列一次算式。用纸笔练习时，先做学案第 1 至 4 页，第 5 至 8 页另附解答与辨误。两版网页记录每问首次和最近一次作答，遇到困难可由题下的“对照课文”返回相应小节。课前自测共有 12 组、24 问，单独计数。

| 学习内容 | 从哪一问开始 | 读原理 | 对照程序 |
|---|---|---|---|
| 数表与计量 | [下标与地址](https://buaa-lcy.github.io/TurnLab/mobile/#prep-offset) | [1.3　张量及其存储](https://buaa-lcy.github.io/TurnLab/book/#ch1-3) | [17.3　把下标换成偏移](https://buaa-lcy.github.io/TurnLab/desktop/#c17s3) |
| 注意力与缓存 | [分数与权重](https://buaa-lcy.github.io/TurnLab/mobile/#prep-weight) | [6.2　缩放点积注意力](https://buaa-lcy.github.io/TurnLab/book/#ch6-2) | [01.2　分块计算与在线归一化](https://buaa-lcy.github.io/TurnLab/desktop/#c01s2) |
| 观测与决策 | [发生与得知](https://buaa-lcy.github.io/TurnLab/mobile/#prep-arrival) | [9.1　时间边界与度量](https://buaa-lcy.github.io/TurnLab/book/#ch9-1) | [13.1　一次调用的三个时刻](https://buaa-lcy.github.io/TurnLab/desktop/#c13s1) |
| 样本与比较 | [净增数与改变数](https://buaa-lcy.github.io/TurnLab/mobile/#prep-switch) | [13.2　判别器偏差与配对实验](https://buaa-lcy.github.io/TurnLab/book/#ch13-2) | [14.6　按时任务总数与个体差异](https://buaa-lcy.github.io/TurnLab/desktop/#c14s6) |

**读完一节以后**　试用[第 3.1 节](https://buaa-lcy.github.io/TurnLab/book/#ch3-1)的一对矩阵做三件事。先求乘积中的一个数，再读[第 4.2 节](https://buaa-lcy.github.io/TurnLab/book/#ch4-2)，考察改动一个权重的影响，最后把原来的乘法分给两台设备，按[第 5.4 节](https://buaa-lcy.github.io/TurnLab/book/#ch5-4)判断两份结果怎样合并。换一条分界线重算，乘积应保持不变。

### 第 01 课　从点积到分组查询

[手机课文](https://buaa-lcy.github.io/TurnLab/mobile/#axes-read)　·　[电脑课文](https://buaa-lcy.github.io/TurnLab/desktop/#axes-read)　·　[原理篇例 1](https://buaa-lcy.github.io/TurnLab/book/#ch6-2)　·　[作答文件](TurnLab_v3/practice/axes_starter.py)　·　[口试评分表](TurnLab_v3/docs/面试自测.md)

1. 将一个两行三列的数表转置，在两张表中圈出同一个数。用[逐项演算](https://buaa-lcy.github.io/TurnLab/desktop/#axes)观察键矩阵的行、转置后的列和值矩阵的列。
2. 在[程序辨误](https://buaa-lcy.github.io/TurnLab/desktop/#axes-check)中恢复例题。漏写转置后，为什么第一个分量仍为 5？找出另一个能区分两种算法的分量。在手机上也可直接[比较两种算法](https://buaa-lcy.github.io/TurnLab/mobile/#axes-check)。
3. 阅读[讲义](TurnLab_v3/docs/从点积到分组查询.md)末尾的四道练习。第 4 题可在演算页选择查询头 3、可见位置 0 和 2 后核对。编程练习和这四道题单独计数。

</details>

<details>
<summary><b>并发与证据</b>　物理页、执行流、前缀复用与工具回执</summary>

### 第 02、04、06、17 课联读　取消请求后，哪一页可以再用

[手机课文](https://buaa-lcy.github.io/TurnLab/mobile/#lease-read)　·　[手机页表](https://buaa-lcy.github.io/TurnLab/mobile/#lease)　·　[电脑页表](https://buaa-lcy.github.io/TurnLab/desktop/#lease)　·　[三种回收方法](https://buaa-lcy.github.io/TurnLab/desktop/#lease-compare)　·　[实验手册](TurnLab_v3/docs/取消与物理页回收实验.md)

1. 读[第 7.3 节](https://buaa-lcy.github.io/TurnLab/book/#ch7-3)。用三张纸片排出 A、B 的两张页号表，给读操作 X 另作记号。划去 A 后有几页可以归还？对照[第 02 课](https://buaa-lcy.github.io/TurnLab/desktop/#c02s2)计算可归还的字节数。
2. 读[第 15.4 节例 3](https://buaa-lcy.github.io/TurnLab/book/#ch15-4)和[第 04 课](https://buaa-lcy.github.io/TurnLab/desktop/#c04s3)。在页表中前进到时刻 5，点选位置 2，切换“只看请求”和“读完归还”。页 1 左槽此时都写着 7，为什么 X 所得的平均数不同？
3. 读[第 8.2 节](https://buaa-lcy.github.io/TurnLab/book/#ch8-2)。把 C 申请的页数从 1 改为 2，再把总页数从 3 改为 4。较早归还一页，什么时候能使 C 较早开始？在[第 06 课](https://buaa-lcy.github.io/TurnLab/desktop/#c06s3)讨论等待，再用[第 17 课](https://buaa-lcy.github.io/TurnLab/desktop/#c17s7)的编程题列出每一步刚刚可以归还的页。
4. [联读指南](TurnLab_v3/docs/联读指南.md)安排 40 分钟。另有[六道练习与解答](TurnLab_v3/docs/取消请求后哪一页可以再用.md)、[15 分钟编程](TurnLab_v3/practice/lease_starter.py)和[口试题](TurnLab_v3/docs/面试自测.md)。随书收录 [CPU](TurnLab_v3/examples/lease-cpu.json) 与 [MPS](TurnLab_v3/examples/lease-mps.json) 的计算记录。实验三说明如何在 4070、5070 上分别取数并在[手机对照页](https://buaa-lcy.github.io/TurnLab/mobile/#lease-compare)复核。

### 第 04、11、17 课联读　两次读取，应该等哪一个事件

[手机课文](https://buaa-lcy.github.io/TurnLab/mobile/#streams-read)　·　[手机排次序](https://buaa-lcy.github.io/TurnLab/mobile/#streams)　·　[电脑排次序](https://buaa-lcy.github.io/TurnLab/desktop/#streams)　·　[十六组对照](https://buaa-lcy.github.io/TurnLab/desktop/#streams-check)　·　[实验手册](TurnLab_v3/docs/执行流与事件实验.md)

1. 读[第 14.2 节](https://buaa-lcy.github.io/TurnLab/book/#ch14-2)和[第 04 课](https://buaa-lcy.github.io/TurnLab/desktop/#c04s1)。两项读取 X、Y 各自读完后到达 E、F。W 在 F 后把 3 改为 7。若只有这三条约束，能把五张纸片排成几种次序？
2. 读[第 15.4 节例 4](https://buaa-lcy.github.io/TurnLab/book/#ch15-4)。点选 Y、F、X、W、E，然后交换 X、W。哪一步把页归还了？哪一步才改变了数值？在[第 27.7 节](https://buaa-lcy.github.io/TurnLab/book/#ch27-7)说明怎样检验每一步应当满足的条件。
3. 保持 W 只等 F，改为 F 等 E。重画箭头。从每次读取出发，能否沿箭头走到 W？再把 E 移到 X 前面重试。在[第 11 课](https://buaa-lcy.github.io/TurnLab/desktop/#c11s5)从 W 逆向查找，另用 15 分钟完成[编程题](TurnLab_v3/practice/dependency_starter.py)。
4. 读[第 17 课实验二](https://buaa-lcy.github.io/TurnLab/desktop/#c17s6)，复核 [CPU 两个工作线程](TurnLab_v3/examples/streams-cpu.json)和 [MPS 两条执行流](TurnLab_v3/examples/streams-mps.json)的记录。[联读指南](TurnLab_v3/docs/联读指南.md)安排 40 分钟，附[课文与六道习题](TurnLab_v3/docs/两次读取应该等哪一个事件.md)、[两分钟口试](TurnLab_v3/docs/面试自测.md)。手册第三项说明如何在 4070、5070 机器上采集并在[手机对照页](https://buaa-lcy.github.io/TurnLab/mobile/#streams-check)核对。

### 第 07、09、17 课联读　完成、发现与归还

[手机计时实验](https://buaa-lcy.github.io/TurnLab/mobile/#streams-time)　·　[电脑计时实验](https://buaa-lcy.github.io/TurnLab/desktop/#streams-time)　·　[课文、四个实验与六道习题](TurnLab_v3/docs/完成、发现与归还.md)　·　[补充记录](验收数据/同步计时/README.md)

1. 读[第 9.1 节](https://buaa-lcy.github.io/TurnLab/book/#ch9-1)和[第 09 课](https://buaa-lcy.github.io/TurnLab/desktop/#c09s1)。在方格纸上标出 0、3、6、9、12 五个时刻。最后一次读取在 8 完成，主机最早在哪一个时刻知道？把五个点一齐向右移两格再算一次。
2. 读[第 14.2 节](https://buaa-lcy.github.io/TurnLab/book/#ch14-2)。另有一项工作 Z 在 12 才完成。若写入用 2 格，早归还 4 格，整批工作能早结束几格？把 2 改为 5，检验推导。
3. 读[第 16.4 节](https://buaa-lcy.github.io/TurnLab/book/#ch16-4)、[第 07 课](https://buaa-lcy.github.io/TurnLab/desktop/#c07s3)和[第 17 课](https://buaa-lcy.github.io/TurnLab/desktop/#c17s6)。在“查实测”中选择“MPS 设备”“有负载”“分别等待”。比较第 1 轮的归还和写完，找出另一轮同样的反例。用[原始记录](TurnLab_v3/examples/sync-mps.json)核对 24 个配对差的中位数。
4. [联读指南](TurnLab_v3/docs/联读指南.md)安排 25 分钟，设备采集另计。[讲义](TurnLab_v3/docs/完成、发现与归还.md)附 RTX 4070、5070 单机采集命令和两分钟口述练习。两台机器各留一份 JSON，分别在“复核本机记录”中查阅。

### 第 05、09、18 课联读　留下两页，能少算多少

[手机推算](https://buaa-lcy.github.io/TurnLab/mobile/#prefix)　·　[电脑实测](https://buaa-lcy.github.io/TurnLab/desktop/#prefix-time)　·　[课文、四个实验与六道习题](TurnLab_v3/docs/留下两页，能少算多少.md)　·　[复测记录](验收数据/前缀续算/README.md)

1. 阅读[第 7.1 节](https://buaa-lcy.github.io/TurnLab/book/#ch7-1)和[第 05 课](https://buaa-lcy.github.io/TurnLab/desktop/#c05s3)。把“页长　4　位置　13”依次写在两张纸片上，每张写两格。添上“求”以后，两张纸片都能沿用。若工具还把 13 改成 14，三格相同，为什么只能沿用两格？
2. 阅读[第 27.7 节](https://buaa-lcy.github.io/TurnLab/book/#ch27-7)和[第 18 课](https://buaa-lcy.github.io/TurnLab/desktop/#c18s5)。依次选出页号、页内偏移和结束标记。首步画一个三行五列的长方形，划去不能看见的格子。继续画后两步，用[数方格](https://buaa-lcy.github.io/TurnLab/desktop/#prefix)核对。
3. 在[实测页](https://buaa-lcy.github.io/TurnLab/mobile/#prefix-time)选择第 8 题，展开“题目改了，沿用旧页会怎样”。分别用 18、19 除以 3，比较商和余数。如果只批改页号，怎样的错误可能被漏掉？
4. 阅读[第 9.3 节](https://buaa-lcy.github.io/TurnLab/book/#ch9-3)和[第 09 课](https://buaa-lcy.github.io/TurnLab/desktop/#c09s4)。选同一批题，先只在第三步停表，再在第一步也停一次。比较两次测量的条件和结论。[联读指南](TurnLab_v3/docs/联读指南.md)安排 30 分钟，另附[五分钟口试](TurnLab_v3/docs/面试自测.md)与 RTX 4070、5070 的[分机测量步骤](TurnLab_v3/docs/留下两页，能少算多少.md)。

### 第 03、04 课联读　从工具回执到结论发布

[手机课文](https://buaa-lcy.github.io/TurnLab/mobile/#receipts-read)　·　[手机回执](https://buaa-lcy.github.io/TurnLab/mobile/#receipts)　·　[手机提交](https://buaa-lcy.github.io/TurnLab/mobile/#receipts-race)　·　[电脑实验](https://buaa-lcy.github.io/TurnLab/desktop/#receipts)　·　[四项实验手册](TurnLab_v3/docs/回执与条件提交实验.md)

1. 读[原理篇第 10.3 节](https://buaa-lcy.github.io/TurnLab/book/#ch10-3)，分别计算两版的耗时增量。若第二版误用第一版的一个读数，能否仍选对环节？以[实验篇第 03 课](https://buaa-lcy.github.io/TurnLab/desktop/#c03s2)例 2 为例，比较读数不合要求与提案引用错误的处理办法。
2. 在[第 04 课实验二](https://buaa-lcy.github.io/TurnLab/desktop/#c04s3)中，沿同一查询依次查阅“取消”“结论”和“旧回执”。对照[第 14.4 节](https://buaa-lcy.github.io/TurnLab/book/#ch14-4)与[第 15.4 节](https://buaa-lcy.github.io/TurnLab/book/#ch15-4)，解释为什么公布结论后还会收到回执。
3. 打开[条件提交实验](https://buaa-lcy.github.io/TurnLab/desktop/#receipts-race)，先按 A、B、C，记下两栏的版本，再按 D。若只检查最后一行，漏掉了什么？将 C、D 调换再试一次。最后用[第 10.4 节](https://buaa-lcy.github.io/TurnLab/book/#ch10-4)的不变式说明判断依据。
4. 可用 35 分钟完成[联读安排](TurnLab_v3/docs/联读指南.md)。附[六道练习与解答](TurnLab_v3/docs/从工具回执到结论发布.md)、[口述评分和 10 分钟编程](TurnLab_v3/docs/面试自测.md)、[九组回执](TurnLab_v3/examples/receipts.json)与[两个连接的实验程序](TurnLab_v3/turnlab/commit_race.py)。命令行复现只需 Python 3.11 或更高版本的标准库。

</details>

<details>
<summary><b>推理与算子</b>　旋转位置、模型输出、注意力、连续批处理与访存</summary>

### 第 05、11 课联读　从平面旋转到相对位置

[手机课文](https://buaa-lcy.github.io/TurnLab/mobile/#position-read)　·　[手机作图](https://buaa-lcy.github.io/TurnLab/mobile/#position)　·　[电脑作图](https://buaa-lcy.github.io/TurnLab/desktop/#position)　·　[三页纸笔学案](TurnLab_v3/output/pdf/TurnLab_旋转位置学案.pdf)　·　[四项实验](TurnLab_v3/docs/旋转位置实验.md)

1. 读[原理篇第 6.2 节](https://buaa-lcy.github.io/TurnLab/book/#ch6-2)末尾的作图题。五个位置从 0 起算。若每步逆时针转一个直角，位置 4 的查询分别与旧键 1、新键 3 垂直。已保存前三个位置，若把最后两个位置错编为 0、1，哪个内积会变？
2. 对照[第 20.5 节](https://buaa-lcy.github.io/TurnLab/book/#ch20-5)的式（20.2）和[实验篇第 05 课](https://buaa-lcy.github.io/TurnLab/desktop/#c05s1)。改变位置差的符号，内积一定不变吗？把复用长度改为 4，为什么每步转一个直角的例子反而查不出错误？可用[课文六道练习](TurnLab_v3/docs/从平面旋转到相对位置.md)自测。
3. 在[手机模型](https://buaa-lcy.github.io/TurnLab/mobile/#position-lab)或[电脑模型](https://buaa-lcy.github.io/TurnLab/desktop/#position-lab)选择“例二　换题面”。先核对输入编号、第一层内积和归一化权重，再查词表分数。两种方法都选出 6，能说明计算一致吗？点击“比较两组 224 题”，找出其他反例。
4. 按[联读指南](TurnLab_v3/docs/联读指南.md)用 35 分钟完成阅读和实验。另用 12 分钟完成[第 11 课](https://buaa-lcy.github.io/TurnLab/desktop/#c11s6)的[张量练习](TurnLab_v3/practice/tensor_starter.py)，用[口试评分表](TurnLab_v3/docs/面试自测.md)检查能否解释单词元续算的错误。工程里有[模型实验程序](TurnLab_v3/turnlab/position.py)和[复算记录](TurnLab_v3/examples/position.json)。

### 第 05 课联读　从词元编号到模型输出

[手机模型演算](https://buaa-lcy.github.io/TurnLab/mobile/#weights)　·　[电脑模型演算](https://buaa-lcy.github.io/TurnLab/desktop/#weights)　·　[课文与解答](TurnLab_v3/docs/从词元编号到模型输出.md)　·　[五项实验](TurnLab_v3/docs/权重与逐词元生成实验.md)

1. 读[原理篇第 6.1 节](https://buaa-lcy.github.io/TurnLab/book/#ch6-1)，在纸上写出“丙”所对应的向量和四个候选分数。若乙、丙同为最高分，采用不同的并列规则，下一步的输入还相同吗？
2. 读[第 6.3 节](https://buaa-lcy.github.io/TurnLab/book/#ch6-3)和[实验篇第 05 课](https://buaa-lcy.github.io/TurnLab/desktop/#c05s2)。在浏览器中输入页长 4、位置 13，观察模型刚选出“止”时已经写了几个位置的键和值。将位置改为 16，找出模型第一次答错的步号。
3. 点击“逐题计算 224 题”。对照训练题、留出题的成绩。再看页长 7、位置 7，说明为什么只检查乘加等式会把一道错题判为正确。

两端 HTML 都有内置的[训练权重](TurnLab_v3/examples/page_model/model.npz)，打开后可直接在本机演算。工程包另附[训练程序](TurnLab_v3/turnlab/page_train.py)、[原始训练记录](TurnLab_v3/examples/page_model/training.json)、[两种设备的核验程序](TurnLab_v3/turnlab/page_device.py)、[现场编程题](TurnLab_v3/practice/greedy_starter.py)和[评分标准](TurnLab_v3/docs/面试自测.md)。[联读指南](TurnLab_v3/docs/联读指南.md)安排 35 分钟课文练习，编程另用 15 分钟。

### 第 01、05 课联读　从一行到整幅注意力图

[手机演算](https://buaa-lcy.github.io/TurnLab/mobile/#axes-tiles)　·　[电脑演算](https://buaa-lcy.github.io/TurnLab/desktop/#axes-tiles)　·　[原理篇第 6.4 节](https://buaa-lcy.github.io/TurnLab/book/#ch6-4)　·　[课文与参考解答](TurnLab_v3/docs/从一行到整幅注意力图.md)　·　[实验手册](TurnLab_v3/docs/因果分块实验.md)

1. 两个块单独计算的结果是 4 和 8。为什么合并以后得到 5？读[第 01 课](https://buaa-lcy.github.io/TurnLab/desktop/#c01s2)，写出改变指数基准时需要换算的两个量。交换访问次序，逐块复算。
2. 假设已保存位置 0、1 的键和值。一次补算位置 2、3 时，新的第 0 行能看见哪些键？用“只算后两行”比较原位置与局部行号。再选“寻找空行”，解释何时可以跳过整块，何时只能跳过其中一行。
3. 读[第 05 课](https://buaa-lcy.github.io/TurnLab/desktop/#c05s1)，检查双层解码器在 6 个词元后暂停时能够复用几页。再用随书 [CPU 记录](TurnLab_v3/examples/sdpa-cpu.json)和 [Apple GPU 记录](TurnLab_v3/examples/sdpa-mps.json)核对掩码。两张 NVIDIA 卡可按[设备手册](TurnLab_v3/docs/gpu.md)各做一次实验。

[联读指南](TurnLab_v3/docs/联读指南.md)安排 40 分钟的纸笔演算和核对，另有 15 分钟[现场编程](TurnLab_v3/practice/tile_starter.py)和[评分标准](TurnLab_v3/docs/面试自测.md)。重新配置环境、采集设备记录的时间另计。

### 第 06、09 课联读　从一批请求到每一轮计算

[手机逐轮演算](https://buaa-lcy.github.io/TurnLab/mobile/#batch)　·　[电脑逐轮演算](https://buaa-lcy.github.io/TurnLab/desktop/#batch)　·　[课文与参考解答](TurnLab_v3/docs/从一批请求到每一轮计算.md)　·　[实验手册](TurnLab_v3/docs/连续批处理实验.md)

1. 阅读[原理篇第 8.2 节](https://buaa-lcy.github.io/TurnLab/book/#ch8-2)。两条序列同时开始，先完成的一条空出了席位。把四条请求分别排入表格，再把输出数改成 5、5、4、4。两次都能减少总轮数吗？
2. 读[第 8.3 节](https://buaa-lcy.github.io/TurnLab/book/#ch8-3)。每轮有八个输入位置，为解码留出一个以后，新请求只剩七个。比较输入为二十四项与二十一项时的首词元时延。到[第 09 课](https://buaa-lcy.github.io/TurnLab/desktop/#c09s1)辨别生成时刻和客户端收到文字的时刻。
3. 到[第 06 课](https://buaa-lcy.github.io/TurnLab/desktop/#c06s1)研究工具等待。分别画出最后生成的词元和最后写入缓存的位置。读实验四，设想可用容量从九页减为八页，推算工具返回后要重算多少个位置。

[联读指南](TurnLab_v3/docs/联读指南.md)安排 30 分钟的纸笔练习，另有 15 分钟[编程题](TurnLab_v3/practice/batch_starter.py)和[口试追问](TurnLab_v3/docs/面试自测.md)。网页版的九组对照都可以离线回放。在解压后的工程目录执行 `python -m turnlab.batching --check`，可用 NumPy 逐个位置核验两层模型的结果。

### 第 17 课预备实验　从矩阵转置到合并访存

[手机课文](https://buaa-lcy.github.io/TurnLab/mobile/#warp-read)　·　[电脑课文](https://buaa-lcy.github.io/TurnLab/desktop/#warp-read)　·　[上机手册](TurnLab_v3/docs/转置实验.md)　·　[作答文件](TurnLab_v3/practice/warp_starter.py)　·　[口试评分表](TurnLab_v3/docs/面试自测.md)

1. 在纸上转置一张两行三列的表。读[原理篇第 2.2 节](https://buaa-lcy.github.io/TurnLab/book/#ch2-2)，计算 71 号线程的束号与束内编号。用[逐束演算](https://buaa-lcy.github.io/TurnLab/desktop/#warp)找出将 A(10, 39) 写到 B(39, 10) 的线程。
2. 在[手机演算页](https://buaa-lcy.github.io/TurnLab/mobile/#warp)选择例 4 的第 3 束。该束没有从 A 读入一个数，为什么还要写出三个数？找出这三个数最初的位置，再将行跨度从 32 改为 33，比较共享内存的读数位置。
3. 按手册在电脑上运行[转置程序](TurnLab_v3/infra/transpose.cu)。可用[电脑](https://buaa-lcy.github.io/TurnLab/desktop/#warp-run)或[手机](https://buaa-lcy.github.io/TurnLab/mobile/#warp-run)复核一份或两份原始记录。主机对照只检查结果。CUDA 实验按机器分别统计用时。

[课文](TurnLab_v3/docs/从矩阵转置到合并访存.md)含 4 道例题和 5 道迁移练习，另附 12 分钟编程题。建议按[联读指南](TurnLab_v3/docs/联读指南.md)用 35 分钟完成纸笔与演算部分，再读[实验篇第 17 课](https://buaa-lcy.github.io/TurnLab/desktop/#c17s3)。

### 第 05 课预备实验　从内积到分块矩阵乘法

[手机课文](https://buaa-lcy.github.io/TurnLab/mobile/#gemm-read)　·　[电脑课文](https://buaa-lcy.github.io/TurnLab/desktop/#gemm-read)　·　[原理篇第 3 章](https://buaa-lcy.github.io/TurnLab/book/#ch3-1)　·　[纸笔学案](TurnLab_v3/output/pdf/TurnLab_矩阵乘法学案.pdf)　·　[上机手册](TurnLab_v3/docs/矩阵乘法实验.md)

1. 从 A 的一行和 B 的一列求出 C(1, 0)。在[手机](https://buaa-lcy.github.io/TurnLab/mobile/#gemm)或[电脑](https://buaa-lcy.github.io/TurnLab/desktop/#gemm)上分两轮填出部分和。换用三行五列的积，辨认右下角一块中原有的零和越界补上的零。
2. 把输入从 16 列增加到 17 列，先推算两个输入的读取次数，再[改变列数](https://buaa-lcy.github.io/TurnLab/desktop/#gemm-scale)。联系[第 05 课](https://buaa-lcy.github.io/TurnLab/desktop/#c05s2)，解释复用完整页前后，第一层还需为多少个位置计算查询、键和值。
3. 按[实验步骤](https://buaa-lcy.github.io/TurnLab/desktop/#gemm-run)检查乘积和投影。具备设备条件时，在一张显卡上完成同机对照。可把原始记录转到[手机](https://buaa-lcy.github.io/TurnLab/mobile/#gemm-run)复算中位数、P95 与同轮用时之差。

[课文](TurnLab_v3/docs/从内积到分块矩阵乘法.md)含 4 道例题、6 道迁移练习与参考解答，另附[编程题](TurnLab_v3/practice/gemm_starter.py)和[口试评分表](TurnLab_v3/docs/面试自测.md)。建议按[联读指南](TurnLab_v3/docs/联读指南.md)用 40 分钟完成课文与演算，再用 15 分钟独立编程。环境准备与设备实验另计。

### 第 17 课联读　从读写量到计算时间

[手机演算](https://buaa-lcy.github.io/TurnLab/mobile/#gemm-roof)　·　[电脑演算](https://buaa-lcy.github.io/TurnLab/desktop/#gemm-roof)　·　[原理篇第 3.3 节](https://buaa-lcy.github.io/TurnLab/book/#ch3-3)　·　[实验篇第 17 课](https://buaa-lcy.github.io/TurnLab/desktop/#c17s2)　·　[课文与参考解答](TurnLab_v3/docs/从读写量到计算时间.md)

1. 一项任务的运算至少需要 2 μs，传输至少需要 4 μs。若二者可以重叠，能否断定任务至少用去 6 μs？在同一条时间轴上画出两段时间，再将 3 μs、5 μs 两个读数分别代入题设。
2. [改变列数](https://buaa-lcy.github.io/TurnLab/desktop/#gemm-scale)，从 16 列增至 17 列。按每个输入只读一次、每个输出块独立读取两种条件，分别求平均每字节的运算量。两次计算为何得出相反的变化趋势？
3. 回到第 17 课。先比较长度为 512 和 513 的两个序列，再把键值头数从 2 改成 8。分别记录有效数据量、整页分配容量和各查询头读取量的合计。若要估计显存传输时间，还缺少什么证据？

[联读指南](TurnLab_v3/docs/联读指南.md)安排 35 分钟课文与演算，另有 12 分钟[编程练习](TurnLab_v3/practice/roof_starter.py)。按[实验手册](TurnLab_v3/docs/屋顶线实验.md)完成 5 项实验。有单卡计时文件时，可在[电脑](https://buaa-lcy.github.io/TurnLab/desktop/#gemm-run)或[手机](https://buaa-lcy.github.io/TurnLab/mobile/#gemm-run)中选择实验记录，写明传输量的来源，再核对两项上限。

</details>

<details>
<summary><b>系统调度</b>　两次推理之间、排队时间与单次干预</summary>

### 综合实验　两次推理之间

先在[数学准备](https://buaa-lcy.github.io/TurnLab/desktop/#journey-math)中练习分块归一化、带余除法和分段函数。再做[综合实验](https://buaa-lcy.github.io/TurnLab/desktop/#journey)，由一段 13 个词元的历史，依次求得一个查询头的输出分量、两层页表中的位置与可复用的完整页数。最后画出两项任务的时间线，解释乙的复用量相同而完成时刻不同的原因。

- [四页 A4 学案](TurnLab_v3/output/pdf/TurnLab_综合实验学案.pdf)　自行填写计算表和时间轴，再从[电子学案](https://buaa-lcy.github.io/TurnLab/desktop/#journey-sheet)末尾核对参考推导。
- [阶段测验](https://buaa-lcy.github.io/TurnLab/desktop/#journey-exam)　另给三组条件，12 道数字填空，建议 25 分钟。交卷后逐题核对。题量另计。
- [手机版综合实验](https://buaa-lcy.github.io/TurnLab/mobile/#journey)　数学准备、对照实验、电子学案与测验都在同一份 HTML 中。脚本禁用时，仍可阅读例题、步骤、试题和解答。

### 第 18 课　从排队时间到单次干预

[电脑实验](https://buaa-lcy.github.io/TurnLab/desktop/#dispatch)　·　[手机实验](https://buaa-lcy.github.io/TurnLab/mobile/#dispatch)　·　[单次干预的推导](TurnLab_v3/docs/单次干预.md)　·　[现场编程](TurnLab_v3/practice/wait_starter.py)

1. [计算时间差](https://buaa-lcy.github.io/TurnLab/desktop/#dispatch-101-59)。两轮共多等 127.460 ms，第二轮服务只缩短了 30.720 ms。解释 96.740 ms 与 61.760 ms 分别表示什么。
2. [逐次派发](https://buaa-lcy.github.io/TurnLab/desktop/#dispatch-108-35-queue)。在第 62 次派发时切换整体淘汰和全程裁尾，选择此时应执行的调用。先核对候选资格，再比较截止时刻。
3. [仅在第 53 次申请允许裁尾](https://buaa-lcy.github.io/TurnLab/desktop/#dispatch-101-59-once)。用第 103 至 106 次模型调用解释先后次序的改变。把申请序号改为 5，观察保存更多页是否总能改变完成时刻。
4. [全批统计](https://buaa-lcy.github.io/TurnLab/desktop/#dispatch-101-59-survey)。在 3,072 对仿真任务中自行寻找“复用减少却转为按时”的例子，写出时间差并核对。

</details>

## 习题与学习记录

两册 217 道习题均配有独立提示和复习链接。点击「提示」查看思考步骤，点击「复习」回到有关小节。读完可直接返回原题。电脑题库支持按层次和掌握情况筛选。手机「练习」可选基础、应用和探究三组，也可按册练习。

手机和电脑联读版分别保存进度。换设备、改文件名或清除浏览器数据前，可在「我的」导出 JSON，再在另一份手机版导入。若文件预览器禁用脚本，可读正文和题解，交互需要在浏览器中打开。手机上的推演使用公式和已有记录。综合实验对照了 CPU 解码结果，任务时间来自单服务台仿真。运行 Python 和 GPU 实验仍需电脑。

从源文件重建手机版时，在 `TurnLab_v3` 目录使用安装了 `requirements-docs.txt` 的 Python 环境执行 `python tools/build_phone.py`。手机内容和交互验收可运行 `python tools/check_phone_content.py --channel chrome` 与 `python tools/check_phone.py --channel chrome`，需要 Playwright 和 Chrome。若已安装 Playwright 的 WebKit，将两处 `--channel chrome` 换成 `--webkit`。

## 实验与工程

[分阶段学习指南](TurnLab_v3/docs/联读指南.md)以分页存储与任务完成时间为例，安排了一次 45 分钟的联读练习。工程说明见 [TurnLab_v3](TurnLab_v3/README.md)。

- [原理篇 §24.2 的三选二作答区](TurnLab_v3/practice/book_starter.py)
- [原理篇 §27.7 的恢复路径推演](TurnLab_v3/docs/recovery.md)

- [顶层设计与后续验收](TurnLab_v3/docs/architecture.md)
- [第 17 课 · 分页键值缓存的容量与访存](TurnLab_v3/course/17.md)
- [第 18 课 · 键值缓存的淘汰粒度与任务完成时间](TurnLab_v3/course/18.md)
- [GPU 机器操作手册](TurnLab_v3/docs/gpu.md)
- [教材和实验扩展说明](TurnLab_v3/docs/extend.md)

运行实验、修改源码、执行测试前先进入 `TurnLab_v3/`。仓库管理现行源码、教材与验收数据。旧版副本及单独导出的压缩包保留在原工作区，未纳入 Git。

[本次验收记录](验收记录.md)

## 在线教材更新

推送到 `main` 后，[Publish TurnLab](https://github.com/BUAA-Lcy/TurnLab/actions/workflows/pages.yml) 会从教材源文件重建电脑和手机版，连同首页、原理篇和四份学案发布到 GitHub Pages。请修改课文、示例或生成模板。只改生成的两份 HTML 不会更新在线教材。原理篇直接使用 `TurnLab_v3/course/textbook.html`。

安装上面的两份依赖后，在仓库根目录执行 `python site/build.py`，再运行 `python -m http.server 8000 --directory _site`，即可在 [localhost:8000](http://localhost:8000/) 预览。构建过程保留仓库中的离线教材。
