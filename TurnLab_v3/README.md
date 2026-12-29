# TurnLab　人工智能基础设施与智能体

[上册　原理篇](course/textbook.html)　·　[下册　实验篇](TurnLab_v3_实验课.html#c00)　·　[两册联读](TurnLab_v3_实验课.html#reading)

智能体调用工具时，推理设备可以执行其他请求，原任务的键值缓存仍可能占用显存。怎样根据可用容量、预计等待时间和重新计算的代价决定保留哪些缓存？先测第一段文字何时到达，再追踪存储、缓存与调度，最后检查智能体能否用有限的观测定位问题。

**[12 周主线](TurnLab_v3_实验课.html#roadmap)　·　[首周实验](TurnLab_v3_实验课.html#diagnose)　·　[结课项目](docs/诊断实验.md)　·　[选修实验](docs/进阶实验.md)**

每周建议 10 小时，含编程与复盘。先按 00 → 03 → 08 → 09 做并发对照。用 `python3 tools/catalog.py main` 查看本机和单卡验收条件，执行 `python3 -m turnlab.diagnose --split dev --verify` 复算记录。冻结策略后再看留出题。随书规则基线无需 GPU 或 API 密钥。

按[联读指南](docs/联读指南.md)完成六个阶段。进阶实验另计时间，执行 `python3 -m turnlab.extensions_lab all` 查看四项输出。维护者修改 `course/catalog.json` 后可用 `make guide` 更新指南表格并重建电脑与手机两份 HTML。

直接打开 [TurnLab_v3_实验课.html](TurnLab_v3_实验课.html)。19 课、94 道课后题、逐课口试、源码、随书实验数据都在同一份离线文件里。也可在工程根目录执行 `python3 start.py --study`。文件预览器若禁止脚本，请用本地浏览器打开。只读教材无需安装依赖。

## 读书前的准备

取一张方格纸，先试[课前自测](TurnLab_v3_实验课.html#prep)。每组的基础题和变式共用一张表。可直接选题，也可用 [A4 学案](output/pdf/TurnLab_课前自测学案.pdf)第 1 至 4 页列式，再翻到第 5 至 8 页核对。两版网页都能返回原题、保留首次和最近作答、导出订正记录。手机的学习备份可带走这些记录。

- 第一次接触数组时，先做[下标与地址](TurnLab_v3_实验课.html#prep-offset)。在第 1.3 节找同一个元素的两种下标，在第 17 课第三节对照实际地址表。
- 已学过矩阵乘法时，从[内积与转置](TurnLab_v3_实验课.html#prep-dot)开始。沿用第 3.1 节的矩阵，读第 4.2、5.4 节，再回到第 01 课。
- 准备做对照实验时，先试[先相减还是先排序](TurnLab_v3_实验课.html#prep-paired)和[净增数与改变数](TurnLab_v3_实验课.html#prep-switch)。对照第 14 课第五、六节，说明保留逐轮记录的必要性。

[项目设计](docs/architecture.md)　·　[GPU 上机手册](docs/gpu.md)　·　[工程地图](docs/工程地图.md)　·　[如何扩展](docs/extend.md)　·　[实验记录](docs/实验记录模板.md)　·　[面试自测](docs/面试自测.md)

## 第 3、5、8 章联读　两台设备怎样合算一层

[分列演算](TurnLab_v3_实验课.html#tp)　·　[两进程实验](TurnLab_v3_实验课.html#tp-run)　·　[课文与六道习题](TurnLab_v3_实验课.html#tp-read)　·　[讲义](docs/两台设备怎样合算一层.md)　·　[编程题](practice/tp_starter.py)

读原理篇第 3.1、5.2、5.4、8.4 节，再读实验篇第 05.2、10.3 节。将矩阵乘法中一个内积的各项写开，说明什么时候应按列拼接，什么时候应逐项求和。若在合并以前把偏置加到每一份部分积上，最后的和会怎样变化？

以下三条命令仅需 Python 标准库。第一条核对 31 组偏置，第二条检验编程题的参考解，第三条读取随书的两进程记录。写好自己的 `send`、`merge` 后，用 `python -m practice.tp_check` 检验。

```bash
python -m turnlab.tp --verify
python -m practice.tp_check --solution
python -m turnlab.tp_run --read examples/tp-gloo.json
```

`python -m turnlab.tp_run --verify` 另用 NumPy 从随书权重重新计算参照值。实际启动两个进程还需装有相应通信后端的 PyTorch。在已安装依赖的环境中，按同一台主机的配置选用下面一条命令。程序自行启动两个进程，请用新的输出文件名。

```bash
python -m turnlab.tp_run --device cpu --out runs/tp-gloo.json
python -m turnlab.tp_run --device cuda --out runs/tp-nccl.json
```

CPU 使用 Gloo。CUDA 需要同一主机的两张可见显卡及 NCCL，进程 0、1 分别使用可见设备 0、1。不能用这条单机命令连接两台各有一张卡的电脑。可在网页的“两进程实验”页载入本机生成的记录，检查 12 次通信的输入形状和 20 对读数。随书只附 CPU 测量。

**如何读表**　随书记录中，每个进程的全收集法单套权重有 14,336 个参数，求和全规约法有 11,264 个。每次三步推理的估算发送量却分别为 86,016 B、114,688 B。每轮先取两进程用时中较大者，再用全收集减去求和全规约。20 个差的中位数约为 −3.1542 ms。分片方法同时改变了矩阵乘法和通信，不能用这个差值直接估计一次通信的耗时。两种方法都按参照结果选词，32 道留出题中仍只答对了 3 道。

## 数学准备　从点积到分组查询

先看[课文与练习](TurnLab_v3_实验课.html#axes-read)。把键矩阵的一行竖写成一列，按对应分量相乘再相加。请在纸上算出原理篇第 6.2 节例 1 中的四个分数、归一化分母和输出向量。用[逐项演算](TurnLab_v3_实验课.html#axes)标出取数的行和列，最后用[辨误与编程](TurnLab_v3_实验课.html#axes-check)检验漏写转置、先归一化再遮挡和交错分组各会造成什么后果。

前两条命令用 Python 标准库做分数运算，后两条需要 NumPy。第三条按四种算法、四个查询头和五种可见范围重算，每个输出有四个分量。第四条检验编程题参考解。自己的程序写在 [axes_starter.py](practice/axes_starter.py)，去掉末尾的 `--solution` 即可检查。

```bash
python -m turnlab.axes
python -m turnlab.axes --head 3 --through 2 --skip 1
python -m turnlab.axes --verify
python -m practice.axes_check --solution
```

第 4 道练习只允许读取位置 0、2。选择头 3，核对第 0 号分量是否等于 8/3。再用头 0 复算例题，区别算式相同、权重相同和某个分量恰好相同这三种情形。[讲义](docs/从点积到分组查询.md)、[计算程序](turnlab/axes.py)及[两端交互检查](tools/check_axes.py)均可离线使用。

## 第 10、14、15 章与第 03、04 课　从工具回执到结论发布

先在[课文](TurnLab_v3_实验课.html#receipts-read)中复算两版增量。打开[回执页](TurnLab_v3_实验课.html#receipts)，在“旧回执在发布后到达”中比较第 9、24、25 步。为何同时有“已停止等待”和“尚未见回执”？在[提交页](TurnLab_v3_实验课.html#receipts-race)依次选 A、B、C。把两栏的版本抄下，再选 D。若只读最后一行，会漏掉什么？

在项目根目录使用 Python 3.11 或以上版本的标准库运行。采集新数据时请使用未被占用的文件名。

```bash
python -m turnlab.receipts --verify examples/receipts.json
python -m turnlab.receipts --out runs/receipts.json
python -m turnlab.commit_race --order ABCD
python -m turnlab.commit_race --verify
```

[讲义](docs/从工具回执到结论发布.md)有四个例题、六道练习和解答。[实验手册](docs/回执与条件提交实验.md)包含四项实验、四道自测与口述评分。[面试自测](docs/面试自测.md)另有单遍检查的限时编程题。回执来自[合成观测](turnlab/agent_data.py)上的本地异步运行，[提交实验](turnlab/commit_race.py)在独立的 SQLite 临时库中控制执行次序。浏览器离线重放。实际运行频率和引擎释放缓存的时间仍需在目标系统测量。

## 第 7、8、15 章与第 02、04、06、17 课　取消请求后，哪一页可以再用

在[课文](TurnLab_v3_实验课.html#lease-read)中用两种颜色区分请求引用与读取保护。在[页表](TurnLab_v3_实验课.html#lease)保留初值，比较“只看请求”和“读完归还”两组。到时刻 5，点选 X 的位置 2。两组最终都能看到页 1 的左格写着 7，为什么读到的数不同？

在[对照页](TurnLab_v3_实验课.html#lease-compare)预测等待格数，核对 CPU、MPS 两份随书设备记录。另有装好 PyTorch 的 CUDA 设备时，可执行[实验三](docs/取消与物理页回收实验.md)的命令，把产生的 JSON 文件在对照页打开。RTX 4070 和 RTX 5070 在独立机器上分别测量，记录真实的设备名。以下命令只需要 Python 3.11 或以上版本的标准库。

```bash
python -m turnlab.lease --pages 4 --readers 2 --need 2
python -m turnlab.lease --verify
python -m turnlab.lease_device --read examples/lease-mps.json
python -m practice.lease_check --hint 1
```

[讲义](docs/取消请求后哪一页可以再用.md)有四个例题、六道练习和解答。另有[页池实现](turnlab/page_pool.py)、[条件对照程序](turnlab/lease.py)、[设备程序](turnlab/lease_device.py)及[15 分钟作答文件](practice/lease_starter.py)。

## 第 14、15、27 章与第 04、11、17 课　两次读取，应该等哪一个事件

先读[五张纸片的排列](TurnLab_v3_实验课.html#streams-read)，在[排次序](TurnLab_v3_实验课.html#streams)中选 Y、F、X、W、E。只将 X 和 W 交换，哪一项读数改变了？在[对照](TurnLab_v3_实验课.html#streams-check)中数出提前归还和实际读错的次序，再比较“分别等待”和“汇合后等待”。

```bash
python -m turnlab.streams --verify
python -m turnlab.streams --join
python -m turnlab.stream_device --device cpu
python -m turnlab.stream_device --read examples/streams-mps.json
python -m practice.dependency_check --hint 1
```

以上命令只需 Python 标准库。另有[双流设备实验](docs/执行流与事件实验.md)、[课后练习](docs/两次读取应该等哪一个事件.md)、[完成队列](turnlab/completion.py)和[15 分钟编程](practice/dependency_starter.py)。有支持的 PyTorch 环境时，可在各自机器上按手册第三项采集 MPS 或 CUDA 记录。随书 CPU 记录来自两个工作线程，MPS 记录来自 Apple M3 Pro。没有依据这两组记录估算显卡加速比。

## 第 9.1、14.2、16.4 节与第 07、09、17 课　完成、发现与归还

X、Y 在时刻 8 和 3 读完同一页，另有一项不读该页的工作 Z 到时刻 12 才结束。主机从时刻 0 起每隔 3 格查询一次。若归还后 C 写入需 2 格，何时可以归还？何时能写完？整批何时结束？在[计时实验](TurnLab_v3_实验课.html#streams-time)中核对，再读[课文](docs/完成、发现与归还.md)。

```bash
python -m turnlab.sync_model --verify
python -m turnlab.sync_bench --read examples/sync-cpu.json
python -m turnlab.sync_bench --read examples/sync-mps.json
```

以上命令只需 Python 标准库。第一项逐格复核公式，后两项分别复核线程和设备记录。选同一份记录、同一负载，逐轮用全局等待的时刻减去分别等待的时刻。比较归还和写完两列的差值。

## 第 6.2、20.5 节与第 05、11 课　从平面旋转到相对位置

已复用前三个位置，补算位置 3、4。若将后缀误编为 0、1，位置 4 的查询与哪些键的内积会改变？先在[课文](TurnLab_v3_实验课.html#position-read)中读例 4，取[三页纸笔学案](output/pdf/TurnLab_旋转位置学案.pdf)第 1 页画出向量，再在[单位圆](TurnLab_v3_实验课.html#position)上分别选取旧键 1 和新键 3。将复用长度改为 4，比较每步转一个直角和转 1 弧度的结果。

转到[双层模型](TurnLab_v3_实验课.html#position-lab)，选择“例二　换题面”。保持输入词元相同，依次比较旋转编号、第一层内积、归一化后的权重和末层的 64 个分数。再做两组各 224 题的对照，找出只核对首选词元会漏掉的错误。浏览器现场计算，工程中的 NumPy 程序另按物理页保存和恢复前缀。

```bash
python -m turnlab.position --page 2 --pos 13 --reuse 2
python -m turnlab.position --verify examples/position.json
python -m practice.tensor_check --task rope
```

第三条命令用于检查自己的答案。另见[讲义与习题](docs/从平面旋转到相对位置.md)、[实验手册](docs/旋转位置实验.md)、[原始例题与整组统计](examples/position.json)、[对照程序](turnlab/position.py)、[独立复数检验](tests/test_position.py)和[两端阅读检查](tools/check_position.py)。

## 第 6.1、6.3 节与第 05 课　从词元编号到模型输出

[课文](docs/从词元编号到模型输出.md)先给出两个小矩阵。查出“丙”的行向量 (1, 2)，怎样算出下一项的四个分数？再到[模型演算](TurnLab_v3_实验课.html#weights)中任选一题。浏览器在本机读取内置的 18 432 个训练参数，依次算出页号、页内偏移和结束词元的候选分数。点击“逐题计算 224 题”，比较训练和留出两组的成绩。

```bash
python -m turnlab.page_eval --page 4 --pos 13
python -m turnlab.page_eval --page 4 --pos 16
python -m turnlab.page_eval --page 7 --pos 7
python -m turnlab.page_eval --verify
python -m turnlab.page_device --check
python -m practice.greedy_check --solution --weights examples/page_model/model.npz
```

以上命令只需 NumPy。第一题和第二题都生成“3 1 止”，哪一道答错了？第三题把 7 写成 7 × 0 + 7，为什么仍然错了？[实验指导](docs/权重与逐词元生成实验.md)区分两种检验，一种比较同一模型在相同输入上的分数和选择，一种用数学条件检验答案。两者都做，才能解释模型答错的原因属于哪一类。

[训练程序](turnlab/page_train.py)和重新采集设备结果需要另装 PyTorch。执行 `python -m turnlab.page_train --out runs/learn` 可从第 05 课默认的随机参数出发重新训练，随后用 `python -m turnlab.page_eval --weights runs/learn/model.npz --verify` 检验。随书有[模型](examples/page_model/model.npz)、[训练记录](examples/page_model/training.json)、[CPU](examples/page_model/cpu.json)和 [MPS](examples/page_model/mps.json) 两份原始计算记录。它只使用指定的 64 项词表与本课的矩阵形状。单卡复核方法见[设备手册](docs/gpu.md)。[限时编程](practice/greedy_starter.py)要求定位分数首次超差和选择首次分歧。

## 第 7.1、9.3、27.7 节与第 05、09、18 课　留下两页，能少算多少

模型读完“页长，4，位置，13”后暂停，每个物理页存两个位置的键和值。工具返回后，在末尾添上“求”。若还把 13 改成 14，留下两页能沿用几页？先在[推算页](TurnLab_v3_实验课.html#prefix)逐行数出可见的键，再读[课文](TurnLab_v3_实验课.html#prefix-read)。

```bash
python -m turnlab.prefix_plan --verify
python -m turnlab.prefix_bench --verify
python -m turnlab.prefix_edit --verify
```

第一项用标准库逐格复算。第二项用 NumPy 重算全量参照，核对随书 CPU 和 MPS 记录。第三项复核位置改变后故意沿用旧页的错例。只看页号，错误路径反而多答对十题。结合例 5 解释这个现象。

实测固定同一批 32 道留出题，每题只追加“求”。按整页决定复用量，计时前截取连续的键值张量。三种复用量下，分数和键值均在容差内，贪心选择也都与参照相同，模型却只答对 3 道题。在[实测页](TurnLab_v3_实验课.html#prefix-time)中选 MPS，分别比较首步也同步和只在末步同步的两组用时。复验方法见[实验手册](docs/留下两页，能少算多少.md)。

## 第 6.4 节与第 01、05 课　从一行到整幅注意力图

读[课文](docs/从一行到整幅注意力图.md)，再打开[分块演算](TurnLab_v3_实验课.html#axes-tiles)。把四个相同的查询排成四行。先画每行可见的列，再用 2 × 2 的矩形覆盖整幅图。为什么有 16 个格子，求出了 12 个分数，只有 10 项参与归一化？若位置 0、1 的键值已经缓存，剩下两个查询应当对齐到哪两行？

```bash
python -m turnlab.tiles --prefix 2 --reverse
python -m turnlab.tiles --prefix 2 --wrong
python -m turnlab.tiles --scale 8192 64
python -m turnlab.prefill --verify
python -m turnlab.sdpa --read examples/sdpa-mps.json
python -m practice.tile_check --solution --extra
```

前三条只用标准库。`prefill` 用 NumPy 实际按行列分块，逐层核对双层解码器在全量和复用前缀时的结果。`sdpa --read` 用 NumPy 复核随书的 PyTorch 输出。重新运行设备实验需要另装对应的 PyTorch。见[实验手册](docs/因果分块实验.md)、[编程题](practice/tile_starter.py)与[面试评分表](docs/面试自测.md)。

## 第 8.2、8.3 节与第 06、09 课　从一批请求到每一轮计算

两个席位，每轮可处理八个输入位置。A 正在解码，B 的输入有二十四个词元。如果要在三轮内读完 B 的输入，A 能否继续输出？读[课文](docs/从一批请求到每一轮计算.md)，用[逐轮实验](TurnLab_v3_实验课.html#batch)比较两条时间线。把 B 的输入改成二十一个词元，再求一次。

```bash
python -m turnlab.batching --case chunk --priority prefill
python -m turnlab.batching --case chunk --priority decode
python -m turnlab.batching --case solo --drop --verify
python -m turnlab.batching --case solo --verify
python -m turnlab.batching --check
python -m practice.batch_check --solution --trials 5000
```

前两条命令只计算安排。中间三条用 NumPy 实际执行两层模型，核对每个新增位置的词表分数及两层的键和值。最后一条检查[单轮分配题](practice/batch_starter.py)的参考解。去掉 `--solution` 可检查自己的程序。

[实验手册](docs/连续批处理实验.md)从提前空出的席位讲到工具返回、缓存收回、共享尾页和取消。阅读[调度程序](turnlab/batching.py)、[物理页池](turnlab/page_pool.py)与[批量计算](turnlab/batch_model.py)时，请分别指出入批、预留容量、写入页和获得输出的时刻。此处的轮次是教学计量单位，不能直接换算为 GPU 时间。

## 并行计算　从矩阵转置到合并访存

取一个 64 行、96 列的数表。按行存放的第 999 号元素，转置后移到哪里？在[原理篇第 2.2 节](TurnLab_v3_实验课.html#read-ch2-2)按线程编号确定输入位置。在[课文](TurnLab_v3_实验课.html#warp-read)中区分直接写出和分块写出，用[逐束演算](TurnLab_v3_实验课.html#warp)找出读写同一个数的两个线程。再把输入改为 35 × 37，解释第 3 束为何没有读入任务，仍需写出 3 个元素。

```bash
python -m turnlab.transpose trace --bx 1 --warp 2 --step 1 --lane 7
python -m turnlab.transpose run --backend host --rows 35 --cols 37
python -m practice.warp_check --solution
```

第一条命令用 Python 计算地址。第二条用本机 C++17 编译器运行[转置程序](infra/transpose.cu)的主机分支。第三条检验 12 分钟[编程题](practice/warp_starter.py)的参考解。三条命令均无需 PyTorch。浏览器检查可用 `python tools/check_warp.py --channel chrome` 或 `--webkit`。

具备 CUDA 环境时，按[上机步骤](docs/转置实验.md)先验算矩形边缘，再分别在 4070、5070 上测量大矩阵。将一份或两份 `summary.json` 导入[实验记录页](TurnLab_v3_实验课.html#warp-run)，核对原始轮次及同轮差值。导入的文件只在当前页面使用。观察记录可随学习笔记导出。这项实验可在学习[第 17 课的地址映射](TurnLab_v3_实验课.html#c17s3)前进行。

## 第 05 课预备实验　从内积到分块矩阵乘法

一行数取来一次，能用它求出几个内积？读过[原理篇第 3.1 节](TurnLab_v3_实验课.html#read-ch3-1)后，再看[课文](TurnLab_v3_实验课.html#gemm-read)。用[纸笔学案](output/pdf/TurnLab_矩阵乘法学案.pdf)填出两轮的部分和，再用[逐轮演算](TurnLab_v3_实验课.html#gemm)核对。把[输入列数](TurnLab_v3_实验课.html#gemm-scale)从 16 改成 17，比较各块的读数。回到[第 05 课](TurnLab_v3_实验课.html#c05s2)，找出复用一页后仍需计算的输入列。

```bash
python -m turnlab.gemm trace --example edge --row 2 --col 4
python -m turnlab.gemm count --n 17
python -m turnlab.gemm verify
python -m practice.gemm_check --solution
```

前两条命令只需标准库。第三条用 NumPy 检查解码器的第一层投影和末位输出。第四条检验[15 分钟编程题](practice/gemm_starter.py)的参考解。完成作答后去掉 `--solution`，可逐轮核对取数位置及次数。

[上机手册](docs/矩阵乘法实验.md)包括 C++17 主机核对和单卡计时。在各自的 Linux 环境中用 4070、5070 独立完成对照，将原始记录导入[实验记录页](TurnLab_v3_实验课.html#gemm-run)。带有 Playwright 与 Chrome 的环境可使用 `python tools/check_gemm.py --channel chrome` 复核两端演算，使用 `python tools/print_gemm.py --channel chrome` 重印学案。

## 第 3.3 节与第 17 课　从读写量到计算时间

读[屋顶线课文](docs/从读写量到计算时间.md)例 1。计算至少用 2 μs，传输至少用 4 μs，两项允许重叠。先画时间轴，再进入[交互演算](TurnLab_v3_实验课.html#gemm-roof)，检查 3 μs 和 5 μs 的记录各能否成立。试把假想设备的算力加倍，比较三种方阵的速率上界。联系[第 17 课](TurnLab_v3_实验课.html#c17s2)，找出每个查询头都要使用的键和值。

```bash
python -m turnlab.roofline model --work 240000000 --bytes 6000000 --time-us 3
python -m turnlab.roofline square --n 768 --reads 2
python -m turnlab.roofline gemm --n 17 --time-us 0.04
python -m turnlab.kv_traffic --length 513 --kv-heads 2 --check
python -m practice.roof_check --solution --extra
```

第四条用 NumPy 检查分页数据与数值结果，去掉 `--check` 只需标准库。其他命令仅用标准库。按[实验步骤](docs/屋顶线实验.md)复核一份矩阵乘法记录时，请注明所用上限的来源。程序不自动推断设备峰值。在[实验页](TurnLab_v3_实验课.html#gemm-run)选择“已有记录，前往复核”，每份文件都可单独填写算力、带宽和单次传输字节数。浏览器检验命令为 `python tools/check_roof.py --channel chrome` 或 `python tools/check_roof.py --webkit`。

## 综合实验　两次推理之间

两项任务共用一个服务台。乙在两种策略下都复用 8 个位置，完成时刻却相差 2 ms。请在时间线上分别标明乙的工具用时、排队时间和服务时间，再说明原因。

1. [数学准备](TurnLab_v3_实验课.html#journey-math)　先做三道练习，复习指数的平移、带余除法与就绪时刻。
2. [综合实验](TurnLab_v3_实验课.html#journey)　从同一段 13 个词元的历史出发，计算注意力、查阅两层页表，再比较两项任务的完成时刻。每次只改变一个条件。可用[实验学案](TurnLab_v3_实验课.html#journey-sheet)记录结果，参考推导在末尾。
3. [阶段测验](TurnLab_v3_实验课.html#journey-exam)　建议 25 分钟。另给三组条件，共 12 个数字填空，每题 1 分。提交后核对每一步，也可回到相应课文复习。另有 217 道原有课后题，单独自评。

电脑的「导出复盘」和手机的「导出笔记」均可保存实验记录与测验结果。两端分别存储。使用安装了项目依赖的环境，在工程根目录复核数据。

```bash
python -m turnlab.journey --verify examples/journey.json
python -m turnlab.journey --out runs/journey.json
```

48 组调度记录由单服务台仿真生成，服务时间取自给定算式。96 次恢复与全量解码的对照在 CPU 上实际计算。仿真只指定可读前缀长度，CPU 始终保留完整快照，不能据此估计 GPU 的实际时延或显存释放量。可由[数学准备原文](docs/数学准备.md)、[实验步骤与解答](docs/综合实验.md)和[实验程序](turnlab/journey.py)核对。

安装 Playwright 并备有 Chrome 时，可运行 `python tools/check_journey.py --channel chrome` 检查两端的实验与测验。运行 `python tools/print_journey.py --channel chrome` 可从最新电脑联读版生成 A4 学案，文件位于 `output/pdf/`。打包时给 `tools/package.py` 增加 `--phone --worksheet` 即可收入手机版和四份学案。用 `python tools/print_prestudy.py --channel chrome` 从自测题源重印课前学案，用 `python tools/check_prestudy.py --channel chrome` 检查两版网页。运行 `python tools/print_position.py --channel chrome` 可检验例题、坐标、分数与页脚间距，并重新生成旋转位置学案。

## 第 18 课拓展　复用量与完成时刻

先做上面的两任务实验，再分析 32 批各 96 个任务的完整时间线。电脑联读版和手机学习版都可离线运行。任务号、模型调用序号和缓存申请序号分别计数。

1. [比较任务 59 的用时](TurnLab_v3_实验课.html#dispatch)　将从到达到完成的时间分为五段。用两轮排队和复用量的变化求完成时刻差，再检验它是否超过原来的截止余量。
2. [逐次派发](TurnLab_v3_实验课.html#dispatch-108-35-queue)　从第 62 次调用开始，尝试在已就绪的候选中作出选择。切换两条轨迹，核对哪些调用占用了 35 号任务的等待区间。
3. [单次裁尾](TurnLab_v3_实验课.html#dispatch-101-59-once)　从第 53 次申请开始，比较第 103 至 106 次调用。改变申请序号，验证缓存内容、执行时刻和按时状态能否分别变化。[实验推导与迁移练习](docs/单次干预.md)附复算代码。
4. [全批统计](TurnLab_v3_实验课.html#dispatch-101-59-survey)　按复用量和按时状态的变化将 3,072 项任务分类。选择统计表中的数字即可查阅相应的任务。每个种子与任务编号共用一份实验记录。

在工程根目录运行下列命令即可复核。只需 Python 标准库。第一条重放随书的 12,288 次模型调用，并与原配对实验交叉核对。第二条独立重放两个种子的 192 次单点试验。第三条可以换用其他种子。

```bash
python -m turnlab.dispatch --verify examples/dispatch.json
python -m turnlab.intervention --verify examples/intervention.json --seed 101 108
python -m turnlab.intervention --out runs/single-133.json --seed 133
```

**现场编程**　在 [wait_starter.py](practice/wait_starter.py) 实现等待区间分解，运行 `python -m practice.wait_check`。可加 `--hint 1` 至 `--hint 3` 分步查看提示，`--solution` 检验参考实现。浏览器交互检查使用 `python tools/check_dispatch.py --channel chrome` 或 `--webkit`。

## 两册的对应关系

运行 `python3 start.py --reading`，或点顶部的 [章节对照](TurnLab_v3_实验课.html#reading)。联读页包含原理篇 27 章、123 道章末习题、27 幅动态图。项目 19 课各配一道迁移题，加上两项独立练习，共连接 44 个原理篇小节。进入实验课时展开“原理篇相关章节与思考题”即可来回跳转。仅看对应节就能开始，大部分未关联内容适合按需补课。单独的原书进度不会自动导入。

- [45 分钟联读练习与学习计划](docs/联读指南.md) 按手算、实验、闭卷编程、GPU 验证、改策略和答辩估时。可在页面上调整每周可用时间。
- [§24.2 业务三选二](TurnLab_v3_实验课.html#join-coding) 在 `practice/book_starter.py` 中完成。运行 `python -m practice.book_check --task A`，将 A 换成 B 或 C 可测试另一题。卡住时追加 `--hint 1` 或 `--hint 2`。每题 7 个固定用例，支持随机对照。
- [§27.7 恢复路径](docs/recovery.md) 可以在页面上改参数，也能执行 `python -m turnlab.recovery --bw 16`。先预测排队和搬运能否重叠会怎样改变选择。这里只计算给定假设下的耗时。

## 课后习题的使用方法

两册合计 217 道课后习题。题旁的「提示」只给出一个思考步骤。「复习」指向解题所需的小节，读完可由小节标题下方的入口返回。点击题干或「解答」可核对答案，习题自评由读者自行填写。

| 层次 | 题数 | 练习重点 |
|---|---:|---|
| 基础 | 63 | 概念、单位与基本计算 |
| 应用 | 93 | 条件辨析、推导与程序分析 |
| 探究 | 61 | 实验设计、反例与论证 |

例如，原理篇[第 7 章第 25 题](course/textbook.html#q25)要求计算一条序列的缓存量。先写出单个位置所占的字节数，必要时查阅[第 7.2 节](course/textbook.html#ch7-2)。再做[实验篇第 17 课](TurnLab_v3_实验课.html#c17)第 1 题，说明序列跨页时，有效数据量与分配容量的增量为什么不同。

电脑原理篇「题库」和实验篇「习题」可以分别按层次和掌握情况筛选。手机「练习」中的分层练习合并两册，同一道题在正文、分层练习和错题复习中共用自评。

## 入门实验（25 分钟）

1. **3 分钟**　阅读首页题目，列式计算。切换 511、512、513 三种长度，把有效数据、尾页空槽和张量分配量分别写下来。
2. **7 分钟**　点击“试读随书的两组 CPU 实测”，比较正序和逆序。两次都各采 100 个样本，原始数据在 `examples/boundary/`。这些是 Mac 上的 FP32 对照。第 17 课里 GPU 使用 FP16 存储，手算时注意区别。
3. **8 分钟**　切换“缓存淘汰”，先看种子 108 的任务 35，再看种子 101。后者有哪些任务变早，有哪些任务变晚？为什么平均数会掩盖这些差异？
4. **7 分钟**　选“模拟面试”，不看参考答案讲 90 秒。逐项自评，在实验记录中写下一条仍然无法确认的判断，点击“导出复盘”。

答错时优先回到上一层。分不清 Q 头和 KV 头读 01，页表算错读 02，缓存内容失效读 05，无法解释实验差值读 07 和 14。初学者先走 12 周主线，需要补课时选“第一次接触推理”。已完成 V2 可直接学 [17](course/17.md) 和 [18](course/18.md)。

## 一套教材，三种运行地点

| 地点 | 最先做什么 | 保存的证据 |
|---|---|---|
| Mac 或普通开发机 | 浏览教材、写题、做 CPU 数值对照和调度仿真，支持 MPS 的机器可选做 SDPA 实验 | 原始样本、种子配对差、错误输入 |
| 4070 与 5070 两台机器 | 分别检查各自的驱动和环境，先单卡核对再做跨机比较 | 环境、每个长度的原始计时和误差、同机反序对照 |
| 按需多卡环境 | 未来验证通信、切分和跨设备 KV 传输 | 当前只有设计与验收目标，尚未实施多卡运行 |

GPU 上机从 [环境说明](docs/gpu.md) 开始。使用与设备匹配的独立 CUDA 环境，在两台机器的项目根目录分别执行。每次使用一个新目录。省略 `--out` 可按时间自动命名。

```bash
python -m turnlab.boundary doctor
python -m turnlab.boundary run --backend cuda --out runs/gpu17
python -m turnlab.boundary run --backend cuda --order desc --out runs/gpu17-reverse
python -m turnlab.boundary run --backend cuda --length 500 --out runs/gpu17-inside
```

`doctor` 是诊断命令，退出码 0 只说明诊断已运行。检查 `can_try_cuda`，再以实际编译、执行和数值核对为准。CUDA 失败不会退回 CPU。默认主实验和测试也不会自动安装 GPU 依赖、启动真实推理服务或下载权重。

```bash
# 在装有 NumPy 的环境做独立 CPU 对照
python -m turnlab.boundary run --backend cpu --out runs/cpu17
# 第 18 课只依赖标准库
python -m turnlab.retention --out runs/retention.json
python -m turnlab.retention --preset roomy --out runs/roomy.json
# 默认作答区留空，先试答，再查提示
python -m practice.page_check --hint 1
python -m practice.page_check
```

| 入口 | 接受文件 | 阅读范围 |
|---|---|---|
| 首页“跨页分配” | 各次运行的 `summary.json`，可载入两份 | 页数、空槽、各自的时延分布与差异项，不能直接相除当成硬件加速比 |
| 首页“缓存淘汰” | `retention.json` 或同格式的负对照 | 配对差值、状态变化任务的时间线。上方第 35 次调用始终是冻结教学快照 |
| 完整教材“实验数据与回放” | `results.json` 或 `online.json` | 兼容 V2。主命令仍沿用原有数据契约，新增实验独立执行 |

笔记和自评尽量保存在当前浏览器。文件地址改变或浏览器禁止存储时，旧记录可能不可见。导出复盘会收集本页预测、课程记录、项目再练题、原书已读章节、联读笔记与自评、口述提纲和已选实验摘要。导入的数据仅保留到刷新，请另存原始文件。V2 的浏览器笔记没有自动搬迁。

## 可复查的研究记录

- **第 18 课**　基于 32 批已查看的 `shift` 种子，固定 EMA 与 EDF，整淘和裁尾分别有 1,150 和 1,228 个任务按时完成，各组共 3,072 个。差为 +2.54 个百分点，95% 配对区间约 [+1.46,+3.74]。有 3 批按时率下降。属于探索性仿真。见 [原始记录](examples/retention.json)。
- **第 14 课**　保持 EDF，在 32 个当时留出的种子上，预设 α = 0.2 的在线估计相对固定先验提高 2.57 个百分点，相对 LRU 提高 0.72 个百分点，后者的 95% 配对区间为 −0.10 至 +1.63 个百分点。这次比较改变的是估计方式。第 18 课改变的是淘汰粒度。两组结果不能相加。
- **面试表达**　可以复述假设和复现过程，不能把随书数据说成个人已在 GPU 获得的加速。第 06、14、18 课用单服务台仿真考察缓存策略。[连续批处理实验](TurnLab_v3_实验课.html#batch)另用等时的轮次研究请求交错执行的过程。两者都没有修改 vLLM 的调度器。通用模型权重、引擎与多卡方向的实施顺序及验收条件见 [项目设计](docs/architecture.md)。

## 复现 V2 主实验


建议使用 Python 3.11 或 3.12。在包含本文件的目录中执行。命令不会自动安装依赖、启动云资源或下载模型。

```bash
python3 start.py --doctor
python3 start.py --open
```

Windows 可以用 `py -3.12 start.py --open`。检测不到 NumPy 时自动切换轻量模式，跳过张量和双层解码器实验。需要禁止本地 HTTP 监听时加 `--no-http`。只需生成报告、不打开浏览器时去掉 `--open`。安装 NumPy 后可以运行项目的数值对照和解码器。重新生成 SDPA 设备记录另需 PyTorch，主机编译实验需要 C++17 编译器。

## 完整环境

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m turnlab --out runs/first
```

Windows 原生环境可把解释器换成 `.venv\Scripts\python.exe`。后续有 Bash 命令的部署实验适合在 Linux 或 WSL 中完成。首次安装通常需要网络，此后主流程的离线 CPU 运行只需 Python 和 NumPy。没有 NVIDIA 设备时不必安装 CUDA 或 vLLM。

打开 `runs/first/report.html`，或在教材实验台载入 `runs/first/results.json`。完整实验使用一个新目录。若已存在同名结果，改用 `python -m turnlab` 自动分配时间戳目录。子命令单独保存结果时会写入指定文件，比较不同配置请更换路径。

## 先看哪部分

| 方向 | 课程 | 第一项动手任务 |
|---|---|---|
| 推理算子 | 01、02、05 | 改变物理页排列，验证尾页掩码与末位输出 |
| Agent | 03、04 | 追踪旧请求取消后仍迟到的回执，加入一项证据冲突 |
| Agent × Infra | 05、06、07 | 在同一任务清单下分离保留规则和派发顺序的影响 |
| 部署与压测 | 08、09、10 | 比较 1、2、4、8 并发，解释首词元尾延迟与吞吐变化 |
| 在线调度 | 13、14、15 | 回执学习、首次淘汰分歧、独立评测、准入开销和预填充成本校准 |
| 面试 | 11、12、16 | 40 分钟三选二、算子加试、三分钟项目演示及追问 |

详细入口与数据定义见 [工程地图](docs/工程地图.md)，另有 [实验记录模板](docs/实验记录模板.md) 和 [45 分钟面试自测](docs/面试自测.md)。

## 最小复核命令

```bash
python -m turnlab.attention --length 513 --page 32 --out runs/attn.json
python -m turnlab.resume --prefix 37 --append 9 --change-at 10 --out runs/edit.json
python -m turnlab.agent --case revision --repeat 3 --out runs/revision.json
python -m turnlab.sim --agent runs/revision.json --source-policy parallel --out runs/agent-replay.json
python -m turnlab.sweep --start 7 --seeds 16 --out runs/sweep.json
python -m turnlab.bench --mock --requests 24 --concurrency 4 --out runs/c4.json
python -m turnlab.capacity --card 12 --out runs/capacity.json
python -m turnlab.online --out runs/online.json
python -m turnlab.decision --preset shift --seed 101 --out runs/decision.json
python -m turnlab.overhead --out runs/overhead.json
python -m turnlab.calibrate --fixture --sensitivity --out runs/calibration.json
```

来自 `examples/reference` 的两项可复查结论如下。

- 真实 CPU 数值核对。默认两层随机权重解码器有 37 个历史位置。只追加 9 个词元时复用 32 个位置，修改第 10 号历史词元后仅复用 8 个。错误使用旧缓存的数值反例见 `resume.json`。
- 离散事件仿真。固定最早截止优先，在混合工具等待下，按预计收益保留缓存相对 LRU 的平均按时率差为 +3.45 个百分点。重排工具等待后变为 −2.02 个百分点。两者均用种子 7 至 22、每批 96 个任务和 288 页暂停池。没有测量实际 GPU 服务的性能增益。

## 现场编程

工程题在 `practice/starter.py` 作答。算子、分组查询、合并访存、分块矩阵乘法、屋顶线、回执、尾页、排队时间和原书三题分别使用同目录下的 `tensor_starter.py`、`axes_starter.py`、`warp_starter.py`、`gemm_starter.py`、`roof_starter.py`、`stream_starter.py`、`page_starter.py`、`wait_starter.py`、`book_starter.py`。以下第一、二条命令会在未答题时报告失败。其余命令检查参考实现。

```bash
python -m practice.check --task 1
python -m practice.tensor_check --task mha
python -m practice.check --solution
python -m practice.tensor_check --solution
python -m practice.axes_check --solution
python -m practice.warp_check --solution
python -m practice.gemm_check --solution
python -m practice.roof_check --solution --extra
python -m practice.wait_check --solution
python -m practice.oracle --solution
python -m practice.stream_check --solution --trials 3000
python -m practice.page_check --solution --trials 6000
python -m practice.book_check --solution --trials 2000
```

三道工程题有 21 组固定用例与 6,000 组随机对照。两道算子题有 16 组固定检查。回执处理题有 15 组定例与随机对照，可运行 `python -m practice.stream_check` 检查自己的代码。新增共享尾页写时复制题有 26 个定例和独立逐槽参照，三档提示用 `--hint 1` 至 `--hint 3`。面经来源见第 12 课。

## 工程命令

在有 GNU Make、Bash 的环境中，`make verify` 运行 CPU 单元测试、参考解检查、固定实验数据复核与部署脚本语法检查。`make demo` 生成新的本地实验。教材已编译好，修改课程源码后才需要安装 `requirements-docs.txt` 并执行 `python tools/build_guide.py` 和 `python tools/build_phone.py`。直接阅读各课 Markdown 时，第 11 课的算子加试另见 `course/tensor.md`。

```bash
docker build -t turnlab:cpu .
docker run --rm turnlab:cpu python -m unittest discover -s tests -v
docker run --rm turnlab:cpu python -m practice.axes_check --solution
docker run --rm turnlab:cpu python -m practice.warp_check --solution
docker run --rm turnlab:cpu python -m practice.gemm_check --solution
docker run --rm turnlab:cpu python -m practice.roof_check --solution --extra
mkdir -p runs
docker run --rm -v "$PWD/runs:/lab/runs" turnlab:cpu
```

Dockerfile 列入了 CPU 运行代码、测试、作答区及其依赖的课文、测验、教学模型权重和实验记录。容器中含转置与矩阵乘法源码，可核对程序版本。该镜像未安装 C++ 或 CUDA 编译器。工作流 `.github/workflows/check.yml` 适用于将仓库放到启用 GitHub Actions 的环境后使用。两个配置都随代码提供，本次未使用 Docker 引擎或托管 CI。部署脚本 `infra/vllm.sh` 使用本地权重与回环地址，真实服务和可选 Triton 实验分别见第 08、02 课。已用 Apple GPU 采集指定数值实验的记录。NVIDIA GPU、真武及 27B 模型未实机验证。

## 研究边界与独立扩展

合成工具用于复现并发控制。默认策略是基于指标的确定性决策，可切换到本地模型端点。用于验证缓存的微型解码器与诊断器相互独立。仿真器只有一个不可抢占的服务台，专门研究暂停池，并未修改 vLLM 源码。`--mock` 的指标来自本机 HTTP 服务，不能标为真实模型吞吐。

建议先重现在线实验，再独立验证“已就绪优先”或惰性刷新。保留失败案例，用未参与调参的种子重测，并把自己改动的代码、原始数据和假设写进报告。面试时区分参考实现、独立修改和实机验证。

