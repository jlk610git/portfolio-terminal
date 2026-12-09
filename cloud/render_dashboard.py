#!/usr/bin/env python3
"""
Master Portfolio Terminal — Bloomberg-Style Dark Mode HTML Renderer
Zero emojis. Zero external CDN dependencies (100% offline-safe).
Includes:
  - Segmented Portfolio Switcher (MY PORTFOLIO | MOM PORTFOLIO)
  - Pure SVG Portfolio Composition Donut + Top-8 Concentration Bar Charts
  - Compact Bento Grid (no sprawling full-width prose)
  - Full Interactive Investment Thesis Book (inline editable + Export JSON)
"""

import html
import json
import os
import math
from collections import defaultdict
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DASHBOARD_PATH = BASE_DIR / "dashboard.html"
SPREADSHEET_ID = os.environ.get("PORTFOLIO_SHEET_ID", "")
CASH_BALANCE = float(json.loads((DATA_DIR / "portfolio_universe.json").read_text()).get("primary_cash_value", 0.0)) if (DATA_DIR / "portfolio_universe.json").exists() else 0.0

PALETTE = ["#ff9900", "#38bdf8", "#22c55e", "#a855f7", "#f43f5e", "#eab308", "#14b8a6", "#64748b"]


def fmt_usd(v, signed=False):
    if signed:
        return f"+${v:,.2f}" if v >= 0 else f"-${abs(v):,.2f}"
    return f"${v:,.2f}"


def fmt_usd_compact(v):
    av = abs(v)
    sign = "-" if v < 0 else ""
    if av >= 1_000_000:
        return f"{sign}${av/1_000_000:.2f}M"
    if av >= 1_000:
        return f"{sign}${av/1_000:.1f}K"
    return f"{sign}${av:.0f}"


def fmt_pct(v, signed=True):
    if abs(v) < 0.005:
        v = 0.0
    if signed:
        return f"+{v:.2f}%" if v >= 0 else f"{v:.2f}%"
    return f"{v:.2f}%"


def build_donut_svg(slices, center_label, center_value):
    """Build a crisp pure-SVG donut chart + legend HTML."""
    total = sum(v for _, v in slices) or 1.0
    cx, cy, r, sw = 92, 92, 68, 22
    circ = 2 * math.pi * r
    offset = 0.0
    circles = []
    legend = []
    for idx, (label, val) in enumerate(slices):
        pct = val / total * 100.0
        color = PALETTE[idx % len(PALETTE)]
        dash = (val / total) * circ
        circles.append(
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{color}" '
            f'stroke-width="{sw}" stroke-dasharray="{dash:.2f} {circ - dash:.2f}" '
            f'stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 {cx} {cy})" />'
        )
        offset += dash
        legend.append(
            f'<div class="leg-row">'
            f'<span class="leg-dot" style="background:{color}"></span>'
            f'<span class="leg-name">{html.escape(label)}</span>'
            f'<span class="leg-val mono">{fmt_usd_compact(val)}</span>'
            f'<span class="leg-pct mono">{pct:.1f}%</span>'
            f'</div>'
        )
    svg = (
        f'<svg viewBox="0 0 184 184" class="donut-svg">'
        f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#161d2b" stroke-width="{sw}" />'
        + "".join(circles)
        + f'<text x="{cx}" y="{cy-5}" text-anchor="middle" fill="#7c8aa5" font-size="9" font-family="monospace" letter-spacing="1">{html.escape(center_label)}</text>'
        + f'<text x="{cx}" y="{cy+13}" text-anchor="middle" fill="#e8eef8" font-size="14" font-weight="700" font-family="monospace">{html.escape(center_value)}</text>'
        + "</svg>"
    )
    return f'<div class="donut-wrap">{svg}<div class="leg-list">{"".join(legend)}</div></div>'


def build_top_bars(items, total_val):
    """Build compact horizontal concentration bar chart for top 8 positions."""
    top = sorted(items, key=lambda x: -x["val"])[:8]
    max_pct = max((x["val"] / total_val * 100.0 for x in top), default=1.0) or 1.0
    rows = []
    for x in top:
        pct = x["val"] / total_val * 100.0
        w = min(100.0, pct / max_pct * 100.0)
        rows.append(
            f'<div class="bar-row">'
            f'<span class="bar-tkr mono">{html.escape(x["ticker"])}</span>'
            f'<div class="bar-track"><div class="bar-fill" style="width:{w:.1f}%"></div></div>'
            f'<span class="bar-pct mono">{pct:.1f}%</span>'
            f'<span class="bar-usd mono">{fmt_usd_compact(x["val"])}</span>'
            f'</div>'
        )
    return f'<div class="bar-list">{"".join(rows)}</div>'


def render_thesis_cards(tickers_with_meta, theses_book, scope_id):
    cards = []
    for meta in tickers_with_meta:
        tkr = meta["ticker"]
        if meta.get("is_etf") or tkr in ("CASH", "SWVXX", "SCHD", "XBI", "GLD", "BITX"):
            continue
        th = theses_book.get(tkr)
        if not th:
            continue
        wt = meta.get("weight_pct", 0.0)
        conv = th.get("conviction", meta.get("tier", "ACTIVE"))
        cards.append(
            f'<div class="th-card" id="th-{scope_id}-{html.escape(tkr)}" data-ticker="{html.escape(tkr)}">'
            f'<div class="th-head">'
            f'<div><span class="th-tkr mono">{html.escape(tkr)}</span> <span class="th-name">{html.escape(meta.get("name","")[:28])}</span></div>'
            f'<div class="th-meta"><span class="tag amber">{html.escape(conv)}</span> <span class="mono muted">{wt:.2f}%</span> <button class="btn-xs" onclick="editThesis(\'{html.escape(tkr)}\')">EDIT</button></div>'
            f'</div>'
            f'<div class="th-body">'
            f'<div class="th-row"><span class="th-lbl">THESIS</span><span class="th-txt" data-field="thesis">{html.escape(th.get("thesis",""))}</span></div>'
            f'<div class="th-row"><span class="th-lbl">KPIS</span><span class="th-txt muted" data-field="kpis">{html.escape(th.get("kpis",""))}</span></div>'
            f'<div class="th-row"><span class="th-lbl kill">KILL</span><span class="th-txt" data-field="kill_criteria">{html.escape(th.get("kill_criteria",""))}</span></div>'
            f'</div></div>'
        )
    return "".join(cards)


def render_dashboard_html(payload):
    universe = json.loads((DATA_DIR / "portfolio_universe.json").read_text(encoding="utf-8"))
    theses_book_path = DATA_DIR / "theses_book.json"
    theses_book = json.loads(theses_book_path.read_text(encoding="utf-8")) if theses_book_path.exists() else {}
    brief_path = DATA_DIR / "latest_brief.json"
    ai_brief = json.loads(brief_path.read_text(encoding="utf-8")) if brief_path.exists() else {}

    # === 1. MY PORTFOLIO DATA ===
    p = payload["primary_portfolio"]
    s = p.get("market_summary", {})
    my_holdings = sorted(p.get("holdings", []), key=lambda x: -x.get("live_value", 0))
    my_total = s.get("total_value", p.get("total_value", 0.0))
    day_pnl = s.get("day_pnl_dollar", 0.0)
    day_pct = s.get("day_pnl_pct", 0.0)
    spy_pct = s.get("spy_day_pct", 0.0)
    alpha = s.get("alpha_vs_spy_pct", 0.0)
    unreal = s.get("total_unrealized_pnl", 0.0)
    my_filings = p.get("filings", [])
    my_mat_filings = [f for f in my_filings if f["form_type"] not in ("4", "4/A", "3")]
    my_form4 = [f for f in my_filings if f["form_type"] in ("4", "4/A", "3")]

    # Composition by Strategy for My Portfolio
    my_strat_totals = defaultdict(float)
    for h in my_holdings:
        lbl = h.get("strategy") or h.get("asset_class") or "Other"
        if lbl == "Liquid Alternatives":
            continue  # Skip $10 BITX 0.0% dust sliver
        my_strat_totals[lbl] += h.get("live_value", 0.0)
    my_strat_totals["Cash & MMF"] = CASH_BALANCE
    my_slices = sorted(my_strat_totals.items(), key=lambda kv: -kv[1])
    my_donut = build_donut_svg(my_slices, "TOTAL NAV", fmt_usd_compact(my_total))
    my_bars = build_top_bars(
        [{"ticker": h["ticker"], "val": h.get("live_value", 0)} for h in my_holdings] + [{"ticker": "CASH", "val": CASH_BALANCE}],
        my_total,
    )

    # Top Gainers / Losers
    def mover_strip(items):
        out = []
        for x in items[:4]:
            cls = "pos" if x["day_pnl"] >= 0 else "neg"
            out.append(
                f'<div class="m-chip"><span class="mono bold">{html.escape(x["ticker"])}</span>'
                f'<span class="mono {cls}">{fmt_usd(x["day_pnl"], True)} ({fmt_pct(x["day_chg_pct"])})</span></div>'
            )
        return "".join(out)

    # Brief / Alerts
    red_alerts = ai_brief.get("red_alerts", [])
    tldr = ai_brief.get("tldr", [])
    catalysts = ai_brief.get("catalysts", [])

    brief_status = (
        f'<div class="status-bar red">TIER 1 RED ALERT ({len(red_alerts)}) — IMMEDIATE THESIS REVIEW REQUIRED</div>'
        if red_alerts
        else '<div class="status-bar ok">ALL CORE &amp; SATELLITE THESES INTACT — 0 TIER 1 RED ALERTS</div>'
    )
    tldr_li = "".join(f"<li>{html.escape(b)}</li>" for b in tldr)
    cat_li = "".join(f"<li>{html.escape(c)}</li>" for c in catalysts)

    # Filings table (My Portfolio)
    my_filing_rows = ""
    for f in my_mat_filings:
        items_txt = ", ".join(f.get("edgar_item_descriptions") or []) or f["form_type"]
        link = f.get("edgar_url") or "#"
        my_filing_rows += (
            f'<tr><td class="mono muted">{html.escape(f["filing_date"])}</td>'
            f'<td class="mono bold">{html.escape(f["ticker"])} <span class="muted">{f["weight_pct"]:.1f}%</span></td>'
            f'<td><span class="tag amber">{html.escape(f["form_type"])}</span></td>'
            f'<td class="trunc" title="{html.escape(items_txt)}">{html.escape(items_txt)}</td>'
            f'<td class="num"><a href="{html.escape(link)}" target="_blank">EDGAR</a></td></tr>'
        )
    if not my_filing_rows:
        my_filing_rows = '<tr><td colspan="5" class="muted">No material 8-K / 10-Q / 10-K / 13D filings in lookback window.</td></tr>'

    # News feed (compact 1-line items)
    news_rows = []
    for tkr, items in p.get("news_headlines", {}).items():
        for it in items[:2]:
            news_rows.append(
                f'<div class="news-line"><span class="tag mono">{html.escape(tkr)}</span>'
                f'<a class="trunc" href="{html.escape(it["link"])}" target="_blank" title="{html.escape(it["title"])}">{html.escape(it["title"])}</a></div>'
            )
    news_html = "".join(news_rows[:14]) or '<div class="muted small">No recent headlines.</div>'

    # Holdings table (My Portfolio)
    my_h_rows = ""
    for h in my_holdings:
        d_cls = "pos" if h.get("day_chg_pct", 0) >= 0 else "neg"
        u_cls = "pos" if h.get("unrealized_pnl", 0) >= 0 else "neg"
        tkr = h["ticker"]
        has_th = tkr in theses_book
        click_attr = f'onclick="jumpThesis(\'my\', \'{html.escape(tkr)}\')" class="clickable"' if has_th else ""
        my_h_rows += (
            f'<tr data-tier="{html.escape(h["tier"])}" data-tkr="{html.escape(tkr)}" {click_attr}>'
            f'<td class="mono bold amber-txt" data-v="{html.escape(tkr)}">{html.escape(tkr)}</td>'
            f'<td class="trunc" data-v="{html.escape(h["name"])}">{html.escape(h["name"][:30])}</td>'
            f'<td data-v="{html.escape(h["tier"])}"><span class="tag">{html.escape(h["tier"].upper())}</span></td>'
            f'<td class="num mono" data-v="{h["shares"]}">{h["shares"]:,.2f}</td>'
            f'<td class="num mono" data-v="{h.get("live_price", 0)}">{fmt_usd(h.get("live_price", 0))}</td>'
            f'<td class="num mono {d_cls}" data-v="{h.get("day_chg_pct", 0)}">{fmt_pct(h.get("day_chg_pct", 0))}</td>'
            f'<td class="num mono {d_cls}" data-v="{h.get("day_pnl", 0)}">{fmt_usd(h.get("day_pnl", 0), True)}</td>'
            f'<td class="num mono bold" data-v="{h.get("live_value", 0)}">{fmt_usd(h.get("live_value", 0))}</td>'
            f'<td class="num mono" data-v="{h.get("live_weight_pct", 0)}">{h.get("live_weight_pct", 0):.2f}%</td>'
            f'<td class="num mono {u_cls}" data-v="{h.get("unrealized_pnl", 0)}">{fmt_usd(h.get("unrealized_pnl", 0), True)} ({fmt_pct(h.get("unrealized_pct", 0))})</td>'
            f'</tr>'
        )
    my_h_rows += (
        f'<tr data-tier="Cash" data-tkr="CASH">'
        f'<td class="mono bold" data-v="CASH">CASH</td><td class="trunc" data-v="VMFXX + Sweeps + USD">VMFXX + Sweeps + USD</td>'
        f'<td data-v="Cash"><span class="tag">CASH</span></td><td class="num mono" data-v="{CASH_BALANCE}">{CASH_BALANCE:,.2f}</td>'
        f'<td class="num mono" data-v="1">$1.00</td><td class="num mono muted" data-v="0">0.00%</td><td class="num mono muted" data-v="0">$0.00</td>'
        f'<td class="num mono bold" data-v="{CASH_BALANCE}">{fmt_usd(CASH_BALANCE)}</td>'
        f'<td class="num mono" data-v="{CASH_BALANCE/my_total*100 if my_total else 0:.4f}">{CASH_BALANCE/my_total*100 if my_total else 0:.2f}%</td>'
        f'<td class="num mono muted" data-v="0">$0.00 (0.00%)</td></tr>'
    )

    my_thesis_cards = render_thesis_cards(
        [{"ticker": h["ticker"], "name": h["name"], "tier": h["tier"], "weight_pct": h.get("live_weight_pct", 0), "is_etf": h.get("is_etf")} for h in my_holdings],
        theses_book,
        "my",
    )

    # === 2. MOM PORTFOLIO DATA (LIVE QUOTES) ===
    mom_full = universe.get("mom_full_portfolio", {})
    mom_ex = payload.get("mom_exception_only", {})
    mom_holdings = mom_ex.get("holdings") or mom_full.get("holdings", [])
    mom_ms = mom_ex.get("market_summary", {})
    mom_total = mom_ms.get("total_value", mom_full.get("total_value", 0.0))
    mom_unreal = mom_ms.get("total_unrealized_pnl", sum(h.get("unrealized_pnl", 0.0) for h in mom_holdings))
    mom_cost = mom_ms.get("total_cost_basis", sum(h.get("cost_basis", 0.0) for h in mom_holdings))
    mom_day_pnl = mom_ms.get("day_pnl_dollar", 0.0)
    mom_day_pct = mom_ms.get("day_pnl_pct", 0.0)
    mom_alpha = mom_ms.get("alpha_vs_spy_pct", 0.0)
    mom_filings = mom_ex.get("material_filings", [])

    mom_buckets = defaultdict(float)
    for h in mom_holdings:
        mom_buckets[h.get("bucket", "Other")] += h.get("live_value", h.get("market_value", 0.0))
    mom_slices = sorted(mom_buckets.items(), key=lambda kv: -kv[1])
    mom_donut = build_donut_svg(mom_slices, "MOM NAV", fmt_usd_compact(mom_total))
    mom_bars = build_top_bars(
        [{"ticker": h["ticker"], "val": h.get("live_value", h.get("market_value", 0))} for h in mom_holdings],
        mom_total,
    )

    mom_filing_rows = ""
    for f in mom_filings:
        items_txt = ", ".join(f.get("edgar_item_descriptions") or []) or f["form_type"]
        link = f.get("edgar_url") or "#"
        mom_filing_rows += (
            f'<tr><td class="mono muted">{html.escape(f["filing_date"])}</td>'
            f'<td class="mono bold">{html.escape(f["ticker"])} <span class="muted">{f["weight_pct"]:.1f}%</span></td>'
            f'<td><span class="tag amber">{html.escape(f["form_type"])}</span></td>'
            f'<td class="trunc" title="{html.escape(items_txt)}">{html.escape(items_txt)}</td>'
            f'<td class="num"><a href="{html.escape(link)}" target="_blank">EDGAR</a></td></tr>'
        )
    if not mom_filing_rows:
        mom_filing_rows = '<tr><td colspan="5" class="muted">No material filings on Mom\'s 20 non-overlapping stocks.</td></tr>'

    mom_h_rows = ""
    for h in mom_holdings:
        d_pct = h.get("day_chg_pct", 0.0)
        d_pnl = h.get("day_pnl", 0.0)
        d_cls = "pos" if d_pct >= 0 else "neg"
        u_cls = "pos" if h.get("unrealized_pnl", 0) >= 0 else "neg"
        px = h.get("live_price", h.get("price", 0.0))
        val = h.get("live_value", h.get("market_value", 0.0))
        wt = h.get("live_weight_pct", h.get("weight_pct", 0.0))
        tkr = h["ticker"]
        mom_h_rows += (
            f'<tr data-bucket="{html.escape(h["bucket"])}" data-tkr="{html.escape(tkr)}">'
            f'<td class="mono bold amber-txt" data-v="{html.escape(tkr)}">{html.escape(tkr)}</td>'
            f'<td class="trunc" data-v="{html.escape(h["name"])}">{html.escape(h["name"][:30])}</td>'
            f'<td data-v="{html.escape(h["bucket"])}"><span class="tag">{html.escape(h["bucket"].upper())}</span></td>'
            f'<td class="num mono" data-v="{h["shares"]}">{h["shares"]:,.2f}</td>'
            f'<td class="num mono" data-v="{px}">{fmt_usd(px)}</td>'
            f'<td class="num mono {d_cls}" data-v="{d_pct}">{fmt_pct(d_pct)}</td>'
            f'<td class="num mono {d_cls}" data-v="{d_pnl}">{fmt_usd(d_pnl, True)}</td>'
            f'<td class="num mono bold" data-v="{val}">{fmt_usd(val)}</td>'
            f'<td class="num mono" data-v="{wt}">{wt:.2f}%</td>'
            f'<td class="num mono {u_cls}" data-v="{h.get("unrealized_pnl", 0)}">{fmt_usd(h.get("unrealized_pnl", 0), True)} ({fmt_pct(h.get("unrealized_pct", 0))})</td>'
            f'</tr>'
        )

    mom_thesis_cards = render_thesis_cards(
        [{"ticker": h["ticker"], "name": h["name"], "tier": h["bucket"], "weight_pct": h.get("weight_pct", 0), "is_etf": h.get("asset_type") != "Equity"} for h in mom_holdings],
        theses_book,
        "mom",
    )

    theses_json_js = json.dumps(theses_book).replace("</", "<\\/")

    html_out = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>PORTFOLIO TERMINAL</title>
<style>
  :root {{
    --bg: #05070a; --panel: #0c1017; --panel2: #111722; --border: #1c2432;
    --text: #e4eaf4; --muted: #7c8aa5; --amber: #ff9900; --blue: #38bdf8;
    --pos: #00c853; --neg: #ff3d57;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--text); font-family:-apple-system,BlinkMacSystemFont,'Inter','Segoe UI',sans-serif; font-size:12.5px; line-height:1.4; }}
  .mono {{ font-family:'SF Mono','JetBrains Mono','Menlo','Consolas',monospace; font-variant-numeric:tabular-nums; }}
  .bold {{ font-weight:700; }}
  .pos {{ color:var(--pos); }} .neg {{ color:var(--neg); }} .muted {{ color:var(--muted); }} .amber-txt {{ color:var(--amber); }}
  a {{ color:var(--blue); text-decoration:none; }} a:hover {{ text-decoration:underline; }}

  /* Top Bloomberg Command Bar */
  .topbar {{ position:sticky; top:0; z-index:50; background:#070a10; border-bottom:1px solid var(--border); padding:10px 20px; display:flex; justify-content:space-between; align-items:center; gap:14px; flex-wrap:wrap; }}
  .brand {{ display:flex; align-items:center; gap:10px; }}
  .brand-mark {{ background:var(--amber); color:#05070a; font-weight:800; font-size:11px; padding:3px 7px; letter-spacing:0.8px; }}
  .brand-title {{ font-weight:700; letter-spacing:0.8px; font-size:13px; color:#fff; }}
  .switcher {{ display:inline-flex; background:var(--panel); border:1px solid var(--border); padding:2px; }}
  .sw-btn {{ background:transparent; border:0; color:var(--muted); padding:6px 14px; font-size:11.5px; font-weight:700; letter-spacing:0.6px; cursor:pointer; transition:0.15s; }}
  .sw-btn.active {{ background:var(--amber); color:#05070a; }}
  .top-meta {{ display:flex; align-items:center; gap:14px; font-size:11px; color:var(--muted); }}
  .live-dot {{ display:inline-block; width:7px; height:7px; border-radius:50%; background:var(--pos); margin-right:5px; }}

  .wrap {{ max-width:1420px; margin:0 auto; padding:16px 20px 40px; }}
  .view {{ display:none; }} .view.active {{ display:block; }}

  /* KPI Strip */
  .kpis {{ display:grid; grid-template-columns:repeat(4,1fr); gap:10px; margin-bottom:12px; }}
  @media (max-width:900px) {{ .kpis {{ grid-template-columns:repeat(2,1fr); }} }}
  .kpi {{ background:var(--panel); border:1px solid var(--border); padding:12px 14px; }}
  .kpi-lbl {{ font-size:10px; font-weight:700; color:var(--muted); letter-spacing:0.9px; text-transform:uppercase; }}
  .kpi-val {{ font-size:21px; font-weight:700; margin-top:4px; letter-spacing:-0.3px; }}
  .kpi-sub {{ font-size:11px; color:var(--muted); margin-top:3px; }}

  /* Bento Grids */
  .grid-2 {{ display:grid; grid-template-columns:1fr 1.15fr; gap:12px; margin-bottom:12px; }}
  .grid-2-eq {{ display:grid; grid-template-columns:1.15fr 1fr; gap:12px; margin-bottom:12px; }}
  @media (max-width:1000px) {{ .grid-2, .grid-2-eq {{ grid-template-columns:1fr; }} }}

  .panel {{ background:var(--panel); border:1px solid var(--border); padding:14px 16px; margin-bottom:12px; }}
  .grid-2 .panel, .grid-2-eq .panel {{ margin-bottom:0; }}
  .p-head {{ display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid var(--border); padding-bottom:8px; margin-bottom:12px; gap:10px; flex-wrap:wrap; }}
  .p-title {{ font-size:11px; font-weight:800; color:var(--amber); letter-spacing:1px; text-transform:uppercase; }}
  .p-sub {{ font-size:11px; color:var(--muted); }}

  /* Charts — stacked vertically inside card so legend never truncates and zero empty space */
  .comp-grid {{ display:flex; flex-direction:column; gap:16px; }}
  .donut-wrap {{ display:flex; align-items:center; gap:20px; }}
  .donut-svg {{ width:146px; height:146px; flex-shrink:0; }}
  .leg-list {{ flex:1; min-width:0; display:flex; flex-direction:column; gap:6px; }}
  .leg-row {{ display:grid; grid-template-columns:8px 1fr 64px 44px; gap:10px; align-items:center; font-size:12px; }}
  .leg-dot {{ width:8px; height:8px; display:inline-block; }}
  .leg-name {{ color:var(--text); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
  .leg-val {{ color:var(--muted); text-align:right; }} .leg-pct {{ font-weight:700; text-align:right; }}

  .bar-list {{ display:flex; flex-direction:column; gap:6px; }}
  .bar-row {{ display:grid; grid-template-columns:52px 1fr 44px 58px; gap:8px; align-items:center; font-size:12px; }}
  .bar-tkr {{ font-weight:700; color:var(--amber); }}
  .bar-track {{ height:8px; background:#161d2b; overflow:hidden; }}
  .bar-fill {{ height:100%; background:linear-gradient(90deg, #ff9900, #ffb84d); }}
  .bar-pct {{ text-align:right; }} .bar-usd {{ text-align:right; color:var(--muted); }}

  /* Brief & Movers */
  .status-bar {{ padding:7px 10px; font-size:11px; font-weight:700; letter-spacing:0.6px; margin-bottom:10px; border-left:3px solid; }}
  .status-bar.ok {{ background:rgba(0,200,83,0.08); border-color:var(--pos); color:#69f0ae; }}
  .status-bar.red {{ background:rgba(255,61,87,0.12); border-color:var(--neg); color:#ff8a9b; }}
  .brief-ul {{ margin:0 0 10px 0; padding-left:16px; color:#d2dceb; font-size:12px; }}
  .brief-ul li {{ margin-bottom:5px; }}
  .sub-lbl {{ font-size:10px; font-weight:700; color:var(--muted); letter-spacing:0.8px; text-transform:uppercase; margin:10px 0 6px; }}
  .mover-grid {{ display:grid; grid-template-columns:1fr 1fr; gap:8px; }}
  .m-chip {{ display:flex; justify-content:space-between; background:var(--panel2); border:1px solid var(--border); padding:5px 8px; font-size:11.5px; }}

  /* Tables */
  table {{ width:100%; border-collapse:collapse; font-size:12px; table-layout:fixed; }}
  th, td {{ padding:7px 8px; border-bottom:1px solid #151c28; text-align:left; }}
  th {{ color:var(--muted); font-size:10px; font-weight:700; text-transform:uppercase; letter-spacing:0.6px; background:#090d14; }}
  th.sortable {{ cursor:pointer; user-select:none; }}
  th.sortable:hover {{ color:var(--amber); }}
  th.sortable.asc::after {{ content:' ▲'; color:var(--amber); font-size:9px; }}
  th.sortable.desc::after {{ content:' ▼'; color:var(--amber); font-size:9px; }}
  td.num, th.num {{ text-align:right; }}
  tr.clickable:hover {{ background:#131b29; cursor:pointer; }}
  .trunc {{ white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
  .tag {{ display:inline-block; font-size:10px; font-weight:700; padding:1px 6px; background:#182132; color:#b8c7df; letter-spacing:0.4px; }}
  .tag.amber {{ background:rgba(255,153,0,0.16); color:var(--amber); }}

  /* News */
  .news-box {{ display:flex; flex-direction:column; gap:6px; max-height:260px; overflow-y:auto; }}
  .news-line {{ display:grid; grid-template-columns:52px 1fr; gap:8px; align-items:center; padding:4px 0; border-bottom:1px solid #131a26; font-size:12px; }}

  /* Controls */
  .ctrl-row {{ display:flex; gap:6px; align-items:center; flex-wrap:wrap; }}
  .f-btn {{ background:var(--panel2); border:1px solid var(--border); color:var(--muted); padding:4px 9px; font-size:10.5px; font-weight:700; letter-spacing:0.5px; cursor:pointer; }}
  .f-btn.active {{ border-color:var(--amber); color:var(--amber); }}
  .search-in {{ background:#070a10; border:1px solid var(--border); color:var(--text); padding:4px 8px; font-size:11.5px; width:130px; outline:none; }}
  .search-in:focus {{ border-color:var(--amber); }}
  .btn-xs {{ background:transparent; border:1px solid var(--border); color:var(--muted); font-size:10px; font-weight:700; padding:2px 6px; cursor:pointer; letter-spacing:0.5px; }}
  .btn-xs:hover {{ border-color:var(--amber); color:var(--amber); }}

  /* Thesis Book Grid (2 columns — no sprawling text) */
  .th-grid {{ display:grid; grid-template-columns:repeat(2,1fr); gap:10px; }}
  @media (max-width:950px) {{ .th-grid {{ grid-template-columns:1fr; }} }}
  .th-card {{ background:var(--panel2); border:1px solid var(--border); padding:11px 13px; }}
  .th-card.flash {{ border-color:var(--amber); box-shadow:0 0 0 1px var(--amber); }}
  .th-head {{ display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid var(--border); padding-bottom:6px; margin-bottom:8px; gap:8px; }}
  .th-tkr {{ font-size:13px; font-weight:800; color:var(--amber); margin-right:6px; }}
  .th-name {{ font-size:11px; color:var(--muted); }}
  .th-meta {{ display:flex; align-items:center; gap:6px; flex-shrink:0; }}
  .th-row {{ display:grid; grid-template-columns:52px 1fr; gap:8px; margin-bottom:5px; font-size:11.8px; }}
  .th-lbl {{ font-size:9.5px; font-weight:800; color:var(--muted); letter-spacing:0.6px; padding-top:2px; }}
  .th-lbl.kill {{ color:var(--neg); }}
  .th-txt {{ color:#dce5f2; }}

  /* Modal for Editing Thesis */
  .modal-bg {{ display:none; position:fixed; inset:0; background:rgba(0,0,0,0.75); z-index:100; align-items:center; justify-content:center; }}
  .modal-bg.open {{ display:flex; }}
  .modal {{ background:var(--panel); border:1px solid var(--amber); width:min(560px, 92vw); padding:18px; }}
  .modal label {{ display:block; font-size:10px; font-weight:700; color:var(--amber); letter-spacing:0.8px; margin:10px 0 4px; }}
  .modal textarea {{ width:100%; background:#070a10; border:1px solid var(--border); color:var(--text); padding:8px; font-family:inherit; font-size:12px; min-height:64px; }}
  .modal-actions {{ display:flex; justify-content:flex-end; gap:8px; margin-top:14px; }}
  .btn-primary {{ background:var(--amber); color:#05070a; border:0; padding:6px 14px; font-weight:800; font-size:11px; cursor:pointer; letter-spacing:0.5px; }}
</style>
</head>
<body>

<div class="topbar">
  <div class="brand">
    <span class="brand-mark mono">TERMINAL</span>
    <span class="brand-title mono">MASTER PORTFOLIO MONITOR</span>
  </div>
  <div class="switcher">
    <button id="btn-my" class="sw-btn mono active" onclick="switchView('my')">MY PORTFOLIO</button>
    <button id="btn-mom" class="sw-btn mono" onclick="switchView('mom')">MOM PORTFOLIO</button>
  </div>
  <div class="top-meta mono">
    <span><span class="live-dot"></span>SYNCED {html.escape(payload.get("generated_at_local", ""))}</span>
    <a href="https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}/edit" target="_blank">SHEET</a>
  </div>
</div>

<div class="wrap">

  <!-- ==================== VIEW 1: MY PORTFOLIO ==================== -->
  <div id="view-my" class="view active">
    <div class="kpis">
      <div class="kpi">
        <div class="kpi-lbl">TOTAL PORTFOLIO NAV</div>
        <div class="kpi-val mono">{fmt_usd(my_total)}</div>
        <div class="kpi-sub mono">CASH &amp; MMF: {fmt_usd_compact(CASH_BALANCE)} ({CASH_BALANCE/my_total*100 if my_total else 0:.1f}%)</div>
      </div>
      <div class="kpi">
        <div class="kpi-lbl">SESSION P&amp;L VS SPY</div>
        <div class="kpi-val mono {'pos' if day_pnl>=0 else 'neg'}">{fmt_usd(day_pnl, True)}</div>
        <div class="kpi-sub mono {'pos' if day_pct>=0 else 'neg'}">{fmt_pct(day_pct)} | SPY {fmt_pct(spy_pct)} | ALPHA {fmt_pct(alpha)}</div>
      </div>
      <div class="kpi">
        <div class="kpi-lbl">TOTAL UNREALIZED G/L</div>
        <div class="kpi-val mono {'pos' if unreal>=0 else 'neg'}">{fmt_usd(unreal, True)}</div>
        <div class="kpi-sub mono">COST BASIS: {fmt_usd_compact(s.get("total_cost_basis", 0))}</div>
      </div>
      <div class="kpi">
        <div class="kpi-lbl">ACTIVE SIGNALS</div>
        <div class="kpi-val mono">{len(red_alerts)} RED / {len(my_mat_filings)} FILINGS</div>
        <div class="kpi-sub mono">FORM 4 SUPPRESSED: {len(my_form4)} | MOM ALERTS: {len(mom_filings)}</div>
      </div>
    </div>

    <div class="grid-2">
      <div class="panel">
        <div class="p-head"><span class="p-title">PORTFOLIO COMPOSITION</span><span class="p-sub mono">STRATEGY &amp; TOP-8 WEIGHTS</span></div>
        <div class="comp-grid">
          {my_donut}
          <div>
            <div class="sub-lbl" style="margin-top:0">TOP 8 POSITIONS</div>
            {my_bars}
          </div>
        </div>
      </div>

      <div class="panel">
        <div class="p-head"><span class="p-title">EXECUTIVE BRIEF &amp; SESSION MOVERS</span><span class="p-sub mono">UPDATED {html.escape(ai_brief.get("updated_at",""))}</span></div>
        {brief_status}
        <ul class="brief-ul">{tldr_li}</ul>
        {f'<div class="sub-lbl">UPCOMING CATALYSTS</div><ul class="brief-ul">{cat_li}</ul>' if cat_li else ''}
        <div class="sub-lbl">SESSION TOP GAINERS / LOSERS ($)</div>
        <div class="mover-grid">
          <div>{mover_strip(s.get("top_gainers", []))}</div>
          <div>{mover_strip(s.get("top_losers", []))}</div>
        </div>
      </div>
    </div>

    <div class="grid-2-eq">
      <div class="panel">
        <div class="p-head"><span class="p-title">MATERIAL SEC EDGAR FILINGS</span><span class="p-sub mono">SINCE {html.escape(payload.get("lookback_since",""))}</span></div>
        <table>
          <colgroup><col style="width:82px"><col style="width:92px"><col style="width:54px"><col><col style="width:52px"></colgroup>
          <thead><tr><th>DATE</th><th>TICKER</th><th>FORM</th><th>ITEMS / SUMMARY</th><th class="num">LINK</th></tr></thead>
          <tbody>{my_filing_rows}</tbody>
        </table>
      </div>

      <div class="panel">
        <div class="p-head"><span class="p-title">CORE &amp; SATELLITE NEWS WIRE</span><span class="p-sub mono">LAST 48H</span></div>
        <div class="news-box">{news_html}</div>
      </div>
    </div>

    <div class="panel">
      <div class="p-head">
        <span class="p-title">HOLDINGS MATRIX (37 SECURITIES + CASH)</span>
        <div class="ctrl-row">
          <input type="text" class="search-in mono" placeholder="Filter ticker..." oninput="searchTable('myTable', this.value)" />
          <button class="f-btn active" onclick="filterMy('ALL', this)">ALL</button>
          <button class="f-btn" onclick="filterMy('Core', this)">CORE</button>
          <button class="f-btn" onclick="filterMy('Satellite', this)">SATELLITE</button>
          <button class="f-btn" onclick="filterMy('ETF', this)">ETF</button>
          <button class="f-btn" onclick="filterMy('Stub', this)">STUB</button>
        </div>
      </div>
      <table id="myTable">
        <colgroup><col style="width:68px"><col style="width:175px"><col style="width:76px"><col style="width:80px"><col style="width:82px"><col style="width:72px"><col style="width:92px"><col style="width:105px"><col style="width:64px"><col style="width:165px"></colgroup>
        <thead><tr><th class="sortable" onclick="sortTable('myTable',0,'str',this)">TICKER</th><th class="sortable" onclick="sortTable('myTable',1,'str',this)">SECURITY</th><th class="sortable" onclick="sortTable('myTable',2,'str',this)">TIER</th><th class="num sortable" onclick="sortTable('myTable',3,'num',this)">SHARES</th><th class="num sortable" onclick="sortTable('myTable',4,'num',this)">PRICE</th><th class="num sortable" onclick="sortTable('myTable',5,'num',this)">DAY %</th><th class="num sortable" onclick="sortTable('myTable',6,'num',this)">DAY P&amp;L</th><th class="num sortable desc" onclick="sortTable('myTable',7,'num',this)">MKT VAL</th><th class="num sortable" onclick="sortTable('myTable',8,'num',this)">WT %</th><th class="num sortable" onclick="sortTable('myTable',9,'num',this)">UNREALIZED G/L</th></tr></thead>
        <tbody>{my_h_rows}</tbody>
      </table>
    </div>

    <div class="panel">
      <div class="p-head">
        <span class="p-title">INVESTMENT THESIS BOOK (CLICK EDIT TO CUSTOMIZE)</span>
        <div class="ctrl-row">
          <input type="text" class="search-in mono" placeholder="Filter thesis..." oninput="filterTheses('my-th-grid', this.value)" />
          <button class="btn-xs mono" onclick="exportTheses()">EXPORT JSON</button>
        </div>
      </div>
      <div id="my-th-grid" class="th-grid">{my_thesis_cards}</div>
    </div>
  </div>

  <!-- ==================== VIEW 2: MOM PORTFOLIO ==================== -->
  <div id="view-mom" class="view">
    <div class="kpis">
      <div class="kpi">
        <div class="kpi-lbl">MOM TOTAL NAV (LIVE PRICES)</div>
        <div class="kpi-val mono">{fmt_usd(mom_total)}</div>
        <div class="kpi-sub mono">SHARES BASELINE: MAY 2026 | LIVE QUOTES</div>
      </div>
      <div class="kpi">
        <div class="kpi-lbl">SESSION P&amp;L VS SPY</div>
        <div class="kpi-val mono {'pos' if mom_day_pnl>=0 else 'neg'}">{fmt_usd(mom_day_pnl, True)}</div>
        <div class="kpi-sub mono {'pos' if mom_day_pct>=0 else 'neg'}">{fmt_pct(mom_day_pct)} | SPY {fmt_pct(spy_pct)} | ALPHA {fmt_pct(mom_alpha)}</div>
      </div>
      <div class="kpi">
        <div class="kpi-lbl">TOTAL UNREALIZED G/L</div>
        <div class="kpi-val mono {'pos' if mom_unreal>=0 else 'neg'}">{fmt_usd(mom_unreal, True)}</div>
        <div class="kpi-sub mono">COST BASIS: {fmt_usd_compact(mom_cost)}</div>
      </div>
      <div class="kpi">
        <div class="kpi-lbl">EXCEPTION-ONLY ALERTS</div>
        <div class="kpi-val mono">{len(mom_filings)} MATERIAL</div>
        <div class="kpi-sub mono">MONITORING 20 NON-OVERLAPPING STOCKS</div>
      </div>
    </div>

    <div class="grid-2">
      <div class="panel">
        <div class="p-head"><span class="p-title">MOM PORTFOLIO COMPOSITION</span><span class="p-sub mono">ASSET CLASS &amp; TOP-8 WEIGHTS</span></div>
        <div class="comp-grid">
          {mom_donut}
          <div>
            <div class="sub-lbl" style="margin-top:0">TOP 8 POSITIONS</div>
            {mom_bars}
          </div>
        </div>
      </div>

      <div class="panel">
        <div class="p-head"><span class="p-title">MOM MATERIAL SEC FILINGS (EXCEPTION-ONLY)</span><span class="p-sub mono">8-K / 10-K / 10-Q / 13D / 6-K</span></div>
        <table>
          <colgroup><col style="width:82px"><col style="width:92px"><col style="width:54px"><col><col style="width:52px"></colgroup>
          <thead><tr><th>DATE</th><th>TICKER</th><th>FORM</th><th>ITEMS / SUMMARY</th><th class="num">LINK</th></tr></thead>
          <tbody>{mom_filing_rows}</tbody>
        </table>
      </div>
    </div>

    <div class="panel">
      <div class="p-head">
        <span class="p-title">MOM CONSOLIDATED HOLDINGS (68 POSITIONS)</span>
        <div class="ctrl-row">
          <input type="text" class="search-in mono" placeholder="Filter ticker..." oninput="searchTable('momTable', this.value)" />
          <button class="f-btn active" onclick="filterMom('ALL', this)">ALL</button>
          <button class="f-btn" onclick="filterMom('US Equity', this)">US EQUITY</button>
          <button class="f-btn" onclick="filterMom('International Equity', this)">INTL</button>
          <button class="f-btn" onclick="filterMom('Fixed Income', this)">BONDS</button>
          <button class="f-btn" onclick="filterMom('Balanced / Hybrid', this)">BALANCED</button>
          <button class="f-btn" onclick="filterMom('Cash & MMF', this)">CASH</button>
        </div>
      </div>
      <table id="momTable">
        <colgroup><col style="width:68px"><col style="width:175px"><col style="width:110px"><col style="width:82px"><col style="width:80px"><col style="width:72px"><col style="width:94px"><col style="width:105px"><col style="width:62px"><col style="width:165px"></colgroup>
        <thead><tr><th class="sortable" onclick="sortTable('momTable',0,'str',this)">TICKER</th><th class="sortable" onclick="sortTable('momTable',1,'str',this)">SECURITY</th><th class="sortable" onclick="sortTable('momTable',2,'str',this)">BUCKET</th><th class="num sortable" onclick="sortTable('momTable',3,'num',this)">SHARES</th><th class="num sortable" onclick="sortTable('momTable',4,'num',this)">PRICE</th><th class="num sortable" onclick="sortTable('momTable',5,'num',this)">DAY %</th><th class="num sortable" onclick="sortTable('momTable',6,'num',this)">DAY P&amp;L</th><th class="num sortable desc" onclick="sortTable('momTable',7,'num',this)">MKT VAL</th><th class="num sortable" onclick="sortTable('momTable',8,'num',this)">WT %</th><th class="num sortable" onclick="sortTable('momTable',9,'num',this)">UNREALIZED G/L</th></tr></thead>
        <tbody>{mom_h_rows}</tbody>
      </table>
    </div>

    <div class="panel">
      <div class="p-head">
        <span class="p-title">MOM CORE LEGACY THESES</span>
        <span class="p-sub mono">OVERLAPPING STOCKS SHARED WITH MAIN BOOK</span>
      </div>
      <div id="mom-th-grid" class="th-grid">{mom_thesis_cards}</div>
    </div>
  </div>

</div>

<!-- Inline Thesis Editor Modal -->
<div id="editModal" class="modal-bg">
  <div class="modal">
    <div class="p-head"><span id="modalTitle" class="p-title">EDIT THESIS</span><button class="btn-xs" onclick="closeModal()">CLOSE</button></div>
    <label>CORE THESIS</label>
    <textarea id="edThesis"></textarea>
    <label>KEY KPIS TO WATCH</label>
    <textarea id="edKpis"></textarea>
    <label>KILL CRITERIA (WHAT CHANGES MY MIND)</label>
    <textarea id="edKill"></textarea>
    <div class="modal-actions">
      <button class="btn-xs" onclick="closeModal()">CANCEL</button>
      <button class="btn-primary mono" onclick="saveThesis()">SAVE CHANGES</button>
    </div>
  </div>
</div>

<script>
const DEFAULT_THESES = {theses_json_js};
let thesesStore = Object.assign({{}}, DEFAULT_THESES, JSON.parse(localStorage.getItem('mpm_theses_v1') || '{{}}'));
let activeEditTicker = null;

function applySavedTheses() {{
  document.querySelectorAll('.th-card').forEach(card => {{
    const t = card.dataset.ticker;
    const d = thesesStore[t];
    if (!d) return;
    card.querySelector('[data-field="thesis"]').textContent = d.thesis || '';
    card.querySelector('[data-field="kpis"]').textContent = d.kpis || '';
    card.querySelector('[data-field="kill_criteria"]').textContent = d.kill_criteria || '';
  }});
}}
applySavedTheses();

function switchView(which) {{
  document.getElementById('view-my').classList.toggle('active', which === 'my');
  document.getElementById('view-mom').classList.toggle('active', which === 'mom');
  document.getElementById('btn-my').classList.toggle('active', which === 'my');
  document.getElementById('btn-mom').classList.toggle('active', which === 'mom');
}}

function sortTable(tableId, colIdx, type, thEl) {{
  const table = document.getElementById(tableId);
  const tbody = table.querySelector('tbody');
  const rows = Array.from(tbody.querySelectorAll('tr'));
  const wasDesc = thEl.classList.contains('desc');
  const wasAsc = thEl.classList.contains('asc');
  const dir = (!wasDesc && !wasAsc) ? (type === 'num' ? -1 : 1) : (wasDesc ? 1 : -1);

  table.querySelectorAll('th.sortable').forEach(th => th.classList.remove('asc', 'desc'));
  thEl.classList.add(dir === 1 ? 'asc' : 'desc');

  rows.sort((a, b) => {{
    const av = (a.children[colIdx]?.dataset.v ?? a.children[colIdx]?.textContent ?? '').trim();
    const bv = (b.children[colIdx]?.dataset.v ?? b.children[colIdx]?.textContent ?? '').trim();
    if (type === 'num') {{
      return ((parseFloat(av) || 0) - (parseFloat(bv) || 0)) * dir;
    }}
    return av.localeCompare(bv) * dir;
  }});
  rows.forEach(r => tbody.appendChild(r));
}}

function filterMy(tier, btn) {{
  btn.parentElement.querySelectorAll('.f-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  document.querySelectorAll('#myTable tbody tr').forEach(tr => {{
    tr.style.display = (tier === 'ALL' || tr.dataset.tier === tier) ? '' : 'none';
  }});
}}

function filterMom(bucket, btn) {{
  btn.parentElement.querySelectorAll('.f-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  document.querySelectorAll('#momTable tbody tr').forEach(tr => {{
    tr.style.display = (bucket === 'ALL' || tr.dataset.bucket === bucket) ? '' : 'none';
  }});
}}

function searchTable(tableId, q) {{
  q = (q || '').trim().toUpperCase();
  document.querySelectorAll('#' + tableId + ' tbody tr').forEach(tr => {{
    tr.style.display = (!q || (tr.dataset.tkr || '').includes(q)) ? '' : 'none';
  }});
}}

function filterTheses(gridId, q) {{
  q = (q || '').trim().toUpperCase();
  document.querySelectorAll('#' + gridId + ' .th-card').forEach(c => {{
    c.style.display = (!q || (c.dataset.ticker || '').includes(q)) ? '' : 'none';
  }});
}}

function jumpThesis(scope, tkr) {{
  const el = document.getElementById('th-' + scope + '-' + tkr);
  if (!el) return;
  el.scrollIntoView({{ behavior: 'smooth', block: 'center' }});
  el.classList.add('flash');
  setTimeout(() => el.classList.remove('flash'), 1600);
}}

function editThesis(tkr) {{
  activeEditTicker = tkr;
  const d = thesesStore[tkr] || {{ thesis: '', kpis: '', kill_criteria: '' }};
  document.getElementById('modalTitle').textContent = 'EDIT THESIS // ' + tkr;
  document.getElementById('edThesis').value = d.thesis || '';
  document.getElementById('edKpis').value = d.kpis || '';
  document.getElementById('edKill').value = d.kill_criteria || '';
  document.getElementById('editModal').classList.add('open');
}}

function closeModal() {{
  document.getElementById('editModal').classList.remove('open');
}}

function saveThesis() {{
  if (!activeEditTicker) return;
  thesesStore[activeEditTicker] = Object.assign({{}}, thesesStore[activeEditTicker] || {{}}, {{
    thesis: document.getElementById('edThesis').value.trim(),
    kpis: document.getElementById('edKpis').value.trim(),
    kill_criteria: document.getElementById('edKill').value.trim(),
  }});
  localStorage.setItem('mpm_theses_v1', JSON.stringify(thesesStore));
  applySavedTheses();
  closeModal();
}}

function exportTheses() {{
  const blob = new Blob([JSON.stringify(thesesStore, null, 2)], {{ type: 'application/json' }});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'theses_book.json';
  a.click();
}}
</script>
</body>
</html>"""

    DASHBOARD_PATH.write_text(html_out, encoding="utf-8")
    return DASHBOARD_PATH


if __name__ == "__main__":
    payload = json.loads((DATA_DIR / "daily_events.json").read_text(encoding="utf-8"))
    out = render_dashboard_html(payload)
    print(f"[bloomberg-dashboard] Rendered {out} ({out.stat().st_size:,} bytes)")
