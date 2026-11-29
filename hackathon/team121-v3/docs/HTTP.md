# HTTP 双进程验证

冻结后的 v3 经官方 `Match`、HTTP 客户端和官方回放复核，在两张地图上与原版 bot002、bot003 换边对战。四局均完成 600 回合、双方均正常接收结束通知，双方所有回合的指令均合法。v3 四局全胜，2,400 个回合请求的完整调用均值 **2.564 ms**、峰值 **38.335 ms**。样本集中在两张地图，用于检查协议、启动、连续运行和时限；独立地图统计见本版本的对战结果。

| 对手 | 种子 / v3 席位 | v3–对手比分 | v3 领地 / 星格 / 报废 | v3 请求均值 / 最大值（ms） |
| --- | --- | ---: | ---: | ---: |
| bot002 | 1201 / 0 | 934–572 | 977 / 17 / 2 | 2.381 / 29.294 |
| bot002 | 1201 / 1 | 546–425 | 631 / 3 / 1 | 3.240 / 29.886 |
| bot003 | 1213 / 0 | 917–268 | 947 / 32 / 1 | 2.570 / 31.702 |
| bot003 | 1213 / 1 | 641–620 | 681 / 19 / 2 | 2.067 / 38.335 |

种子 1201 属于 `lanes`，共 64 个缺陷、34 个星格。种子 1213 属于 `blocks`，共 84 个缺陷、36 个星格。两方合计 4,800 次回合请求，超时、连接失败、非法指令、裁判记错及进程异常均为 0。测试使用 Windows、Python 3.12.11，v3 源码签名及双方完整模块指纹随局存档，四局使用相同的 `strategy.py` SHA-256 `795a47abb577e15aa708c7e439550bc53697b2edad0b9e65837127316557281e`。

## 计时与原生 SDK

每个 Bot 在一个独立进程内运行。官方裁判并发向两方发请求。真实传输计时包括 TCP 连接、发送 HTTP 请求以及完整读取响应，v3 的传输均值为 2.514 ms、上限为 38.289 ms。表中更宽的墙钟计时包住整个裁判客户端 `turn` 调用，还包括 JSON 序列化和回复解析。记录器在裁判对超时或连接失败进行 200 ms 记账前抓取原始传输时间。每份逐回合样本均与裁判日志的回合号、状态和微秒值对照过。

仓库选手材料缺少原生 `sdk`。本批使用项目兼容主机加载提交目录，原版 `Game`、`Match`、`HttpBot`、规则、对手和 `verify_replay` 均参与实测。取得含 `sdk/submission.py` 与 `sdk.python` 的原版材料后，可把命令改为 `--mode native --kit <原版材料包目录>`，同一工具会使用官方 `ProcessBot` 启动原生服务。原生 SDK 的内部解码和加载仍需以该次运行验收。

## 复现

从 `hackathon/team121-v3` 运行以下命令，每条依次完成两个席位。每组测试使用全新输出目录，已有同名对局会拒绝覆盖。

```sh
python tools/http_match.py --mode compat --opponent bot002 --seed 1201 --out rerun/http
python tools/http_match.py --mode compat --opponent bot003 --seed 1213 --out rerun/http
python ../team121-opt/tools/verification.py rerun/http
```

可直接复核交付的官方日志与回放，此命令在交付前返回 `verified 4 archived games`。

```sh
python ../team121-opt/tools/verification.py results/http-compat
```

每局的 `result.json` 保存终局指标，`http.json` 保存原始计时汇总、模块指纹和运行时版本。`judge.jsonl.gz` 和 `replay.json.gz` 是复核输入，`rtt.jsonl.gz` 保存每次回合请求的传输与墙钟微秒数。
