# 曝光领地 · team121-evo

本分支是独立演进候选，不覆盖任何历史版本。每轮迭代都同时对抗两个固定强敌：

1. `codex_v3`：冻结的上一版 v3 源码，来自 `hackathon/team121-v3/baselines/codex-v3/bots/team121_agent`；逐文件冻结自 Codex 提交 `d82861b6012943588eb929e52821dae5aa45e39c`。
2. `team121_opt`：冻结的优化分支源码，来自 `hackathon/team121-opt/bots/team121_agent`；基线分支提交 `358f5cac94e33e3fd29724a54b1fe42726f46bcf`。

演进候选只在 `hackathon/team121-evo/bots/team121_agent` 中修改。基线源码与原始比赛证据保留不动。所有对战使用同一官方 Game、相同地图种子、双方交换席位，并保存源代码哈希、逐局结果、逐回合动作和决策耗时。

## 本轮第一项策略修复

旧版出发点 BFS 虽然在队列里保存了朝向，却只用格子作为 visited key。由于裁判禁止立即掉头，同一格从不同方向抵达时可用出口不同；旧 visited set 会错误丢弃部分合法路线。演进版改为 `(cell, heading)` 状态，并新增针对性的回归测试。

同时把“当步可保证的直接切线”和“多回合远程截击”拆成独立开关，避免把两种不同战术混成一个开/关变量。

## 本地验证

从仓库根目录执行：

```sh
python -m unittest discover -s hackathon/team121-evo/tests -v
python hackathon/team121-evo/tools/sweep.py --pairs evo/team121_opt evo/codex_v3 --seeds 9101 9102 9103 9104 --jobs 1 --out runs/evo-smoke
```

完整评测由 GitHub Actions 执行。每个候选必须在两个强敌上都改善平均净胜分；同时检查按地图种子配对的分差、最差种子、双方座次、我方得分与对手得分。非法动作、超时、崩溃或决策预算回退增加，均视为质量退化。

## 第三轮地图结构自适应实验

```sh
python hackathon/team121-evo/tools/sweep.py --pairs evo/team121_opt evo/codex_v3 adaptive/team121_opt adaptive/codex_v3 adaptive_no_intercept/team121_opt adaptive_no_intercept/codex_v3 two_arm/team121_opt two_arm/codex_v3 codex_v3/team121_opt --seeds 9401 9402 9403 9404 9405 9406 9407 9408 --jobs 1 --out runs/evo-adaptive
```

- `evo`：完整多段搜索。
- `adaptive`：计算 2×2 缺陷方块密度；当方块密度 ≥15%，且障碍格 ≥120 或星格 ≥32 时，自动退回两段搜索。
- `adaptive_no_intercept`：同样的地图自适应，同时关闭多回合远程截击。
- `two_arm`：两段搜索控制组。
- `codex_v3/team121_opt`：冻结基准之间的控制赛。

自适应判断只依赖地图本身的地形结构，不读取对手身份，也不使用未来信息。9401–9408 为新筛选地图；晋级候选还需在独立种子上复验。

## 评测口径

- 第一目标：分别对两个冻结对手提高配对平均净胜分。
- 第二目标：同时提高胜率、降低对手平均得分；不以牺牲自身扩张换取表面胜场。
- 稳健性：分别报告每个种子的双席平均分差、最差种子、地图类型、星格/领地/报废。
- 工程约束：零非法动作、零超时、零崩溃；记录平均/最大决策耗时与内部异常。
- 防止过拟合：每轮先用训练种子筛选，最后使用未参与调参的新种子做独立验证；冻结的两个对手与其源码哈希不得修改。


## 第六轮旋转对称性修复实验

官方地图是 180° 旋转对称的。规划器现在提供 `TEAM121_SYMMETRY=1`：按相对朝向遍历出口，按相对出生点的前向/右向坐标排序候选，并使用相对方向解决返回路径平局。此机制不依赖对手身份，也不读取未来状态。实验配置 `legacy_order` 关闭修复，作为同源对照。

本轮测试包括：
- 5 个种子上出发 BFS 的完整路径旋转等价；
- 3 个种子上策略初始动作的旋转等价；
- 与冻结 Codex v3、team121-opt 的双方换边实战。
