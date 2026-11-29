# 曝光领地 · team121 v3

本版从零实现围地规划与战术控制。策略为每条候选路线选择出发点，先搜索两个基础外扩路段，再按需要扩展第三、第四段，最后规划沿可通行格绕障的归途；随后用棋盘外沿泛洪、露边及敌我领地变化计算闭合后的净分差。对手最早可触及我方轮廓的回合、我方归途长度、当前领先分数和剩余时间共同决定是否继续。官方裁判处理每个子步，策略对近身交锋和可能在加速第二步完成的切线调用原引擎推演。

## 本地验证

解压完整工程，进入含 `player-kit`、`hackathon` 两个目录的根目录。以下命令在 Windows PowerShell 或常见 Unix shell 均可运行。实测 Python 3.12，仅需标准库。`--out` 指向本次新建的目录，默认单进程适合复测延时。

```sh
python -m unittest discover -s hackathon/team121-v3/tests -v
python hackathon/team121-v3/tools/sweep.py --pairs v3/bot002 --seeds 42 --out runs/first-match
python hackathon/team121-v3/tools/http_match.py --mode compat --opponent bot002 --seed 1201 --out runs/http-1201
```

第一条覆盖位棋盘计分、威胁距离、双方同时移动、冲突和加速闭合。第二条调用官方 `Game.step`，每图换边并生成逐回合记录及汇总表。第三条启动两个独立 Bot 进程，通过官方 HTTP 裁判打满两席并复核回放。HTTP 验证需要允许本机回环通信。

## 复现实验

```sh
python hackathon/team121-v3/tools/sweep.py --pairs v3/bot002 no_attack/bot002 v3/bot003 no_attack/bot003 v3/opt no_attack/opt v3/v2 --split train --out runs/training
python hackathon/team121-v3/tools/sweep.py --pairs v2/bot002 opt/bot002 --split holdout --out runs/control
python hackathon/team121-v3/tools/sweep.py --pairs v3/bot001 v3/bot002 v3/bot003 v3/v2 v3/team121_opt --split holdout --also runs/control --out runs/final
python hackathon/team121-v3/tools/evidence.py --replay
```

前三条重新运行 Bot。训练种子为 31–34，独立种子为 801–812。可用 `--jobs 4` 并行跑多局。CPU 负载会影响对手的限时搜索和双方实测耗时。最后一条使用归档中的指令与裁判用时重算，逐回合核对事件和最终比分，再生成汇总表。

其中 `team121_opt` 是独立对手标签，对应分支 `hackathon/2026-exposure-territory-team121-opt`。当前分支快照位于 `hackathon/team121-opt/bots/team121_agent`；截至 opt 分支提交 `358f5cac94e33e3fd29724a54b1fe42726f46bcf`，六个核心 Python 文件均与该分支逐字节一致。历史兼容标签 `opt` 仍保留。

## 双强敌联合进化基准

codex_v3 是此前 Codex 于 commit `d82861b6012943588eb929e52821dae5aa45e39c` 提交的 v3 冻结快照，保存在 `baselines/codex-v3`。该快照保留原始两段围地规划器，后续不会随候选代码变化；当前 v3 的三/四段扩展和朝向状态修复只属于演进候选。当前 v3 是唯一可演进候选。每次候选改动都必须在同一批地图、相同座次下分别挑战 codex_v3 与 team121_opt，不能只对一个对手调参。

```sh
python hackathon/team121-v3/tools/sweep.py --pairs v3/codex_v3 v3/team121_opt --seeds 9201 9202 9203 9204 9205 9206 9207 9208 9209 9210 9211 9212 --jobs 1 --out runs/dual-baseline
```

每个对手 12 张地图、双方交换座次，共 24 局；两组共 48 局。保留每局结果、轨迹、决策耗时、异常计数和参赛源码 SHA-256。验收同时看平均净胜分、我方得分、对手得分、胜率、最差地图分差与座次稳定性。候选必须对两个对手都改善，且不能引入非法指令、超时、崩溃或决策预算回退。候选若只提升其中一个对手，不得晋级。

codex_v3 冻结快照逐文件取自 Codex 提交 `d82861b6012943588eb929e52821dae5aa45e39c`；team121_opt 继续使用 opt 独立分支快照。新的训练/验证种子与历史 801–812、9001–9012 分开，防止把已见地图当作泛化证据。

## 对 opt 的碾压优势验证

不要只看胜率。每次候选策略必须与当前 v3 在**相同地图、相同席位**下配对比较，主指标为平均净胜分，辅助指标为对手平均得分、我方平均得分、最差种子分差与胜率；非法指令、超时、崩溃必须为 0。

先用 12 张新的验证地图比较当前主动进攻版与关闭主动截击版：

```sh
python hackathon/team121-v3/tools/sweep.py --pairs v3/team121_opt --seeds 9001 9002 9003 9004 9005 9006 9007 9008 9009 9010 9011 9012 --jobs 1 --out runs/crush-active
python hackathon/team121-v3/tools/sweep.py --pairs no_attack/team121_opt --seeds 9001 9002 9003 9004 9005 9006 9007 9008 9009 9010 9011 9012 --jobs 1 --out runs/crush-no-attack
```

该批种子与此前 801–812 的成绩集分开。训练消融中关闭主动截击的 8 局结果只能作为假设线索，不能替代这批验证。仓库 GitHub Actions 会在推送后自动执行单测和上述两组配对比赛，并保存逐局记录。



```sh
python hackathon/team121-v3/tools/sweep.py --pairs v3/team121_opt --split holdout --out runs/v3-vs-team121-opt
```

再与其他对手一起跑完整留出集：

```sh
python hackathon/team121-v3/tools/sweep.py --pairs v3/bot001 v3/bot002 v3/bot003 v3/v2 v3/team121_opt --split holdout --out runs/v3-league-with-opt
```

复验本轮多段搜索时，请使用全新的输出目录，不覆盖已归档的 `results/final`：

```sh
python hackathon/team121-v3/tools/sweep.py --pairs v3/bot001 v3/bot002 v3/bot003 v3/v2 v3/opt --split holdout --out runs/v3-multileg
```

## 提交与 SDK

将 [team121_agent](bots/team121_agent) 整个目录作为 Python Bot 提交根目录，保留 `bot.json`、`requirements.txt`、`README.md` 及全部 Python 文件。入口为 `Strategy(init).act(state)`。每局独立保存搜索状态，每回合只返回 `U/D/L/R` 之一。策略不会向标准输出写日志。正式比赛的命令行、HTTP 封装及进程生命周期由比赛 SDK 提供。

本工程附有仓库中可核实的官方引擎、三份基准 Bot 和本地兼容主机。赛事原生 `sdk/python` 未包含在现有材料里。取得完整官方选手包后，将下列路径换为材料包根目录，即可验证原生启动、换边对战和回放。

```sh
python hackathon/team121-v3/tools/http_match.py --mode native --kit /path/to/official/player-kit --opponent bot002 --seed 42 --out runs/native-42
```

## 参数与证据

| 配置 | 交付值 | 位置 |
|---|---:|---|
| 单回合内部工作预算 | 85 ms | `strategy.py` 中的 `act` |
| 近身交锋推演距离 | 曼哈顿距离 ≤5 | `strategy.py` |
| 主动截击 | 默认开启 | 训练时使用 `no_attack` 对照；直接调用可设 `TEAM121_ATTACK=0` |
| 候选出发点上限 | 10 | `planner.py` 中的 `_departures` |
| 候选外扩段 | 2–4 段 | `planner.py` 中的多段路线搜索 |
| 围地行程上限 | 外扩加归家 57 回合，同时受剩余回合限制 | `planner.py` |

最终交付版成绩在 `results/final`，最终训练与消融在 `results/final-train`，同图旧版本控制组在 `results/control`。早期版本的代码快照在 `baselines/pre-fix`。外层的 `hackathon/team121-opt` 保存既有优化版和旧 v2。每场进程内对局附有结果和压缩指令记录，最终实验还记录源码哈希、未截断的实测用时和异常兜底次数。

源码签名记录的是跑测时的文件字节。测试机把部分官方源文件检出为 Windows CRLF 换行，完整工程 ZIP 保存 Git 中的原始 LF 字节。最终版 v3 策略文件在两处的签名一致。

[规则与 SDK 审计](docs/AUDIT.md) · [策略设计](docs/STRATEGY.md) · [实验结果](docs/RESULTS.md) · [HTTP 测试](docs/HTTP.md) · [版本变更](CHANGELOG.md)
