# 曝光领地初赛规则与接手审计

## 材料和版本

此次接手使用 `Madelining/heart` 优化分支的固定提交 `358f5cac94e33e3fd29724a54b1fe42726f46bcf`。规则依据为提交中的 `player-kit/engine`，三种基准对手直接取自 `player-kit/bots`。仓库同时保存了上一代候选 `hackathon/team121-opt`，可单独与它对战。[固定版本的文件树](https://github.com/Madelining/heart/tree/358f5cac94e33e3fd29724a54b1fe42726f46bcf)

`hackathon/exposure-territory-team121.zip` 是 v1 的策略压缩包。旧 v2 具有单独的完整 `strategy.py`，可由 `v2_payload` 与 `v2zip_parts` 中的重叠分片恢复。本次使用原恢复脚本读取归档，逐条检查八个文件的 ZIP 长度、CRC、成员清单，再与固定提交的 Git blob 逐字节比较，八项全部相同。v2 策略 SHA-256 为 `620d7e70e431256d37255a3ed3b70bcfcc034df2ca5a72bc8498449045e0ae7f`。Windows Git 的 `core.autocrlf` 会给文本工作副本换行，字节校验请使用 Git 归档。[恢复程序](https://github.com/Madelining/heart/blob/358f5cac94e33e3fd29724a54b1fe42726f46bcf/hackathon/team121-opt/tools/verify_recovered.py)

## 一次回合如何结算

1. 双方在同一个回合前快照上选方向。`DIRS` 为 `U/D/L/R`。反向指令是合法回复，移动沿此前的方向继续。行动方在起步格属于任一加速区 `cells` 时走两步，否则走一步。两个子步始终同向，中途进入加速区不追加步数。
2. 每个子步先复制当前轮廓，计算这一步哪些束斑实际移动及目标格。越界或撞 `#` 会标记报废；此束斑随后跳过本步碰撞、移动和闭合。
3. 只有本子步双方都在移动时才检查束斑相撞。双方同目标或互换位置时，各自以**自己的目标格**判断，目标属于己方即可继续，其他方标记报废。加速者在第二步扫到已停在原地的对方束斑时，没有这项束斑碰撞，仍须检查目标格的轮廓。
4. 未被碰撞挡下的移动者更新坐标，再依照子步开始时的轮廓判定自切或切敌。双方都可在同一子步踩断线路。此处判定优先于闭合，报废标记会阻止后续闭合和下一子步。标记报废的一方直到回合末才统一清线。
5. 存活者进入非己方格会留下轮廓，带线回己方格触发闭合。双方同时闭合时先用同一归属快照算出两份索取集合，各自取得独占的格，交集保持原归属。闭合方的整条轮廓随后清除。同一回合可在第一子步闭合、第二子步再次出界留线；第一子步已经取得的领地会保留。
6. 两个子步结束后依次结算报废、停机重启和束斑脚下的线路补标。报废清除己方所有轮廓，保留领地。新报废者在此回合末保持 `restart_in=5`。往后五个回合仍须发合法指令，第五个回合末在出生中心重启，恢复初始方向。在敌方轮廓上重启会使对方报废。最后才比较本回合得分，更新领先回合数。

以上顺序由 `Game.step`、`_move_beams`、`_move_one_step` 和 `_extend_and_close` 决定。`Game.copy` 共享静态地图，复制归属、线路、双方束斑、累计用时和领先回合数，清空事件。可在副本上按座位传入两条指令推演。[game.py](https://github.com/Madelining/heart/blob/358f5cac94e33e3fd29724a54b1fe42726f46bcf/player-kit/engine/game.py)

## 地图、闭合和计分

| 项目 | 对策略有影响的源码细节 |
| --- | --- |
| 地图生成 | 41×41、两方 3×3 校准区、三个加速区，每局 600 回合。校准区中心由地图给出，双方呈 180° 旋转关系。缺陷和关键格也按旋转成对生成。支持 open、walls、lanes、blocks、mixed 五种风格，生成器用以种子派生的独立 RNG 取样，并执行连通性等校验。关键格成组放置，实际个数可能越过目标计数。 |
| 行走与泛洪 | 移动到缺陷会报废。计算围地时，四邻域泛洪从所有未被本方领地或轮廓堵住的**边界格**开始，能穿过缺陷、敌方线路和敌方领地。盘边本身不能充当封口，缺陷也不能充当墙。 |
| 可占领格 | 己方轮廓格和外沿泛洪无法到达的格都可能被占领。两方校准区和缺陷总被排除。可占领的敌方领地易主，围住对方束斑本身不产生报废事件。自己闭合不会直接清理对方轮廓。 |
| 得分 | 普通格 1 分，关键格 3 分。每个非校准己方格按四个方向累计同方领地以外的边，包括棋盘外、缺陷、敌方格或空格。己方校准格贡献面值，免计其自身的露边。先汇总全部露边，再扣 `edges // 3`。双方开局各有 9 分。|
| 抢地的边际价值 | 抢格需要同时重新计算双方的加权面积和周长。闭合事件里的 `gain` 是取得格子的面值和，与比分差的变化量不同。 |
| 正常终局 | 依次比较终局得分高、累计领先回合多、累计回合请求时间少。三项全同才是 `tie`，`double_loss` 表示双方均技术判负。 |

上述行为可分别从 `GameMap.move_steps`、`validate`、`generate`、`Game.fill_cells`、`territory_value` 和 `compare_metrics` 复核。[maps.py](https://github.com/Madelining/heart/blob/358f5cac94e33e3fd29724a54b1fe42726f46bcf/player-kit/engine/maps.py) · [game.py](https://github.com/Madelining/heart/blob/358f5cac94e33e3fd29724a54b1fe42726f46bcf/player-kit/engine/game.py) · [rules.py](https://github.com/Madelining/heart/blob/358f5cac94e33e3fd29724a54b1fe42726f46bcf/player-kit/engine/rules.py)

## Python 提交与裁判协议

提交目录有 `bot.json`、`strategy.py`、`README.md` 和 `requirements.txt`。Python 模板通过 `Strategy(init)` 创建每局实例，再调用 `act(state)` 获取一个方向字符串。可选的 `end(message)` 收到终局通知。`owner[y][x]` 和 `contour[y][x]` 为 `. / 0 / 1` 字符；`state.game` 内部使用 `y * size + x` 的一维格索引和 `-1/0/1`。`beams`、`score`、`lead_turns`、`time_us` 都按座位 0、1 排列。首个回合号为 1，`beam.speed` 是上一次结算的步数设置。本回合使用 `state.map.move_steps(x, y)`。[选手包接口文档](https://github.com/Madelining/heart/blob/358f5cac94e33e3fd29724a54b1fe42726f46bcf/player-kit/README.md)

| 阶段 | 裁判检查 |
| --- | --- |
| 启动 | 子进程使用 `BOT_HOST`、`BOT_PORT`。10 秒内 `GET /v1/health` 须回应 HTTP 200 且 JSON 的 `ready` 是布尔真值。启动阶段失败或进程退出可立即技术判负。 |
| 初始化 | `POST /v1/matches/{run_id}/init` 携带座位、回合上限和静态地图，时限 2 秒；成功接受 2xx。失败记累计错误。 |
| 行动 | `POST /v1/matches/{run_id}/turns/{turn}` 同时发给双方。每方必须在 200 ms 内回应 HTTP 200、UTF-8 JSON 对象，例如 `{"turn":1,"cmd":"U"}`。回合号必须是与请求相同的整数，布尔值不合法；`cmd` 必须是四个大写方向之一。裁判读取的回应体上限为 16,384 字节。计时涵盖连接、请求、首部和回复体。 |
| 错误 | 超时、连接失败、无效回复均计错。累计达到 10 次时在物理移动前技术判负，期间成功回复不清零。回合阶段进程退出立即判负。裁判按 200,000 µs 记录超时和连接失败，原始墙钟峰值需另测。停机状态也会计时和计错。 |
| 结束 | `POST /v1/matches/{run_id}/end` 有 1 秒接收期限，包含最终指标和胜方。已裁定的结果在通知前确定。 |

策略调用本身应保持标准输出安静，网络应答由主机发送。进程内 `act` 耗时与裁判 HTTP 全程耗时应分别报告。[protocol.py](https://github.com/Madelining/heart/blob/358f5cac94e33e3fd29724a54b1fe42726f46bcf/player-kit/engine/protocol.py) · [match.py](https://github.com/Madelining/heart/blob/358f5cac94e33e3fd29724a54b1fe42726f46bcf/player-kit/engine/match.py)

## 原生 SDK 可用性

三个远端分支的文件树、目标分支 54 个提交的 SDK 路径历史、仓库 v1 ZIP 和公开 Releases 中均未发现原生 Python SDK。目标分支的 `player-kit` 有官方裁判、规则和 Bot 示例，缺少 `sdk/submission.py` 及 `sdk/python` 启动模块。当前材料无法单独审查 SDK 的解码实现。上述协议以实际可读的裁判代码和官方模板交叉核对。

在原样的 `player-kit` 下运行 `python -m engine my_bot_python bot002 --seed 42`，`engine.__main__` 因缺少 `sdk/submission.py` 仅暴露 `mapgen` 和 `verify-replay`。直接构造 `engine.match.ProcessBot('bots/bot002')` 在 `from sdk.submission import submission_language` 时报 `ModuleNotFoundError`。内置兼容主机可以测试原裁判 HTTP、原版对手与回放复核；原生启动的验收还需赛事原件。原版路径由 `ProcessBot._command` 调用 `python -E -B -u -m sdk.python <队伍目录>`。[入口判断](https://github.com/Madelining/heart/blob/358f5cac94e33e3fd29724a54b1fe42726f46bcf/player-kit/engine/__main__.py) · [原生启动代码](https://github.com/Madelining/heart/blob/358f5cac94e33e3fd29724a54b1fe42726f46bcf/player-kit/engine/match.py) · [仓库 Releases](https://github.com/Madelining/heart/releases)

## 两个策略起点

| 版本 | 已有能力 | 接手时观察到的限制 |
| --- | --- | --- |
| 旧 team121 v2 | SDK 快照适配、己方领地 BFS、加速感知的围地路线、多段路径、泛洪、切线和一层引擎推演。 | 回撤、敌方可达图和枚举会分别访问全盘；枚举由局部时间片限时，回合没有覆盖全部计算的统一期限。退化动作可枚举多个我方和敌方指令反复调用引擎。 |
| 已发布候选 `team121-opt` | 位棋盘模拟、按朝向和回合计的威胁 BFS、三折或四段路线、精确比分差、远端边界转移、局部截击和截止时间兜底。 | 将整条未来路线最早受威胁时刻与完工时间比较，没有区分尚未画出的线段；敌方首步之后的可达图放宽了轮廓限制，容易高估实际拦截能力。旧方案对活跃强敌的收益/风险门槛偏保守，需要对战验证。可选引擎推演依赖主线程的 POSIX 定时信号；Windows 上走局部碰撞模型。 |

原候选在旧独立集对 bot003 为 11/20 胜、场均分差 −5.35，对 bot002 为 19/20 胜。上述是仓库已有历史成绩，适于确定补测重点。不同硬件或测试集上的改动收益应由同图同席位的新对局判断。[旧 v2 策略](https://github.com/Madelining/heart/blob/358f5cac94e33e3fd29724a54b1fe42726f46bcf/hackathon/team121-opt/baselines/v2/bots/team121_agent/strategy.py) · [原候选搜索](https://github.com/Madelining/heart/blob/358f5cac94e33e3fd29724a54b1fe42726f46bcf/hackathon/team121-opt/bots/team121_agent/search.py) · [历史记录](https://github.com/Madelining/heart/blob/358f5cac94e33e3fd29724a54b1fe42726f46bcf/hackathon/team121-opt/docs/RESULTS.md)
