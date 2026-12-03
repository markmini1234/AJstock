"""Self-contained desktop dashboard for the positive-bias engine."""

from __future__ import annotations

import html
import json
from typing import Any


def _script_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace(
        "</", "<\\/"
    )


def render_panel(data: dict[str, Any], *, live: bool = False) -> str:
    initial_json = _script_json(data)
    strategy = html.escape(str(data.get("strategy_name") or "POSITIVE_BIAS"))
    data_date = html.escape(str(data.get("data_date") or "尚无扫描"))
    generated = html.escape(str(data.get("generated_at") or ""))
    live_attr = "true" if live else "false"
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="dark">
<title>正乖离 · TDX 交易终端</title>
<style>
:root{{
  --bg:#100e0b;--bg-2:#17130f;--panel:#1d1813;--panel-2:#241d16;
  --ink:#f2e9d9;--muted:#aa9c86;--faint:#6d6254;
  --line:rgba(233,207,165,.14);--line-soft:rgba(233,207,165,.07);
  --amber:#e9ad43;--amber-2:#ffd071;--amber-soft:rgba(233,173,67,.12);
  --up:#ef655a;--down:#42b77b;--blue:#7fb4cf;
  --danger:#ff766a;--radius:14px;--radius-sm:7px;
  --serif:"Iowan Old Style","Songti SC","STSong","Noto Serif CJK SC",Georgia,serif;
  --sans:"Avenir Next","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
  --mono:"SFMono-Regular","Cascadia Code","Roboto Mono",Menlo,monospace;
}}
*{{box-sizing:border-box}}html{{scroll-behavior:smooth}}
body{{margin:0;min-height:100vh;color:var(--ink);background:
radial-gradient(1200px 620px at 52% -18%,#382814 0%,transparent 62%),
linear-gradient(180deg,#120f0c 0%,var(--bg) 48%,#0c0a08 100%);
font:14px/1.55 var(--sans);-webkit-font-smoothing:antialiased}}
body:before{{content:"";position:fixed;inset:0;pointer-events:none;z-index:20;opacity:.045;
background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='180' height='180'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='3'/%3E%3C/filter%3E%3Crect width='180' height='180' filter='url(%23n)'/%3E%3C/svg%3E")}}
button,input{{font:inherit}}button{{color:inherit}}a{{color:inherit}}
.shell{{width:min(1480px,calc(100% - 44px));margin:0 auto;padding:22px 0 54px;position:relative}}
.rule-tape{{height:25px;display:flex;align-items:center;overflow:hidden;border-block:1px solid var(--line);
font:10px/1 var(--mono);letter-spacing:.12em;color:var(--faint);white-space:nowrap}}
.rule-tape span{{padding:0 18px;border-right:1px solid var(--line-soft)}}
.rule-tape b{{color:var(--amber);font-weight:500}}
header{{display:grid;grid-template-columns:1fr auto;gap:24px;align-items:end;padding:28px 0 22px}}
.brand-line{{display:flex;align-items:center;gap:12px;color:var(--amber);font:10px/1 var(--mono);letter-spacing:.24em}}
.brand-line:before{{content:"";width:34px;height:1px;background:var(--amber)}}
h1{{margin:7px 0 2px;font:600 clamp(38px,6vw,76px)/.94 var(--serif);letter-spacing:-.055em}}
h1 em{{font-style:normal;color:var(--amber-2)}}
.brand-sub{{margin:7px 0 0;color:var(--muted);letter-spacing:.12em;font-size:12px}}
.status-rail{{display:flex;flex-wrap:wrap;justify-content:flex-end;gap:8px;max-width:620px}}
.chip{{display:inline-flex;align-items:center;gap:7px;border:1px solid var(--line);background:rgba(29,24,19,.78);
padding:7px 11px;border-radius:999px;color:var(--muted);font-size:11px;letter-spacing:.045em;backdrop-filter:blur(8px)}}
.dot{{width:7px;height:7px;border-radius:50%;background:var(--faint);box-shadow:0 0 0 4px rgba(255,255,255,.025)}}
.dot.ok{{background:var(--down);box-shadow:0 0 12px rgba(66,183,123,.55)}}.dot.bad{{background:var(--danger);box-shadow:0 0 12px rgba(255,118,106,.5)}}
.hero{{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(270px,.7fr);border:1px solid var(--line);
background:linear-gradient(135deg,rgba(37,29,20,.95),rgba(20,17,13,.96));border-radius:var(--radius);overflow:hidden;
box-shadow:0 28px 80px rgba(0,0,0,.32);animation:rise .55s cubic-bezier(.16,1,.3,1) both}}
.hero-main{{padding:clamp(24px,4vw,48px);position:relative}}
.eyebrow{{font:10px/1 var(--mono);letter-spacing:.22em;color:var(--faint)}}
.hero-number{{display:flex;align-items:flex-end;gap:12px;margin:18px 0 7px}}
.hero-number strong{{font:500 clamp(74px,12vw,142px)/.72 var(--serif);letter-spacing:-.08em;color:var(--amber-2)}}
.hero-number span{{padding-bottom:5px;color:var(--muted);font-size:13px}}
.hero p{{max-width:650px;margin:19px 0 0;color:var(--muted)}}
.actions{{display:flex;flex-wrap:wrap;gap:9px;margin-top:26px}}
.btn{{border:1px solid var(--line);border-radius:999px;background:transparent;padding:10px 16px;cursor:pointer;
transition:transform .18s ease,background .18s ease,border-color .18s ease,color .18s ease}}
.btn:hover{{transform:translateY(-1px);border-color:rgba(233,173,67,.45);background:var(--amber-soft);color:var(--amber-2)}}
.btn.primary{{background:var(--amber);border-color:var(--amber);color:#1b140b;font-weight:650}}
.btn.primary:hover{{background:var(--amber-2);color:#15100a}}
.btn:disabled{{opacity:.42;cursor:not-allowed;transform:none}}
.btn.small{{padding:6px 11px;font-size:11px}}
.day-card{{padding:26px;border-left:1px solid var(--line);display:flex;flex-direction:column;justify-content:space-between;
background:repeating-linear-gradient(135deg,transparent 0 12px,rgba(255,255,255,.014) 12px 13px)}}
.day-date{{font:500 clamp(24px,3vw,38px)/1.15 var(--serif);margin:7px 0 4px}}
.day-meta{{display:grid;gap:12px;margin-top:25px}} .day-meta div{{display:flex;justify-content:space-between;border-bottom:1px solid var(--line-soft);padding-bottom:8px;color:var(--muted)}}
.day-meta b{{font:500 13px/1.4 var(--mono);color:var(--ink)}}
.stats{{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:10px;margin:14px 0}}
.stat{{padding:17px 17px 15px;border:1px solid var(--line);border-radius:var(--radius);background:rgba(25,21,16,.82);position:relative;overflow:hidden}}
.stat:after{{content:"";position:absolute;left:0;top:0;bottom:0;width:2px;background:var(--amber);opacity:.65}}
.stat span{{display:block;color:var(--muted);font-size:11px;letter-spacing:.06em}}
.stat strong{{display:block;margin-top:5px;font:500 25px/1.2 var(--mono);font-variant-numeric:tabular-nums}}
.stat small{{font:400 10px/1 var(--sans);color:var(--faint);margin-left:4px}}
.section{{margin-top:14px;border:1px solid var(--line);border-radius:var(--radius);background:rgba(25,21,16,.83);overflow:hidden;
animation:rise .55s cubic-bezier(.16,1,.3,1) both}}
.section-head{{display:flex;align-items:center;gap:13px;padding:17px 19px;border-bottom:1px solid var(--line)}}
.section-head h2{{margin:0;font:600 16px/1.2 var(--serif);letter-spacing:.04em}}
.section-head .tag{{color:var(--faint);font:9px/1 var(--mono);letter-spacing:.2em}}
.section-head .count{{margin-left:auto;color:var(--muted);font:11px/1 var(--mono)}}
.signal-tape{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:1px;background:var(--line-soft)}}
.signal{{background:var(--panel);padding:18px;min-height:185px;display:flex;flex-direction:column;position:relative}}
.signal:hover{{background:var(--panel-2)}}
.signal-top{{display:flex;justify-content:space-between;gap:12px;align-items:flex-start}}
.signal code{{color:var(--faint);font:10px/1 var(--mono);letter-spacing:.08em}}
.signal h3{{margin:4px 0 0;font:600 18px/1.2 var(--serif)}} .signal .bias{{font:500 25px/1 var(--mono);color:var(--up)}}
.signal .bias small{{display:block;margin-top:4px;color:var(--faint);font-size:9px;letter-spacing:.12em}}
.metric-grid{{display:grid;grid-template-columns:1fr 1fr;gap:7px 13px;margin-top:auto;padding-top:20px}}
.metric-grid span{{font-size:10px;color:var(--faint)}} .metric-grid b{{display:block;font:12px/1.4 var(--mono);color:var(--muted)}}
.signal .cap{{color:var(--amber-2)}}
.split{{display:grid;grid-template-columns:1.28fr .72fr;gap:14px;margin-top:14px}} .split>.section{{margin-top:0}}
.table-wrap{{overflow:auto}} table{{width:100%;border-collapse:collapse;font-size:12.5px}}
th,td{{padding:10px 12px;text-align:right;border-bottom:1px solid var(--line-soft);white-space:nowrap}}
th:first-child,td:first-child,th:nth-child(2),td:nth-child(2){{text-align:left}}
th{{color:var(--faint);font-size:10px;font-weight:500;letter-spacing:.09em;border-bottom-color:var(--line)}}
tbody tr:last-child td{{border-bottom:0}}tbody tr:hover td{{background:var(--amber-soft)}}
.n{{font-family:var(--mono);font-variant-numeric:tabular-nums}}.up{{color:var(--up)}}.down{{color:var(--down)}}.amber{{color:var(--amber-2)}}
.pill{{display:inline-flex;align-items:center;gap:5px;border-radius:999px;padding:2px 8px;font-size:10px;color:var(--blue);
border:1px solid rgba(127,180,207,.26);background:rgba(127,180,207,.08)}}
.pill.sell{{color:var(--up);border-color:rgba(239,101,90,.3);background:rgba(239,101,90,.08)}}
.pill.hold{{color:var(--down);border-color:rgba(66,183,123,.28);background:rgba(66,183,123,.08)}}
.empty{{padding:34px 20px;color:var(--faint);text-align:center}}
.tdx-card{{padding:19px;display:grid;gap:15px}}
.tdx-pulse{{display:flex;align-items:center;gap:13px;padding-bottom:14px;border-bottom:1px solid var(--line-soft)}}
.pulse-ring{{width:44px;height:44px;border-radius:50%;border:1px solid var(--line);display:grid;place-items:center;position:relative}}
.pulse-ring:after{{content:"";width:9px;height:9px;border-radius:50%;background:var(--down);box-shadow:0 0 18px rgba(66,183,123,.75)}}
.pulse-ring.bad:after{{background:var(--danger);box-shadow:0 0 18px rgba(255,118,106,.65)}}
.tdx-pulse strong{{display:block;font:600 16px/1.2 var(--serif)}}.tdx-pulse span{{color:var(--muted);font-size:11px}}
.kv{{display:grid;grid-template-columns:1fr auto;gap:9px;font-size:11.5px;color:var(--muted)}}
.kv b{{font:500 11.5px/1.4 var(--mono);color:var(--ink);text-align:right;word-break:break-all}}
.quote{{padding:13px;border:1px solid var(--line-soft);border-radius:10px;background:rgba(0,0,0,.12)}}
.quote-head{{display:flex;justify-content:space-between;color:var(--faint);font-size:10px;letter-spacing:.08em}}
.quote-price{{margin-top:7px;font:500 30px/1 var(--mono);color:var(--amber-2)}}
.quote-meta{{display:flex;gap:12px;margin-top:7px;color:var(--muted);font-size:11px}}
.chart{{padding:9px 12px 15px 10px}} svg{{display:block;width:100%;height:auto;overflow:visible}}
.jobbar{{position:fixed;right:24px;bottom:24px;z-index:60;width:min(390px,calc(100vw - 32px));padding:14px 16px;
border:1px solid rgba(233,173,67,.35);border-radius:12px;background:rgba(22,18,13,.96);backdrop-filter:blur(16px);
box-shadow:0 22px 70px rgba(0,0,0,.5);opacity:0;visibility:hidden;pointer-events:none;transform:translateY(24px);
transition:transform .35s cubic-bezier(.16,1,.3,1),opacity .22s ease,visibility .22s}}
.jobbar.show{{opacity:1;visibility:visible;pointer-events:auto;transform:none}}.jobbar-top{{display:flex;justify-content:space-between;gap:12px}}.jobbar strong{{font:600 13px/1.4 var(--serif)}}
.jobbar code{{font:10px/1 var(--mono);color:var(--faint)}}.job-message{{margin-top:7px;color:var(--muted);font-size:11.5px;min-height:18px}}
.progress{{height:2px;margin-top:11px;background:var(--line-soft);overflow:hidden}}
.progress i{{display:block;height:100%;width:35%;background:var(--amber);animation:scan 1.25s ease-in-out infinite}}
.progress.done i{{width:100%;animation:none;background:var(--down)}}.progress.error i{{width:100%;animation:none;background:var(--danger)}}
@keyframes scan{{0%{{transform:translateX(-105%)}}100%{{transform:translateX(310%)}}}}
@keyframes rise{{from{{opacity:0;transform:translateY(12px)}}to{{opacity:1;transform:none}}}}
.section:nth-of-type(2){{animation-delay:.05s}}.section:nth-of-type(3){{animation-delay:.09s}}.section:nth-of-type(4){{animation-delay:.13s}}
dialog{{border:1px solid var(--line);border-radius:14px;background:var(--panel);color:var(--ink);padding:0;width:min(420px,calc(100vw - 32px));
box-shadow:0 30px 100px rgba(0,0,0,.7)}}dialog::backdrop{{background:rgba(6,5,4,.72);backdrop-filter:blur(7px)}}
.dialog-inner{{padding:22px}}.dialog-inner h3{{margin:0 0 4px;font:600 22px/1.2 var(--serif)}}.dialog-inner p{{margin:0 0 18px;color:var(--muted);font-size:12px}}
.field{{display:grid;gap:6px;margin:12px 0}}.field label{{font-size:10px;letter-spacing:.1em;color:var(--faint)}}
.field input{{width:100%;padding:10px 12px;border:1px solid var(--line);border-radius:8px;background:#120f0c;color:var(--ink);font-family:var(--mono)}}
.dialog-actions{{display:flex;justify-content:flex-end;gap:8px;margin-top:20px}}
footer{{padding:28px 2px 0;display:flex;justify-content:space-between;gap:15px;color:var(--faint);font-size:10px;letter-spacing:.08em}}
@media(max-width:1050px){{.stats{{grid-template-columns:repeat(3,1fr)}}.split{{grid-template-columns:1fr}}.hero{{grid-template-columns:1fr}}.day-card{{border-left:0;border-top:1px solid var(--line)}}}}
@media(max-width:700px){{.shell{{width:min(100% - 24px,1480px)}}header{{grid-template-columns:1fr}}.status-rail{{justify-content:flex-start}}.stats{{grid-template-columns:repeat(2,1fr)}}.hero-main{{padding:25px 20px}}.day-card{{padding:20px}}.rule-tape{{display:none}}h1{{font-size:50px}}.actions .btn{{flex:1}}footer{{display:block}}}}
@media(prefers-reduced-motion:reduce){{*,*:before,*:after{{animation-duration:.01ms!important;transition-duration:.01ms!important}}}}
</style>
</head>
<body>
<div class="rule-tape">
  <span>POSITIVE BIAS / <b>MA20 +8—25%</b></span>
  <span>MA60 <b>+5—20%</b></span>
  <span>AMOUNT RATIO <b>≥1.30</b></span>
  <span>TREND <b>CLOSE&gt;MA60 · MA20&gt;MA60</b></span>
  <span>ENTRY WINDOW <b>NEXT 30 MIN</b></span>
  <span>EXIT <b>−6% / MA20 / +3% / 10D</b></span>
</div>
<main class="shell">
  <header>
    <div>
      <div class="brand-line">TDX MARKET TERMINAL</div>
      <h1>正<em>乖离</em></h1>
      <p class="brand-sub">趋势延续 · 收盘确认 · 次日执行</p>
    </div>
    <div class="status-rail">
      <span class="chip"><i id="tdxDot" class="dot"></i><span id="tdxLabel">TDX 检测中</span></span>
      <span class="chip">PAPER ONLY</span>
      <span class="chip" id="marketTime">--</span>
    </div>
  </header>

  <section class="hero">
    <div class="hero-main">
      <div class="eyebrow">LIVE SIGNAL DESK · {data_date}</div>
      <div class="hero-number"><strong id="heroCandidates">0</strong><span>只通过全部过滤</span></div>
      <p id="heroCopy">正在读取扫描结果。</p>
      <div class="actions">
        <button class="btn primary" data-action="scan">运行收盘扫描</button>
        <button class="btn" data-action="plan">生成买入计划</button>
        <button class="btn" data-action="backtest">运行样本回测</button>
        <button class="btn" id="refreshBtn">刷新面板</button>
      </div>
    </div>
    <aside class="day-card">
      <div>
        <div class="eyebrow">MARKET DATE</div>
        <div class="day-date" id="dataDate">{data_date}</div>
        <div class="status-rail" style="justify-content:flex-start">
          <span class="chip" id="sourceChip">数据源 --</span>
        </div>
      </div>
      <div class="day-meta">
        <div><span>Universe</span><b id="universeCount">—</b></div>
        <div><span>价格信号</span><b id="signalCount">—</b></div>
        <div><span>TDX 延迟</span><b id="tdxLatency">—</b></div>
        <div><span>执行状态</span><b>paper / dry-run</b></div>
      </div>
    </aside>
  </section>

  <section class="stats">
    <div class="stat"><span>Paper 权益</span><strong id="paperEquity">—</strong></div>
    <div class="stat"><span>累计收益</span><strong id="paperReturn">—</strong></div>
    <div class="stat"><span>浮动盈亏</span><strong id="unrealizedPnl">—</strong></div>
    <div class="stat"><span>已实现盈亏</span><strong id="realizedPnl">—</strong></div>
    <div class="stat"><span>当前持仓</span><strong id="positionCount">0</strong></div>
    <div class="stat"><span>计划仓位</span><strong id="grossExposure">—</strong></div>
  </section>

  <section class="section">
    <div class="section-head"><h2>信号带</h2><span class="tag">SIGNAL TAPE</span><span class="count" id="signalTapeCount">0 rows</span></div>
    <div class="signal-tape" id="signalTape"></div>
  </section>

  <div class="split">
    <section class="section">
      <div class="section-head"><h2>次日执行</h2><span class="tag">NEXT SESSION</span><span class="count" id="planCount">0 plans</span></div>
      <div class="table-wrap" id="planTable"></div>
    </section>
    <section class="section">
      <div class="section-head"><h2>TDX 链路</h2><span class="tag">DATA SOURCE</span></div>
      <div class="tdx-card" id="tdxCard"></div>
    </section>
  </div>

  <section class="section">
    <div class="section-head"><h2>Paper 持仓</h2><span class="tag">OPEN POSITIONS</span><span class="count" id="paperHint">T+1</span></div>
    <div class="table-wrap" id="positionTable"></div>
  </section>

  <div class="split">
    <section class="section">
      <div class="section-head"><h2>回测曲线</h2><span class="tag">EQUITY CURVE</span><span class="count" id="backtestRange">—</span></div>
      <div class="chart" id="equityChart"></div>
      <div class="table-wrap" id="backtestMetrics"></div>
    </section>
    <section class="section">
      <div class="section-head"><h2>最近成交</h2><span class="tag">CLOSED</span></div>
      <div class="table-wrap" id="closedTable"></div>
    </section>
  </div>

  <section class="section">
    <div class="section-head"><h2>决策日志</h2><span class="tag">WHY IT HAPPENED</span></div>
    <div class="table-wrap" id="decisionTable"></div>
  </section>
  <footer><span>{strategy}</span><span id="generatedAt">生成于 {generated}</span></footer>
</main>

<aside class="jobbar" id="jobbar">
  <div class="jobbar-top"><strong id="jobTitle">任务</strong><code id="jobId"></code></div>
  <div class="job-message" id="jobMessage"></div>
  <div class="progress" id="jobProgress"><i></i></div>
</aside>

<dialog id="tradeDialog">
  <form method="dialog" class="dialog-inner" id="tradeForm">
    <h3 id="tradeTitle">记录成交</h3>
    <p id="tradeSubtitle"></p>
    <input type="hidden" id="tradeKind"><input type="hidden" id="tradeCode">
    <div class="field"><label>成交价</label><input id="tradePrice" type="number" min="0" step="0.001" required></div>
    <div class="field"><label>数量</label><input id="tradeQuantity" type="number" min="100" step="100" required></div>
    <div class="dialog-actions"><button class="btn" value="cancel">取消</button><button class="btn primary" value="default" id="tradeSubmit">确认</button></div>
  </form>
</dialog>

<script>
const INITIAL_DATA={initial_json};
const LIVE={live_attr};
let state=INITIAL_DATA;
const $=id=>document.getElementById(id);
const esc=v=>String(v??"—").replace(/[&<>"']/g,c=>({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}})[c]);
const num=(v,d=2)=>{{const n=Number(v);return Number.isFinite(n)?n.toLocaleString("zh-CN",{{minimumFractionDigits:d,maximumFractionDigits:d}}):"—";}};
const money=v=>Number(v??0).toLocaleString("zh-CN",{{minimumFractionDigits:2,maximumFractionDigits:2}});
const signed=(v,suffix="")=>{{const n=Number(v);if(!Number.isFinite(n))return"—";return `<span class="${{n>0?"up":n<0?"down":""}}">${{n>0?"+":""}}${{num(n,2)}}${{suffix}}</span>`}};
const pct=v=>`${{num(Number(v||0),2)}}%`;
const fmtDate=s=>String(s||"—").slice(0,10);
const floorLots=q=>Math.floor(Math.max(0,Number(q)||0)/100)*100;
const buyRatio=a=>{{
  if(!a)return 0;
  if(a.buy_ratio_pct!=null)return Number(a.buy_ratio_pct)/100;
  return 0;
}};
function table(headers,rows,empty="暂无记录"){{
  if(!rows.length)return `<div class="empty">${{esc(empty)}}</div>`;
  return `<table><thead><tr>${{headers.map(h=>`<th>${{esc(h)}}</th>`).join("")}}</tr></thead><tbody>${{rows.join("")}}</tbody></table>`;
}}
function renderSignals(){{
  const items=state.signals||[];
  $("heroCandidates").textContent=items.length;
  $("signalTapeCount").textContent=`${{items.length}} rows`;
  $("signalTape").innerHTML=items.length?items.map(item=>{{
    const m=item.signal?.metrics||{{}};
    const d20=Number(m.ma20_bias_pct||0), d60=Number(m.ma60_bias_pct||0);
    return `<article class="signal">
      <div class="signal-top"><div><code>${{esc(item.code)}}</code><h3>${{esc(item.name)}}</h3></div>
      <div class="bias">${{d20>=8?`+${{num(d20)}}%`:`${{num(d60)}}%`}}<small>${{d20>=8?"MA20 BIAS":"MA60 BIAS"}}</small></div></div>
      <div class="metric-grid">
        <div><span>成交额量比</span><b>${{num(m.amount_ratio)}}×</b></div>
        <div><span>20日均额</span><b>${{num(m.avg_amount_20d_yi)}}亿</b></div>
        <div><span>距20日高位</span><b>${{num(Number(m.close_to_high_ratio||0)*100,1)}}%</b></div>
        <div><span>买入上限</span><b class="cap">${{num(item.max_entry_price)}}</b></div>
      </div></article>`;
  }}).join(""):`<div class="empty" style="grid-column:1/-1">当前没有通过信号与过滤层的候选</div>`;
  $("heroCopy").textContent=items.length?`数据日 ${{fmtDate(state.data_date)}}，${{items.length}} 只通过价格信号与事件过滤。所有买入均等待下一交易日开盘后 30 分钟确认。`:`数据日 ${{fmtDate(state.data_date)}}，当前无正乖离候选。扫描仍保持规则锁定与数据新鲜度检查。`;
}}
function renderPlan(){{
  const p=state.plan||{{}}, plans=p.plans||[];
  const advice=state.llm?.trade_advice||{{}};
  $("planCount").textContent=`${{plans.length}} plans`;
  $("grossExposure").innerHTML=`${{num(Number(p.ending_gross_exposure_pct||0)*100,1)}}<small>%</small>`;
  const rows=plans.map(plan=>{{
    const itemAdvice=advice[plan.code],ratio=buyRatio(itemAdvice),quantity=floorLots(Number(plan.quantity)*ratio);
    const status=!itemAdvice||itemAdvice.buy_ratio_pct==null?"待智能建议":quantity<=0?"不建议买入":"自动下单";
    return `<tr>
      <td>${{esc(plan.code)}}</td><td>${{esc(plan.name)}}</td>
      <td class="n">${{num(plan.signal_price)}}</td><td class="n amber">${{num(plan.max_entry_price)}}</td>
      <td class="n">${{num(plan.quantity,0)}}</td><td class="n">${{num(Number(plan.position_pct)*100,1)}}%</td>
      <td class="n">${{num(ratio*100,1)}}%</td><td class="n">${{num(quantity,0)}}</td>
      <td class="n">${{num(Number(plan.position_pct)*ratio*100,1)}}%</td><td>${{esc(status)}}</td>
    </tr>`;
  }});
  $("planTable").innerHTML=table(["代码","名称","信号价","最高买入","计划数量","单票计划","买入比例","本次数量","实际仓位","状态"],rows,"暂无买入计划，请先运行扫描和计划");
}}
function renderPaper(){{
  const p=state.paper||{{}}, positions=p.positions||[];
  $("paperEquity").textContent=money(p.equity);
  $("paperReturn").innerHTML=signed(p.total_return_pct,"%");
  $("unrealizedPnl").innerHTML=signed(p.unrealized_pnl);
  $("realizedPnl").innerHTML=signed(p.realized_pnl);
  $("positionCount").textContent=positions.length;
  const rows=positions.map(pos=>`<tr>
    <td>${{esc(pos.code)}}</td><td>${{esc(pos.name)}}</td><td>${{fmtDate(pos.entry_date)}}</td>
    <td class="n">${{num(pos.entry_price)}}</td><td class="n">${{num(pos.last_price)}}</td><td class="n">${{num(pos.quantity,0)}}</td>
    <td>${{signed(pos.pnl_amount)}}</td><td>${{signed(pos.pnl_pct,"%")}}</td><td class="n">${{num(pos.current_bias_pct)}}%</td>
    <td class="n">${{num(pos.stop_price)}}</td><td>${{pos.exit_signal?`<span class="pill sell">${{esc(pos.exit_reason)}}</span>`:`<span class="pill hold">持有</span>`}}</td>
    <td><button class="btn small" data-sell="${{esc(pos.code)}}" data-price="${{pos.last_price}}" data-qty="${{pos.quantity}}" data-name="${{esc(pos.name)}}" data-reason="${{esc(pos.exit_reason||"panel_manual")}}">卖出</button></td>
  </tr>`);
  $("positionTable").innerHTML=table(["代码","名称","入场日","入场价","现价","数量","浮盈亏","盈亏%","MA20乖离","止损线","出场信号","Paper"],rows,"暂无 paper 持仓，可从买入计划记录成交");
}}
function renderClosed(){{
  const rows=(state.paper?.closed||[]).map(t=>`<tr>
    <td>${{esc(t.code)}}</td><td>${{esc(t.name)}}</td><td>${{fmtDate(t.exit_date)}}</td>
    <td class="n">${{num(t.exit_price)}}</td><td>${{signed(t.pnl_amount)}}</td><td>${{signed(t.pnl_pct,"%")}}</td><td>${{esc(t.exit_reason)}}</td>
  </tr>`);
  $("closedTable").innerHTML=table(["代码","名称","卖出日","卖出价","盈亏","收益%","原因"],rows,"暂无已平仓 paper 交易");
}}
function renderBacktest(){{
  const b=state.backtest||{{}}, m=b.metrics||{{}}, curve=b.equity_curve||[];
  $("backtestRange").textContent=b.start?`${{fmtDate(b.start)}} → ${{fmtDate(b.end)}}`:"—";
  $("equityChart").innerHTML=curve.length>1?chartSvg(curve):`<div class="empty">暂无回测净值曲线</div>`;
  const rows=[
    ["总收益",signed(m.total_return_pct,"%")],["胜率",`${{num(m.win_rate_pct)}}%`],["盈亏比",num(m.profit_factor)],
    ["最大回撤",`${{num(m.max_drawdown_pct)}}%`],["交易数",num(m.trades,0)],["平均持有",`${{num(m.avg_holding_days)}}日`]
  ];
  $("backtestMetrics").innerHTML=table(["指标","数值"],rows.map(r=>`<tr><td>${{r[0]}}</td><td class="n">${{r[1]}}</td></tr>`));
}}
function chartSvg(curve){{
  const w=860,h=260,pad={{l:16,r:70,t:28,b:25}};
  const values=curve.map(p=>Number(p.equity)),lo=Math.min(...values),hi=Math.max(...values),span=(hi-lo)||1;
  const x=i=>pad.l+i*(w-pad.l-pad.r)/(curve.length-1),y=v=>pad.t+(1-(v-lo)/span)*(h-pad.t-pad.b);
  const points=curve.map((p,i)=>`${{x(i).toFixed(1)}},${{y(values[i]).toFixed(1)}}`).join(" ");
  const area=`M${{x(0)}},${{h-pad.b}} L${{points.replaceAll(" "," L")}} L${{x(curve.length-1)}},${{h-pad.b}} Z`;
  const grid=[0,1,2,3].map(i=>{{const yy=pad.t+i*(h-pad.t-pad.b)/3;return `<line x1="${{pad.l}}" x2="${{w-pad.r}}" y1="${{yy}}" y2="${{yy}}" stroke="var(--line-soft)"/>`}}).join("");
  const labels=[0,1,2,3].map(i=>{{const val=hi-i*span/3;return `<text x="${{w-pad.r+8}}" y="${{pad.t+i*(h-pad.t-pad.b)/3+4}}" fill="var(--faint)" font-size="10" font-family="var(--mono)">${{num(val,0)}}</text>`}}).join("");
  return `<svg viewBox="0 0 ${{w}} ${{h}}" role="img" aria-label="回测净值曲线"><defs><linearGradient id="eqfill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="rgba(233,173,67,.28)"/><stop offset="1" stop-color="rgba(233,173,67,0)"/></linearGradient></defs>${{grid}}${{labels}}<path d="${{area}}" fill="url(#eqfill)"/><polyline points="${{points}}" fill="none" stroke="var(--amber-2)" stroke-width="2.2" stroke-linejoin="round"/><text x="${{x(curve.length-1)}}" y="${{y(values.at(-1))-10}}" text-anchor="end" fill="var(--amber-2)" font-size="11" font-family="var(--mono)">${{num(values.at(-1))}}</text></svg>`;
}}
function renderTdx(){{
  const t=state.tdx||{{}},sample=t.sample||{{}},online=t.online===true;
  $("tdxDot").className=`dot ${{online?"ok":"bad"}}`;
  $("tdxLabel").textContent=online?"TDX ONLINE":"TDX OFFLINE";
  $("sourceChip").textContent=`${{esc(t.provider||"auto")}} · ${{esc((t.route||[]).join(" → ")||"tdx")}}`;
  $("tdxLatency").textContent=t.latency_ms!=null?`${{num(t.latency_ms,1)}} ms`:"—";
  const sampleHtml=sample.code?`<div class="quote"><div class="quote-head"><span>${{esc(sample.code)}}</span><span>TDX QUOTE</span></div>
    <div class="quote-price">${{num(sample.price,3)}}</div><div class="quote-meta"><span>${{signed(sample.pct_change,"%")}}</span><span>H ${{num(sample.high,3)}}</span><span>L ${{num(sample.low,3)}}</span></div></div>`:`<div class="empty">${{esc(t.error||"未取得 TDX 报价")}}</div>`;
  $("tdxCard").innerHTML=`<div class="tdx-pulse"><div class="pulse-ring ${{online?"":"bad"}}"></div><div><strong>${{online?"行情服务在线":"行情服务离线"}}</strong><span>${{online?"本地前复权日K与实时报价可用":"请检查 TDX 服务是否启动"}}</span></div></div>
    <div class="kv"><span>Endpoint</span><b>${{esc(t.url||"—")}}</b><span>健康延迟</span><b>${{t.latency_ms!=null?num(t.latency_ms,1)+" ms":"—"}}</b><span>成交额口径</span><b>TDX reported</b><span>前复权</span><b>gbbq affine</b></div>${{sampleHtml}}`;
}}
function renderDecisions(){{
  const rows=(state.decisions||[]).map(d=>`<tr><td>${{esc((d.ts||"").slice(0,19).replace("T"," "))}}</td><td>${{esc(d.code)}}</td><td>${{esc(d.name)}}</td>
    <td>${{d.passed?'<span class="pill hold">通过</span>':'<span class="pill sell">否决</span>'}}</td><td>${{esc((d.reasons||[]).join("; ")||"—")}}</td>
    <td class="n">${{num(d.metrics?.ma20_bias_pct)}}%</td><td class="n">${{num(d.metrics?.amount_ratio)}}×</td></tr>`);
  $("decisionTable").innerHTML=table(["时间","代码","名称","结果","原因","MA20乖离","量比"],rows,"暂无决策日志");
}}
function render(){{
  $("dataDate").textContent=fmtDate(state.data_date||"尚无扫描");
  $("marketTime").textContent=(state.market_time||"").replace("T"," ").slice(0,19);
  $("generatedAt").textContent=`生成于 ${{(state.generated_at||"").replace("T"," ").slice(0,19)}}`;
  $("universeCount").textContent=num(state.summary?.universe,0);
  $("signalCount").textContent=num(state.summary?.signal_passed,0);
  renderSignals();renderPlan();renderPaper();renderClosed();renderBacktest();renderTdx();renderDecisions();
}}
async function api(path,options={{}}){{
  const res=await fetch(path,{{...options,headers:{{"Content-Type":"application/json",...(options.headers||{{}})}}}});
  const data=await res.json().catch(()=>({{error:"响应不是 JSON"}}));
  if(!res.ok||data.error)throw new Error(data.error||`HTTP ${{res.status}}`);
  return data;
}}
async function refresh(){{
  if(!LIVE)return;
  try{{state=await api("/api/panel");render();}}catch(e){{console.warn("panel refresh failed",e)}}
}}
function showJob(job){{
  $("jobbar").classList.add("show");$("jobTitle").textContent=job.name;$("jobId").textContent=job.id;
  $("jobMessage").textContent=job.message||"";$("jobProgress").className=`progress ${{job.status==="done"?"done":job.status==="error"?"error":""}}`;
}}
async function pollJob(id){{
  for(;;){{
    const job=await api(`/api/jobs/${{encodeURIComponent(id)}}`);showJob(job);
    if(job.status==="done"){{await refresh();setTimeout(()=>$("jobbar").classList.remove("show"),2200);return;}}
    if(job.status==="error"){{setTimeout(()=>$("jobbar").classList.remove("show"),4500);return;}}
    await new Promise(r=>setTimeout(r,900));
  }}
}}
async function startJob(action){{
  if(!LIVE){{alert("请通过 python3 positive_bias.py serve 启动面板服务");return;}}
  document.querySelectorAll("[data-action]").forEach(b=>b.disabled=true);
  try{{const options=action==="backtest"?{{sample:30,start:"2024-01-01"}}:action==="scan"?{{workers:8}}:{{}};
    const job=await api(`/api/actions/${{action}}`,{{method:"POST",body:JSON.stringify({{options}})}});showJob(job);await pollJob(job.id);}}
  catch(e){{$("jobbar").classList.add("show");$("jobTitle").textContent="任务失败";$("jobMessage").textContent=e.message;$("jobProgress").className="progress error";}}
  finally{{document.querySelectorAll("[data-action]").forEach(b=>b.disabled=false);}}
}}
function openTrade(kind,code,name,price,quantity,reason){{
  $("tradeKind").value=kind;$("tradeCode").value=code;$("tradeTitle").textContent=kind==="buy"?`记录买入 · ${{name}}`:`记录卖出 · ${{name}}`;
  $("tradeSubtitle").textContent=kind==="buy"?"只在计划价格上限内记录 paper 成交；不会发送真实委托。":"以 TDX 当前价卖出 paper 持仓，遵循 T+1。";
  $("tradePrice").value=price;$("tradeQuantity").value=quantity||100;$("tradeQuantity").disabled=kind==="sell";
  $("tradeForm").dataset.reason=reason||"panel_manual";$("tradeDialog").showModal();
}}
$("tradeForm").addEventListener("submit",async e=>{{
  const action=e.submitter?.value;if(action==="cancel")return;e.preventDefault();
  const kind=$("tradeKind").value,body={{code:$("tradeCode").value,price:Number($("tradePrice").value),quantity:Number($("tradeQuantity").value)}};
  if(kind==="sell")body.reason=$("tradeForm").dataset.reason||"panel_manual";
  try{{await api(`/api/actions/paper-${{kind}}`,{{method:"POST",body:JSON.stringify(body)}});$("tradeDialog").close();await refresh();}}
  catch(err){{alert(err.message);}}
}});
document.addEventListener("click",e=>{{
  const action=e.target.closest("[data-action]");if(action){{startJob(action.dataset.action);return;}}
  const buy=e.target.closest("[data-buy]");if(buy){{openTrade("buy",buy.dataset.buy,buy.dataset.name,buy.dataset.price,buy.dataset.qty);return;}}
  const sell=e.target.closest("[data-sell]");if(sell){{openTrade("sell",sell.dataset.sell,sell.dataset.name,sell.dataset.price,sell.dataset.qty,sell.dataset.reason);}}
}});
$("refreshBtn").addEventListener("click",refresh);
render();
if(LIVE){{refresh();setInterval(refresh,30000);setInterval(()=>{{$("marketTime").textContent=new Date().toLocaleString("zh-CN",{{hour12:false}}).replaceAll("/","-");}},1000);}}
</script>
</body></html>"""
