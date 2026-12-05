# 正乖离趋势延续交易系统

A 股短线趋势延续策略。它借用 BNF 项目的分层方式，但交易方向与原版负乖离逆势系统相反：

- 价格已站上 MA60，且 MA20 > MA60；
- MA20 正乖离位于 `+8% ~ +25%`，或 MA60 正乖离位于 `+5% ~ +20%`；
- 当日成交额达到前 5 日均额的 1.3 倍；
- 收盘价位于近 20 日高点 95% 以上。

系统当前只生成信号、次日限价买入计划、出场判断和回测结果，**不会提交真实订单**。

## 快速开始

在项目根目录执行：

```bash
# 单元测试
python3 -m unittest discover -s tests -v

# 先小样本验证数据源
python3 positive_bias.py scan --limit 100 --workers 8

# 收盘后全市场扫描
python3 positive_bias.py scan --workers 8

# 查看最新状态
python3 positive_bias.py status

# 根据待购池生成次日限价计划
python3 positive_bias.py plan-buys --capital 1000000

# 检查单笔持仓
python3 positive_bias.py exit-check \
  --code sh601939 \
  --entry-date 2026-10-23 \
  --entry-price 11.70 \
  --quantity 6300 \
  --peak-price 12.10

# 组合级回测
python3 positive_bias.py backtest --sample 100 --workers 8 \
  --start 2024-01-01 --end 2026-10-22

# 评估 LLM 对买入计划的否决
python3 positive_bias.py llm-evaluate --horizons 1 3 5 10

# 启动原生桌面面板（推荐，PySide6）
python3 -m panel.app

# 可选：浏览器版面板
python3 positive_bias.py serve --open

# 或生成无需服务的静态面板快照
python3 positive_bias.py panel --open
```

`positive_bias.py` 是兼容入口；也可以使用 `python3 -m positive_bias.cli`。

## 原生桌面面板

正式入口与 BNF 一致：

```bash
cd /Users/markjie/Downloads/xuangu/one/AJ
python3 -m panel.app
```

这是 **PySide6 原生桌面窗口**，不是浏览器标签页。应用会自动启动本地 API 子进程
`positive_bias.api.server`，关闭窗口时一并停止自己启动的服务。

### 界面

数据概览：候选、Paper 权益、TDX 链路和信号带。

![数据概览](docs/screenshots/overview.png)

正乖离信号：MA20/MA60、成交额量比、过滤结果和智能判断。

![正乖离信号](docs/screenshots/signals.png)

Paper 持仓：现价、浮动盈亏、止损阶梯和分批出场。

![Paper 持仓](docs/screenshots/positions.png)

LLM 智控：大盘研判、数据缺口与交易建议卡片。

![LLM 智控](docs/screenshots/llm.png)

自动模式：精简时间线、开盘买入、盘中出场、收盘扫描和次日计划。

![自动模式](docs/screenshots/auto.png)

左侧导航包含：

- 数据概览：候选、Paper 权益、TDX 链路和信号带；
- LLM 智控：通过本机 Magpie 或手动配置的第三方 OpenAI 兼容接口，做持仓盯盘、大盘监控和 Paper 交易建议；
- 正乖离信号：MA20/MA60、成交额量比、趋势与高位确认；
- 买入计划：次日最高买入价、智能配仓比例、本次数量和实际仓位，由自动模式提交 Paper 订单；
- Paper 持仓：TDX 现价、浮动盈亏、MA20 乖离、止损线和出场判断，可按 `1/2`、`1/3`、
  `1/4` 或全部卖出；
- 策略回测：净值曲线、胜率、盈亏比、回撤和逐笔交易；
- TDX 数据链路：服务状态、延迟、实时报价、成交额与前复权口径；
- 动作执行：后台收盘扫描、计划生成和样本回测；
- 自动模式：面板进程内串行执行 Paper 买入、出场监控、收盘扫描和次日计划；
- 决策日志：通过/否决原因与当时指标。

“正乖离信号”“买入计划”“Paper 持仓”三个页面都会显示最近一次 LLM 分析的
“智能判断”。买入不再逐只手动成交，而是由自动模式匹配最新计划、智能买入比例和 TDX
报价后提交 Paper 订单，不会绕过追价上限、仓位和重复持仓检查；持仓页仍保留手动比例
卖出，按 100 股整手向下取整，成本按卖出数量分摊，剩余持仓保留原入场日和风控状态，
并继续受 T+1 和 Paper 账户约束。

买入计划页的“买入比例”是本次执行占该股计划仓位的比例，不是模型置信度。`0%` 表示
本次不建议买入，`50%` 表示只买计划数量的一半；若单票计划仓位为 `10%`，则本次实际
新增总仓位为 `10% × 50% = 5%`。自动模式按该比例缩放数量并取整到 100 股；缺少
对应智能建议时不会下单，`0%` 也不提交订单。

默认端口是 `8800`，也可以指定：

```bash
python3 -m panel.app --port 8801
```

### 自动模式

自动模式只在 PySide6 面板进程内运行，关闭窗口立即停止。启用前会二次确认，时间表为：

- `09:31—10:00`：每分钟检查一次最新买入计划和 TDX 报价，进入“不高于信号收盘 +2%”区间就记录
  Paper 买入；已成交标的不重复买，未成交标的继续监控到 10:00；
- `09:35—14:50`：每 15 分钟检查一次 Paper 持仓，满足硬止损、MA20、乖离、时间或移动止盈规则时自动记录卖出；
- `10:05 / 11:05 / 13:35 / 14:50`：按需执行盘中 LLM 复核；只有“LLM 智控”页开启
  “自动复核”并保存后才会调用模型；
- `19:00`：强制刷新行情缓存并执行最终全市场扫描；
- `19:10`：根据最终扫描结果生成次日买入计划。
- `19:20`：基于新计划执行 LLM 次日配仓复核，写入每只股票的买入比例。

同一天每个盘中和盘后任务最多执行一次，任务串行运行。开盘买入监控到 `10:00` 截止；
单个盘中出场窗口超过 10 分钟时标记为“已错过”，不会在收盘后补买或补卖；
`19:00` 最终扫描和 `19:10` 计划允许在面板启动后补跑。自动模式不再重复执行
`15:10/15:20` 扫描和计划；盘中如需即时查看，仍可在“动作执行”页手动运行。

### Magpie / 第三方 LLM 智控

LLM 默认真连本机 Magpie 的 OpenAI 兼容接口
`http://127.0.0.1:3425/v1`，当前主模型为 `group/jisu`，失败时降级到
`auto/deepseek-v4.1-flash`。在“LLM 智控”页把 Provider 切换到“第三方 OpenAI 兼容”
后，可以手动填写 Base URL、模型名、备用模型、API Key 环境变量或 API Key，并调整超时、
max tokens 和 temperature。保存后，手动分析和自动复核都使用当前选中的 Provider。

“手动智能分析”会立即分析最新扫描、持仓和买入计划。若当前模型或分析参数尚未保存，
面板会先自动保存配置再启动分析；失败时按钮会恢复并显示具体错误。推理模型输出预算默认
为 `16384` tokens、超时默认 `120` 秒，避免结构化 JSON 被中途截断。

第三方服务不要求实现 `/models`；模型名可以直接手填。面板会尝试读取模型列表，若服务
不提供该端点，会显示提示但仍允许运行分析。API Key 优先读取环境变量，未找到时使用本机
`config.json` 中的直接密钥；直接保存密钥后配置文件权限会收紧为 `600`。密钥不会通过
`/api/llm` 回传、不会写入分析结果，也不会进入模型上下文。

“LLM 智控”支持综合研判、持仓盯盘、大盘监控和智能交易四种重点。模型只消费当前
TDX/Paper 快照、买入计划、规则和决策记录，输出结构化告警与建议。其执行边界固定为
`advisory_only`、`paper_only`，不会修改规则阈值、记录 Paper 成交或调用券商下单。
分析结果写入 `data/llm_analysis_latest.json`，审计流水追加到
`data/llm_analysis_log.jsonl`。

每次 LLM 分析还会把买入计划中被降为 0% 或建议观察/减仓/退出的股票追加到
`data/llm_decision_log.jsonl`。`llm-evaluate` 使用策略的次日开盘、追价上限、滑点和
交易成本作为反事实基准，在未来 1/3/5/10 个交易日回填结果，输出
`data/llm_evaluation_latest.json`。未来数据不足的样本保持 `pending`，不计入正确率。

LLM 上下文目前包含：

- 四个主要指数的报价、成交额和日内位置；
- 全市场宽度：上涨/下跌/平盘家数、涨跌停家数、中位涨跌幅和涨跌幅榜；
- 上证指数 09:20/09:25 集合竞价匹配量、竞价价格和未匹配方向；
- 持仓与候选的 5 分钟分时承接特征：VWAP、开盘 30 分钟、最近 30 分钟量价和日内高低位置；
- TDX 概念板块当日/近 5 日强度，以及每只目标股的关联概念；
- TDX `/finance` 的股东户数、股本、资产、收入、营业利润和净利润摘要（金额统一为亿元）；
- TDX `/tdx/stat` 的 PE、股息率、趋势天数和 5/10/20/60 日涨跌幅。

为避免一次分析请求过大，上下文默认最多读取 `24` 个目标的分时、`24` 个目标的财务、
`8` 个相关概念板块；持仓优先于候选。超过上限或某一数据源不可用时，`data_gaps` 会明确
记录覆盖范围，不会用空值伪装成成功。当前上下文约 4 万字符，适合配置中的长上下文模型。

## 浏览器备用面板

`python3 positive_bias.py serve --open` 提供 `http://127.0.0.1:8800/` 的浏览器版，
只监听回环地址。它与原生桌面面板共用同一套 API 和读模型，视觉与 BNF 管理面板同族，
采用暖黑、琥珀、宋体标题和 A 股红涨绿跌，但围绕正乖离系统重新组织为：

- 信号带：MA20/MA60 正乖离、量比、流动性、距离 20 日高位和买入上限；
- 次日执行：买入计划、数量、单票仓位，并可直接记录 paper 成交；
- TDX 链路：服务在线状态、健康延迟、批量报价、前复权和成交额口径；
- Paper 持仓：TDX 现价、浮动盈亏、MA20 乖离、止损线、出场建议和 T+1；
- 回测区：净值曲线、胜率、盈亏比、回撤和逐笔统计；
- 决策日志：通过/否决原因与信号指标。

浏览器版上的“运行收盘扫描”“生成买入计划”“运行样本回测”使用后台任务，页面会轮询进度。
所有买卖动作都写入 `data/paper_account.json`，不会连接券商。

## 策略参数

生产参数集中在 [config.json](config.json)，核心字段由 `rule_contract` 锁定，防止静默调参。

| 层 | 规则 | 默认值 |
|---|---|---|
| 股票池 | 非 ST、非退市风险、排除特殊涨跌幅板块 | 开 |
| 股票池 | 股价、20 日均成交额 | `>=5元`、`>=1亿元` |
| 信号 | MA20 正乖离或 MA60 正乖离 | `[8%,25%]` 或 `[5%,20%]` |
| 信号 | 成交额量比 | `>=1.3`，基数为前 5 日 |
| 信号 | 趋势确认 | `close > MA60` 且 `MA20 > MA60` |
| 信号 | 价格位置 | `close >= 20日最高价 * 95%` |
| 过滤 | 财报、除权、涨跌停、重大风险公告 | 开 |
| 买入 | 次日 30 分钟内、最高追价 | 信号收盘价 `*1.02` |
| 仓位 | 单票、持仓数、总仓位 | `7.5%`、最多 10 只、上限 80% |
| 出场 | 硬止损、MA20、乖离、时间、移动止盈 | `-6% / <MA20 / <+3% / 10日 / 12%后回撤5%` |

“财报窗口”按公告日计算，为公告日前 5 个自然日至后 1 个自然日。“量比”严格使用成交额，
不使用股数；正常主源为本地 TDX，成交额是数据源上报值。

可选的概念透支过滤器默认关闭。启用前把 `data/concept_heat.example.json` 复制为
`data/concept_heat.json`，按 `{"limit_up_counts":{"600000":2}}` 维护每个代码的同概念涨停数，
再把 `filter.concept_overheat_enabled` 改为 `true`。

## 数据流程

```text
universe_hs.json
      │
      ▼
本地 TDX 前复权日K ──失败──▶ 东财前复权日K ──失败──▶ 腾讯日K(成交额估算)
      │
      ▼
价格信号 → 股票池/流动性/趋势/位置
      │
      ▼
事件过滤 → 财报/除权/涨跌停/重大风险
      │
      ├──▶ scan_latest.json / .md / .html
      └──▶ pending_buys.json → buy_plan_latest.json
```

本地 TDX 服务默认读取 `http://127.0.0.1:8080`，可用环境变量 `TDX_API_URL` 或
`config.json` 的 `data.tdx_url` 覆盖。TDX 日 K 为原始价，系统按 `/gbbq` 除权事件在
Python 侧做前复权；面板现价来自 TDX `/quote` 批量报价。腾讯降级路径会把成交额标记为
`proxy_close_x_volume`。

LLM 取数使用 TDX 的 `/quote`、`/kline/5minute`、`/index/5minute`、`/call_auction`、
`/block/data/index?file=block_gn.dat`、`/finance` 和 `/tdx/stat`。财报公告、除权、
风险公告等事件仍由 `events` 配置的东财/JSON 事件源提供；TDX 本身不提供完整公告新闻、
龙虎榜或逐笔 Level-2，因此这些内容不会出现在当前 LLM 上下文中。

## 输出

| 文件 | 内容 |
|---|---|
| `data/scan_latest.json` | 最新扫描摘要、候选、过滤明细和数据告警 |
| `data/scan_latest.md` / `.html` | 人类可读报告 |
| `data/pending_buys.json` | 收盘后待购池 |
| `data/buy_plan_latest.json` | 次日价格上限、股数和仓位检查 |
| `data/backtest_latest.json` / `.md` | 逐笔交易、净值曲线和绩效 |
| `data/decision_log.jsonl` | 信号与过滤结果审计流水 |
| `data/llm_analysis_latest.json` | 最新 LLM 大盘、持仓和交易建议 |
| `data/llm_analysis_log.jsonl` | LLM 分析审计流水 |
| `data/panel_latest.html` | 离线桌面面板快照 |
| `data/paper_account.json` | 本地面板 paper 现金、持仓和已平仓记录 |

## 重要限制

- 没有接入券商真实执行；`execution.enabled=true` 会直接报错。
- 回测没有历史全市场公告事件库，因此回测聚焦价格规则、可交易性过滤和出场链。
- 缺少历史 30 分钟线，回测只在次日开盘价不超过追价上限时成交，不假设盘中回落一定能在前 30 分钟买到。
- 正乖离系统不是均值回归系统。它交易的是趋势延续和过热区间，`+25%` 以上不再追。
- 涨跌停判断使用板块阈值和 `0.2` 个百分点容差；ST、科创、创业和北交所默认不进入股票池。

## 目录

```text
positive_bias/
  core/       纯规则：信号、过滤、买入、出场、规则契约
  data/       数据适配：TDX、东财、腾讯、事件
  services/   业务编排：扫描、计划、回测、报告、存储
  api/        本地面板 HTTP API
panel/        PySide6 原生桌面应用（正式入口）
  execution/  执行边界，默认仅 paper
tests/        离线单元测试和合成行情
data/         universe、缓存和运行产物
```

详细设计见 [ARCHITECTURE.md](ARCHITECTURE.md)。
