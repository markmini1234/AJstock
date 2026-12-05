"""TDX Data Link page: Health KPIs, visual provider route flow, latency history, sample quote card."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout

from panel.charts import LatencyBars
from panel.components import KpiCard, SectionCard, StatusDot, Tag
from panel.pages.common import clear_layout
from panel.theme import AMBER, DN, FONT_MONO, LINE, T1, T2, T3, WARN
from panel.widgets import Page, fmt_num, fmt_signed, pnl_color


class TdxPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(worker, "TDX 数据链路", "本地行情服务、前复权、实时报价与降级顺序")
        self.own_kinds = {"tdx"}
        self._latency_history: list[float] = []

    def reload(self) -> None:
        self.worker.submit_panel("tdx")

    def on_data(self, data: dict[str, Any]) -> None:
        clear_layout(self.body)
        tdx = data.get("tdx") or {}
        sample = tdx.get("sample") or {}
        online = bool(tdx.get("online"))
        lat = tdx.get("latency_ms")
        if lat is not None:
            try:
                self._latency_history.append(float(lat))
                self._latency_history = self._latency_history[-14:]
            except (TypeError, ValueError):
                pass

        # 4 KPIs
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(14)
        kpi_row.addWidget(
            KpiCard("服务状态", "ONLINE" if online else "OFFLINE", str(tdx.get("url") or "未配置"), value_color=DN if online else WARN),
            1,
        )
        kpi_row.addWidget(
            KpiCard(
                "健康延迟",
                f"{fmt_num(lat, '{:,.1f}')} ms",
                "health + quote 探针",
                right_widget=LatencyBars(self._latency_history or ([float(lat)] if lat else [40.0])),
            ),
            1,
        )
        kpi_row.addWidget(
            KpiCard(
                "报价样本",
                str(sample.get("code") or "—"),
                f"{fmt_num(sample.get('price'), '{:,.3f}')} · {fmt_signed(sample.get('pct_change'), '%')}",
                value_color=pnl_color(sample.get("pct_change")),
            ),
            1,
        )
        kpi_row.addWidget(
            KpiCard("路由模式", str(tdx.get("provider") or "auto").upper(), "主源优先 · 自动降级"),
            1,
        )
        self.body.addLayout(kpi_row)

        # Provider Route Flow Card
        route = list(tdx.get("route") or ["tdx", "eastmoney", "tencent"])
        route_card = SectionCard("数据源降级链路", "按顺序尝试，主源不可用时自动切换")
        flow = QHBoxLayout()
        flow.setSpacing(10)
        labels = {"tdx": ("TDX 本地行情", "主源 · 前复权 + 真实成交额"), "eastmoney": ("东方财富", "一级备源"), "tencent": ("腾讯财经", "二级备源 · 代理成交额")}
        for idx, name in enumerate(route):
            node = QFrame()
            node.setObjectName("accentCard" if idx == 0 and online else "subCard")
            nl = QHBoxLayout(node)
            nl.setContentsMargins(14, 12, 14, 12)
            nl.setSpacing(10)
            nl.addWidget(StatusDot(DN if (idx == 0 and online) else (AMBER if idx > 0 else WARN), size=8, glow=(idx == 0)))
            col = QVBoxLayout()
            col.setSpacing(2)
            title, desc = labels.get(name, (name.upper(), "备选数据源"))
            t1 = QLabel(title)
            t1.setStyleSheet(f"color:{T1}; font-weight:600; font-size:13px;")
            t2 = QLabel(desc)
            t2.setStyleSheet(f"color:{T3}; font-size:11px;")
            col.addWidget(t1)
            col.addWidget(t2)
            nl.addLayout(col, 1)
            nl.addWidget(Tag("主源" if idx == 0 else f"备源 {idx}", "dn" if (idx == 0 and online) else "mut"))
            flow.addWidget(node, 1)
            if idx < len(route) - 1:
                arr = QLabel("→")
                arr.setStyleSheet(f"color:{T3}; font-size:16px; font-weight:600;")
                flow.addWidget(arr)
        route_card.body.addLayout(flow)
        self.body.addWidget(route_card)

        # Structured 2-column detail card
        detail_card = SectionCard("实时探针详情", str(tdx.get("url") or ""))
        grid = QGridLayout()
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(0)
        details = [
            ("Endpoint", tdx.get("url")),
            ("样本代码", sample.get("code")),
            ("现价", fmt_num(sample.get("price"), "{:,.3f}")),
            ("今开", fmt_num(sample.get("open"), "{:,.3f}")),
            ("最高", fmt_num(sample.get("high"), "{:,.3f}")),
            ("最低", fmt_num(sample.get("low"), "{:,.3f}")),
            ("昨收", fmt_num(sample.get("prev_close"), "{:,.3f}")),
            ("成交额 (元)", fmt_num(sample.get("amount"), "{:,.0f}")),
            ("成交量 (手)", fmt_num(sample.get("volume"), "{:,.0f}")),
            ("成交额口径", "TDX reported"),
            ("复权方式", "gbbq affine / qfq"),
            ("错误信息", tdx.get("error") or "无"),
        ]
        half = (len(details) + 1) // 2
        for idx, (key, value) in enumerate(details):
            col_pair = 0 if idx < half else 1
            row = idx if idx < half else idx - half
            cell = QFrame()
            cell.setStyleSheet(f"border-bottom:1px solid {LINE};")
            cl = QHBoxLayout(cell)
            cl.setContentsMargins(0, 9, 0, 9)
            kl = QLabel(key)
            kl.setStyleSheet(f"color:{T3}; font-size:12px;")
            vl = QLabel("—" if value in (None, "") else str(value))
            vl.setStyleSheet(f"color:{T1}; font-family:{FONT_MONO}; font-size:12px;")
            cl.addWidget(kl)
            cl.addStretch(1)
            cl.addWidget(vl)
            grid.addWidget(cell, row, col_pair)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        detail_card.body.addLayout(grid)
        self.body.addWidget(detail_card)
        self.body.addStretch(1)
