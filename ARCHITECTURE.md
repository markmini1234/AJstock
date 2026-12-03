# 正乖离系统架构

## 目标与边界

本项目解决四个问题：

1. 收盘后从全市场找出满足正乖离趋势延续条件的股票；
2. 对价格信号做财报、除权、涨跌停和重大风险否决；
3. 生成次日 30 分钟窗口内的限价买入计划，并严格限制单票与总仓位；
4. 用同一套纯规则做组合回测和持仓出场判断。

真实券商下单不在当前范围内。`execution.enabled` 默认为 `false`；即使改成 `true`，
尚未实现真实 BrokerAdapter 时也会拒绝启动，而不是静默 dry-run。

## 分层

```text
┌────────────────────────────────────────────────────────────┐
│ Native PySide6 Panel / Web Fallback / HTTP API / Artifacts  │
├────────────────────────────────────────────────────────────┤
│ Services: scanner · planner · backtest · monitor            │
├────────────────────────────────────────────────────────────┤
│ Pure rules: universe · signal · filter · entry · exit       │
├────────────────────────────────────────────────────────────┤
│ Data: TDX / Eastmoney / Tencent / events / concepts         │
├────────────────────────────────────────────────────────────┤
│ Execution boundary: paper only                              │
└────────────────────────────────────────────────────────────┘
```

依赖只能从上层指向下层。`core/` 不读文件、不发请求，因此任何规则都可以用合成行情复现。

## 模块职责

| 模块 | 职责 |
|---|---|
| `core/signal_rules.py` | 股票池、正乖离、成交额量比、趋势和高位检查 |
| `core/filter_rules.py` | 财报、除权、涨跌停、重大风险和概念过热否决 |
| `core/entry_rules.py` | 次日追价上限、仓位预算和一手取整 |
| `core/exit_rules.py` | T+1、硬止损、MA20、乖离、时间和移动止盈 |
| `core/rule_contract.py` | 锁定用户给定的生产核心参数 |
| `data/tdx.py` | 本地 TDX 日 K + gbbq 前复权 + 真实成交额 + 分时/报价/财务/板块 |
| `data/eastmoney.py` | 带成交额的前复权日 K 备源 |
| `data/tencent.py` | 降级行情源，成交额标记为估算 |
| `data/events.py` | 东财公告、除权事件和离线 JSON 事件源 |
| `services/scanner.py` | 并发扫描、新鲜度校验、过滤和待购池 |
| `services/planner.py` | 已持仓排除、最大持仓数与总仓位约束 |
| `services/backtest.py` | 多股票组合级日线回测和绩效统计 |
| `services/report.py` | 无外部依赖 Markdown/HTML 报告 |
| `services/panel_data.py` | 面板读模型：信号、计划、回测、paper 与 TDX 状态 |
| `services/panel.py` | 单文件暖黑交易终端，桌面/移动自适应 |
| `services/paper.py` | 本地 paper 账户、成交成本、T+1 和盈亏 |
| `services/jobs.py` | 扫描/计划/回测后台任务与进度 |
| `services/llm.py` | Magpie 模型路由、市场宽度/分时/板块/财务上下文、建议校验和审计落盘 |
| `api/server.py` | `127.0.0.1:8800` 本地面板与动作 API |
| `panel/app.py` | `python3 -m panel.app` 原生 PySide6 入口 |
| `panel/main_window.py` | 左侧导航、页面堆栈、API 子进程生命周期 |
| `panel/pages.py` | 概览、LLM、信号、计划、Paper、回测、TDX、动作和日志页面；信号/计划/持仓行内智能判断与手动 Paper 执行 |
| `panel/api_client.py` | Qt 线程池异步 API 客户端 |
| `panel/pages.py: AutoPage` | 面板进程内自动调度；关闭窗口即停止 |

## 信号契约

价格信号必须同时满足：

```text
price >= 5
avg(amount[-20:]) >= 1亿
(
  8 <= bias(close, MA20) <= 25
  OR
  5 <= bias(close, MA60) <= 20
)
amount[-1] / avg(amount[-6:-1]) >= 1.3
close > MA60 AND MA20 > MA60
close >= max(high[-20:]) * 0.95
```

量比分母明确排除信号日，只使用此前 5 个交易日。高位指标使用最高价，不使用最高收盘价。

启用 `rule_contract.enforce_locked_core_signal` 时，修改核心阈值会导致启动失败。实验版本必须
使用新的 `strategy_name` 并显式关闭锁定，防止旧待购池和新规则混用。

## 事件过滤

价格条件通过后才拉取慢事件数据，避免对全市场逐票请求：

```text
财报公告日 -5 天 ~ +1 天       → 否决
除权除息日前后 2 天            → 否决
信号日或前一交易日涨停          → 否决
近 10 个交易日出现跌停          → 否决
近 365 日重大风险公告           → 否决
同概念涨停数 >= 3（可选）       → 否决
```

事件状态分为 `ok / unknown / off`。默认 `fail_closed_on_unknown_events=false`，缺失数据会
进入 `warnings`；生产严格模式可传 `scan --fail-closed-events`。

## 状态机

```text
收盘扫描
  └─ price_signal
       ├─ filter_rejected
       └─ pending
            ├─ plan_rejected（仓位/持仓数/资金）
            └─ buy_plan(pending)
                 ├─ 次日价格 > 信号收盘 * 1.02 → 不买
                 └─ 成交 → position
                      ├─ hard_stop
                      ├─ close_below_ma20
                      ├─ bias_below_3pct
                      ├─ time_stop
                      └─ profit_trailing_stop
```

所有候选至少持有到买入后的下一交易日，不允许 T+0 出场。

## 数据与错误处理

行情路由：`TDX → 东财 → 腾讯`。

- TDX：前复权价、真实成交额、`/quote` 实时报价和健康探针；本地服务不可达时自动降级；
- 东财：前复权日 K 自带成交额，受 WAF/限流影响时继续降级；
- 腾讯：只作最后兜底，成交额使用 `close × volume × 100` 并显式标记。

扫描完成后用所有行的主数据日众数检查新鲜度。交易日若主数据日早于当天，默认拒绝建池；
`--force-stale` 才能显式放行。个股数据日不等于主数据日时默认剔除。

行情缓存默认 12 小时，事件缓存默认 24 小时。缓存只影响取数，不改变规则快照。

### LLM 上下文数据链

`services/llm.py` 在生成建议前一次性组装只读上下文：

```text
TDX /quote ────────────────┬─ 指数报价、目标股报价、全市场宽度
TDX /kline/5minute ────────┼─ VWAP、开盘30分钟、最近30分钟量价、日内位置
TDX /index/5minute ────────┤
TDX /call_auction ─────────┼─ 09:20/09:25 匹配量与未匹配方向
TDX /block/data/index ─────┼─ 概念归属与板块 1/5 日强度
TDX /finance ──────────────┼─ 股本、户数、资产、收入、利润（亿元）
TDX /tdx/stat ─────────────┴─ PE、股息率、趋势天数、5/10/20/60日涨跌
        │
        ▼
  bounded context + data_gaps
        │
        ▼
  Magpie /chat/completions → JSON 校验 → advisory_only
```

上下文有明确上限：`context_intraday`、`context_finance` 和
`context_sector_blocks` 分别限制分时、财务和板块请求量，持仓排在候选之前。任一目标
超过上限、接口缺失或单只股票失败时，结果会写入 `data_gaps`；模型输出仍必须通过
股票代码白名单和动作枚举校验，不能改变规则或触发 Paper/真实成交。

TDX 能提供行情、分时、指数、集合竞价、概念板块、财务摘要、估值和除权事件；公告新闻、
完整历史财务三表、龙虎榜、逐笔 Level-2 等不在当前 TDX 接入范围内，相关事件仍由
`data/events.py` 的东财/JSON 源提供。

LLM 否决评估使用独立的延迟回填链路：每次分析把买入计划中被否决的股票追加到
`data/llm_decision_log.jsonl`，记录 `plan_id`、信号日、追价上限和模型建议；运行
`positive_bias.py llm-evaluate` 后，按次日开盘、滑点、手续费和印花税计算未来 1/3/5/10
个交易日结果。未来数据不足标记为 `pending`，超过追价上限标记为 `not_executable`，不计入
否决正确率。评估结果写入 `data/llm_evaluation_latest.json`。

## 桌面面板

正式入口是 PySide6 原生窗口：

```bash
python3 -m panel.app
```

窗口启动时自动拉起 `python3 -m positive_bias.api.server` 子进程；如果目标端口已有健康
服务则直接复用。关闭窗口只停止本应用启动的子进程。界面数据完全通过 HTTP 获取，Qt 主线程
不执行网络请求。

浏览器版仍保留为备用：

```text
浏览器 127.0.0.1:8800
   │
   ├─ GET  /api/panel       面板读模型
   ├─ GET  /api/llm         Magpie 模型列表、设置和最新分析
   ├─ GET  /api/health      TDX 链路状态
   ├─ POST /api/actions/scan|plan|backtest   异步后台任务
   ├─ POST /api/actions/llm-analyze          异步 LLM 分析
   ├─ POST /api/actions/llm-model            保存模型与自动复核开关
   ├─ POST /api/actions/paper-buy|paper-sell 本地 paper 成交
   ├─ POST /api/actions/paper-auto-open|paper-auto-exit 自动模式 paper 动作
   └─ GET  /api/jobs/{id}   任务进度
```

原生面板使用 QThreadPool 执行请求，扫描与回测通过 API 后台任务运行。浏览器版为单文件、
零外部依赖 HTML/CSS/JS。两者共享同一读模型、paper 账户和动作 API。
paper 账户使用与回测相同的佣金、印花税和 T+1 约束；面板按钮永远不会调用券商。

自动模式由 Qt `QTimer` 驱动，任务串行：

```text
09:31—10:00 每分钟检查 Paper 买入
09:35—14:50 每 15 分钟 Paper 出场检查
10:05 / 11:05 / 13:35 / 14:50 LLM 盘中复核（默认关闭）
19:00 最终信号扫描（cache_hours=0）
19:10 生成次日计划
```

买卖安全窗口错过后不会补执行；扫描和计划允许面板启动后补跑。所有自动动作仍只写入
`data/paper_account.json`。

LLM 自动复核默认关闭，必须在“LLM 智控”页显式开启并保存。模型通过本机 Magpie
OpenAI 兼容接口访问，主模型失败时只做一次配置内降级。输入上下文包含指数报价、Paper
持仓、买入计划、候选、近期决策、规则和数据缺口，不包含券商凭据。

LLM 输出必须通过 JSON 结构和股票代码白名单校验，并固定标记为 `advisory_only`。
它可以提出买入、持有、减仓、出场或观察建议，但不能修改规则、记录 Paper 成交、绕过
执行锁或提交外部订单。每次结果写入 `data/llm_analysis_latest.json`，并追加到
`data/llm_analysis_log.jsonl` 供审计。

## 回测口径

1. 信号日收盘后确认；
2. 下一可交易 bar 开盘价加上滑点后仍不超过信号收盘 `+2%` 才入场；
3. 没有 30 分钟线时不假设“盘中跌到限价”一定可成交；
4. T+1 后才检查出场；
5. 硬止损使用当日开盘和最低价，MA20/乖离/时间止损使用收盘；
6. 组合层限制单票仓位、最大持仓数和总仓位；
7. 佣金、滑点、卖出印花税进入逐笔净收益。

历史回测默认禁用财报/除权/风险公告否决，因为缺少完整历史事件库；价格层、涨跌停过滤和完整
出场链仍启用。若需要严格事件回测，应先提供按交易日可复现的事件快照。

## 安全设计

- 规则锁：核心参数漂移会阻断运行；
- 数据锁：扫描结果带数据日和规则快照；
- 执行锁：真实执行默认禁用；
- LLM 锁：模型只做建议，输出经过结构/代码校验，不能触达成交或券商接口；
- 状态边界：计划生成不会修改持仓，持仓更新必须由未来执行适配器或人工对账完成；
- 审计：信号、过滤理由和指标写入 `decision_log.jsonl`。
