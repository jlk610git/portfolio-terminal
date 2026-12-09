#!/usr/bin/env python3
"""
Master Portfolio Manager — Deterministic Collector & HTML Dashboard Generator (v3)

Runs natively on macOS (e.g., via launchd at 7:55 PM ET Mon-Fri) with full network access:
  1. Live daily quotes, Day P&L ($ and %), and SPY benchmark via Yahoo Finance JSON API (no API key).
  2. Unusual mover detection (|Day Chg| >= 3.0%) + Top Gainers / Losers by dollar impact.
  3. Direct SEC EDGAR polling (data.sec.gov) for all 33 individual stocks in John's J.P. Morgan portfolio
     + exception-only material filings (8-K, 10-K, 10-Q, 13D, 6-K) for Mom's 20 non-overlapping stocks.
  4. 48h Google News RSS headlines (filtered for noise) for Core & Satellite holdings.
  5. Generates a sleek, bookmarkable local HTML cockpit: `dashboard.html`.

Also supports `--render-only` (zero network, runs inside sandbox!) so the 8:00 PM ET Antigravity
automation can inject its AI Thesis-Drift Brief (`data/latest_brief.json`) and refresh `dashboard.html`.
"""

import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

SPREADSHEET_ID = os.environ.get("PORTFOLIO_SHEET_ID", "")
PROCESSED_LABEL_ID = "Label_13"
ALERTED_LABEL_ID = "Label_14"
SEC_USER_AGENT = os.environ.get("SEC_USER_AGENT", "PortfolioMonitor/1.0 contact@example.com")
CASH_BALANCE = float(json.loads((DATA_DIR / "portfolio_universe.json").read_text()).get("primary_cash_value", 0.0)) if (DATA_DIR / "portfolio_universe.json").exists() else 0.0

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DASHBOARD_PATH = BASE_DIR / "dashboard.html"

PRIMARY_FORMS = {"8-K", "8-K/A", "10-K", "10-Q", "6-K", "SC 13D", "SC 13D/A", "SC 13G", "SC 13G/A", "4", "4/A"}
MOM_MATERIAL_FORMS = {"8-K", "8-K/A", "10-K", "10-Q", "6-K", "SC 13D", "SC 13D/A"}

ITEM_8K_DESC = {
    "1.01": "Material Agreement",
    "1.02": "Termination of Agreement",
    "1.03": "Bankruptcy / Receivership",
    "2.01": "Acquisition / Disposition",
    "2.02": "Earnings / Results of Operations",
    "2.03": "Direct Financial Obligation / Debt",
    "2.05": "Exit / Restructuring Costs",
    "2.06": "Material Impairments",
    "4.02": "Financial Restatement / Non-Reliance",
    "5.02": "Officer / Director Change",
    "7.01": "Reg FD Disclosure",
    "8.01": "Other Events",
    "9.01": "Financial Statements & Exhibits",
}


def http_get(url, headers=None, timeout=12):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def strip_html(raw_html):
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", raw_html)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def load_universe():
    return json.loads((DATA_DIR / "portfolio_universe.json").read_text(encoding="utf-8"))


def load_theses():
    raw_path = DATA_DIR / "theses_raw.json"
    cache_path = DATA_DIR / "theses_cache.json"
    theses = {}
    if raw_path.exists():
        try:
            data = json.loads(raw_path.read_text(encoding="utf-8", errors="replace"))
            rows = data.get("values", data) if isinstance(data, dict) else data
            if isinstance(rows, list) and len(rows) > 1:
                headers = rows[0]
                for row in rows[1:]:
                    if not row or not str(row[0]).strip():
                        continue
                    tkr = str(row[0]).strip().upper()
                    theses[tkr] = {headers[i]: (row[i] if i < len(row) else "") for i in range(len(headers))}
        except Exception:
            pass
    if theses:
        cache_path.write_text(json.dumps(theses, indent=2))
    elif cache_path.exists():
        theses = json.loads(cache_path.read_text())
    return theses


def fetch_yahoo_quote(ticker):
    """Fetch latest price & TRUE 1-day change % via Yahoo Finance chart endpoint (no key)."""
    ytkr = ticker.replace(".", "-")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ytkr)}?interval=1d&range=5d"
    try:
        raw = http_get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        res = json.loads(raw)["chart"]["result"][0]
        meta = res["meta"]
        price = float(meta.get("regularMarketPrice") or 0)
        # Note: meta['chartPreviousClose'] is the close at the start of range=5d (5 days ago!).
        # Use the second-to-last valid daily close from the chart series for TRUE 1-day change.
        raw_closes = (res.get("indicators", {}).get("quote", [{}])[0].get("close") or [])
        valid_closes = [float(c) for c in raw_closes if c is not None]
        if len(valid_closes) >= 2:
            prev = valid_closes[-2]
        else:
            prev = float(meta.get("previousClose") or meta.get("chartPreviousClose") or price)
        chg_pct = ((price - prev) / prev * 100.0) if prev else 0.0
        return {"price": round(price, 2), "prev_close": round(prev, 2), "day_chg_pct": round(chg_pct, 2)}
    except Exception:
        return None


def enrich_holdings_with_quotes(holdings):
    """Fetch live prices & compute real-time Day P&L and Unrealized P&L for all holdings."""
    enriched = []
    tot_equity_val = 0.0
    tot_day_pnl = 0.0
    tot_cost = 0.0

    for h in holdings:
        item = dict(h)
        q = fetch_yahoo_quote(item["ticker"])
        shares = float(item.get("shares", 0))
        cost = float(item.get("cost_basis", 0))
        if q and q["price"] > 0:
            price = q["price"]
            prev = q["prev_close"]
            day_chg_pct = q["day_chg_pct"]
            mkt_val = round(shares * price, 2)
            day_pnl = round(shares * (price - prev), 2)
        else:
            mkt_val = float(item.get("market_value", 0))
            price = round(mkt_val / shares, 2) if shares else 0.0
            day_chg_pct = 0.0
            day_pnl = 0.0

        unreal_pnl = round(mkt_val - cost, 2)
        unreal_pct = round((unreal_pnl / cost * 100.0), 2) if cost else 0.0

        item.update({
            "live_price": price,
            "day_chg_pct": day_chg_pct,
            "day_pnl": day_pnl,
            "live_value": mkt_val,
            "unrealized_pnl": unreal_pnl,
            "unrealized_pct": unreal_pct,
        })
        tot_equity_val += mkt_val
        tot_day_pnl += day_pnl
        tot_cost += cost
        enriched.append(item)

    tot_port_val = round(tot_equity_val + CASH_BALANCE, 2)
    for item in enriched:
        item["live_weight_pct"] = round(item["live_value"] / tot_port_val * 100.0, 2) if tot_port_val else 0.0

    spy = fetch_yahoo_quote("SPY") or {"price": 0, "day_chg_pct": 0.0}
    prev_port_val = tot_port_val - tot_day_pnl
    port_day_pct = round(tot_day_pnl / prev_port_val * 100.0, 2) if prev_port_val else 0.0

    unusual_movers = [
        x for x in enriched
        if abs(x["day_chg_pct"]) >= 3.0 and x["tier"] in ("Core", "Satellite", "ETF")
    ]
    unusual_movers.sort(key=lambda x: abs(x["day_chg_pct"]), reverse=True)

    by_day_pnl = sorted(enriched, key=lambda x: x["day_pnl"], reverse=True)
    summary = {
        "total_value": tot_port_val,
        "equity_value": round(tot_equity_val, 2),
        "cash_value": CASH_BALANCE,
        "total_cost_basis": round(tot_cost + CASH_BALANCE, 2),
        "total_unrealized_pnl": round(tot_equity_val - tot_cost, 2),
        "day_pnl_dollar": round(tot_day_pnl, 2),
        "day_pnl_pct": port_day_pct,
        "spy_day_pct": spy["day_chg_pct"],
        "alpha_vs_spy_pct": round(port_day_pct - spy["day_chg_pct"], 2),
        "top_gainers": by_day_pnl[:4],
        "top_losers": sorted(enriched, key=lambda x: x["day_pnl"])[:4],
        "unusual_movers": unusual_movers,
    }
    return enriched, summary


def load_cik_map():
    cache_path = DATA_DIR / "cik_map.json"
    if cache_path.exists() and (time.time() - cache_path.stat().st_mtime) / 86400 < 7:
        return json.loads(cache_path.read_text())
    raw = http_get("https://www.sec.gov/files/company_tickers.json", headers={"User-Agent": SEC_USER_AGENT})
    data = json.loads(raw)
    cik_map = {}
    for entry in data.values():
        tkr = str(entry.get("ticker", "")).upper().strip()
        cik = str(entry.get("cik_str", "")).strip()
        if tkr and cik:
            cik_map[tkr] = cik
            if "-" in tkr:
                cik_map[tkr.replace("-", ".")] = cik
    cache_path.write_text(json.dumps(cik_map))
    return cik_map


def parse_form4_xml(xml_text):
    try:
        root = ET.fromstring(xml_text)
        owner = root.findtext(".//rptOwnerName", default="Unknown").strip()
        title = root.findtext(".//officerTitle", default="").strip()
        is_dir = root.findtext(".//isDirector", default="0").strip()
        role = title or ("Director" if is_dir in ("1", "true") else "Insider")
        txns = []
        for t in root.findall(".//nonDerivativeTransaction"):
            code = t.findtext(".//transactionCoding/transactionCode", default="?")
            shares = t.findtext(".//transactionAmounts/transactionShares/value", default="?")
            price = t.findtext(".//transactionAmounts/transactionPricePerShare/value", default="?")
            ad = t.findtext(".//transactionAmounts/transactionAcquiredDisposedCode/value", default="?")
            tdate = t.findtext(".//transactionDate/value", default="")
            txns.append(f"{tdate} Code={code} ({ad}) {shares} sh @ ${price}")
        return {"owner": owner, "role": role, "transactions": txns[:4]}
    except Exception as exc:
        return {"parse_error": str(exc)}


def poll_edgar_for_tickers(holdings_list, cik_map, allowed_forms, cutoff_date):
    results = []
    for h in holdings_list:
        tkr = h["ticker"].upper()
        if h.get("is_etf"):
            continue
        cik = cik_map.get(tkr) or cik_map.get(tkr.replace(".", "-"))
        if not cik:
            continue
        sub_url = f"https://data.sec.gov/submissions/CIK{cik.zfill(10)}.json"
        try:
            time.sleep(0.11)
            sub = json.loads(http_get(sub_url, headers={"User-Agent": SEC_USER_AGENT}))
            recent = sub.get("filings", {}).get("recent", {})
            forms = recent.get("form", [])
            dates = recent.get("filingDate", [])
            accs = recent.get("accessionNumber", [])
            docs = recent.get("primaryDocument", [])
            items_list = recent.get("items", [])

            for i in range(min(len(forms), 12)):
                fdate = dates[i]
                if fdate < cutoff_date:
                    break
                form = forms[i]
                if form not in allowed_forms:
                    continue
                acc = accs[i]
                primary_doc = docs[i] if i < len(docs) else ""
                raw_items = items_list[i] if i < len(items_list) else []
                items = [x.strip() for x in raw_items.split(",") if x.strip()] if isinstance(raw_items, str) else list(raw_items)
                acc_nodash = acc.replace("-", "")
                raw_doc_name = primary_doc.split("/")[-1] if "/" in primary_doc else primary_doc
                edgar_url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc_nodash}/{raw_doc_name}" if raw_doc_name else ""

                entry = {
                    "ticker": tkr,
                    "company": h.get("name", ""),
                    "weight_pct": h.get("live_weight_pct", h.get("weight_pct", 0)),
                    "tier": h.get("tier", h.get("monitor_mode", "")),
                    "form_type": form,
                    "filing_date": fdate,
                    "accession": acc,
                    "edgar_items": items,
                    "edgar_item_descriptions": [f"{it}: {ITEM_8K_DESC.get(it, 'SEC Item')}" for it in items],
                    "edgar_url": edgar_url,
                }
                if edgar_url and not raw_doc_name.lower().endswith((".pdf", ".jpg", ".png")):
                    try:
                        time.sleep(0.11)
                        doc_raw = http_get(edgar_url, headers={"User-Agent": SEC_USER_AGENT})
                        if form in ("4", "4/A", "3") and "<ownershipDocument" in doc_raw:
                            entry["form4_summary"] = parse_form4_xml(doc_raw)
                        else:
                            clean = strip_html(doc_raw)
                            m_item = re.search(r"(?i)\bItem\s+\d\.\d{2}\b", clean)
                            start = m_item.start() if m_item and m_item.start() < 8000 else 0
                            entry["edgar_excerpt"] = clean[start:start + 1500]
                    except Exception:
                        pass
                results.append(entry)
        except Exception:
            continue
    return results


def fetch_google_news_rss(tickers, per_ticker=3):
    news_by_ticker = {}
    for tkr in tickers:
        q = urllib.parse.quote(f"{tkr} stock when:2d")
        url = f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"
        try:
            xml_raw = http_get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
            root = ET.fromstring(xml_raw)
            items = []
            for item in root.findall(".//item")[:5]:
                title = (item.findtext("title") or "").strip()
                low = title.lower()
                if "stock price, news, quote" in low or "put (" in low or "call (" in low:
                    continue
                link = (item.findtext("link") or "").strip()
                pub = (item.findtext("pubDate") or "").strip()
                items.append({"title": title, "published": pub, "link": link})
                if len(items) >= per_ticker:
                    break
            if items:
                news_by_ticker[tkr] = items
        except Exception:
            continue
    return news_by_ticker


def render_dashboard_html(payload):
    """Generate a sleek, bookmarkable, zero-dependency HTML portfolio cockpit."""
    p = payload["primary_portfolio"]
    s = p.get("market_summary", {})
    mom = payload.get("mom_exception_only", {})
    brief_path = DATA_DIR / "latest_brief.json"
    ai_brief = json.loads(brief_path.read_text(encoding="utf-8")) if brief_path.exists() else {}

    def fmt_usd(v, signed=False):
        if signed:
            return f"+${v:,.2f}" if v >= 0 else f"-${abs(v):,.2f}"
        return f"${v:,.2f}"

    def fmt_pct(v, signed=True):
        if signed:
            return f"+{v:.2f}%" if v >= 0 else f"{v:.2f}%"
        return f"{v:.2f}%"

    day_pnl = s.get("day_pnl_dollar", 0.0)
    day_pct = s.get("day_pnl_pct", 0.0)
    spy_pct = s.get("spy_day_pct", 0.0)
    alpha = s.get("alpha_vs_spy_pct", 0.0)
    tot_val = s.get("total_value", p.get("total_value", 0.0))
    unreal = s.get("total_unrealized_pnl", 0.0)

    # Split material filings vs routine Form 4s for clean display
    my_filings = p.get("filings", [])
    material_filings = [f for f in my_filings if f["form_type"] not in ("4", "4/A", "3")]
    form4_filings = [f for f in my_filings if f["form_type"] in ("4", "4/A", "3")]
    mom_filings = mom.get("material_filings", [])

    red_alerts = ai_brief.get("red_alerts", [])
    tldr_bullets = ai_brief.get("tldr", [])
    catalysts = ai_brief.get("catalysts", [])
    ai_updated = ai_brief.get("updated_at", "")

    # Build movers HTML
    movers_rows = ""
    for m in s.get("unusual_movers", []):
        cls = "pos" if m["day_chg_pct"] >= 0 else "neg"
        news_list = p.get("news_headlines", {}).get(m["ticker"], [])
        why = f'<a href="{html.escape(news_list[0]["link"])}" target="_blank">{html.escape(news_list[0]["title"])}</a>' if news_list else "No major headline in 48h RSS"
        movers_rows += f"""<tr>
            <td><strong>{html.escape(m['ticker'])}</strong> <span class="badge">{html.escape(m['tier'])}</span></td>
            <td class="num {cls}"><strong>{fmt_pct(m['day_chg_pct'])}</strong></td>
            <td class="num {cls}">{fmt_usd(m['day_pnl'], True)}</td>
            <td class="num">{fmt_usd(m['live_value'])} ({m['live_weight_pct']:.1f}%)</td>
            <td class="small">{why}</td>
        </tr>"""
    if not movers_rows:
        movers_rows = '<tr><td colspan="5" class="muted">No Core/Satellite holdings moved ±3% today.</td></tr>'

    # Top Gainers / Losers compact cards
    def mover_chips(lst):
        out = []
        for x in lst:
            cls = "pos" if x["day_pnl"] >= 0 else "neg"
            out.append(f'<div class="chip"><strong>{html.escape(x["ticker"])}</strong> <span class="{cls}">{fmt_usd(x["day_pnl"], True)} ({fmt_pct(x["day_chg_pct"])})</span></div>')
        return "".join(out)

    # Material filings rows
    filing_rows = ""
    for f in material_filings:
        items_txt = ", ".join(f.get("edgar_item_descriptions") or []) or f.get("form_type", "")
        excerpt = html.escape((f.get("edgar_excerpt") or "")[:240])
        link = f.get("edgar_url") or "#"
        filing_rows += f"""<tr>
            <td class="muted">{html.escape(f['filing_date'])}</td>
            <td><strong>{html.escape(f['ticker'])}</strong> <span class="muted">({f['weight_pct']:.1f}%)</span></td>
            <td><span class="badge warn">{html.escape(f['form_type'])}</span></td>
            <td><div><strong>{html.escape(items_txt)}</strong></div><div class="small muted">{excerpt}...</div></td>
            <td><a href="{html.escape(link)}" target="_blank">EDGAR ↗</a></td>
        </tr>"""
    if not filing_rows:
        filing_rows = '<tr><td colspan="5" class="muted">No material 8-K / 10-Q / 10-K / 13D filings in lookback window.</td></tr>'

    # Mom exception rows
    mom_rows = ""
    for f in mom_filings:
        items_txt = ", ".join(f.get("edgar_item_descriptions") or []) or f.get("form_type", "")
        link = f.get("edgar_url") or "#"
        mom_rows += f"""<tr>
            <td class="muted">{html.escape(f['filing_date'])}</td>
            <td><strong>{html.escape(f['ticker'])}</strong> <span class="muted">({f['weight_pct']:.1f}% of Mom's)</span></td>
            <td><span class="badge warn">{html.escape(f['form_type'])}</span></td>
            <td>{html.escape(items_txt)}</td>
            <td><a href="{html.escape(link)}" target="_blank">EDGAR ↗</a></td>
        </tr>"""

    # News feed (Core & Satellite)
    news_html = ""
    for tkr, items in p.get("news_headlines", {}).items():
        links = "".join(f'<li><a href="{html.escape(it["link"])}" target="_blank">{html.escape(it["title"])}</a></li>' for it in items[:2])
        news_html += f'<div class="news-card"><h4>{html.escape(tkr)}</h4><ul>{links}</ul></div>'

    # Full holdings table
    holdings_rows = ""
    for h in sorted(p.get("holdings", []), key=lambda x: -x.get("live_value", 0)):
        d_cls = "pos" if h.get("day_chg_pct", 0) >= 0 else "neg"
        u_cls = "pos" if h.get("unrealized_pnl", 0) >= 0 else "neg"
        holdings_rows += f"""<tr data-tier="{html.escape(h['tier'])}">
            <td><strong>{html.escape(h['ticker'])}</strong></td>
            <td class="small">{html.escape(h['name'][:36])}</td>
            <td><span class="badge">{html.escape(h['tier'])}</span></td>
            <td class="num">{h['shares']:,.2f}</td>
            <td class="num">{fmt_usd(h.get('live_price', 0))}</td>
            <td class="num {d_cls}">{fmt_pct(h.get('day_chg_pct', 0))}</td>
            <td class="num {d_cls}">{fmt_usd(h.get('day_pnl', 0), True)}</td>
            <td class="num"><strong>{fmt_usd(h.get('live_value', 0))}</strong></td>
            <td class="num">{h.get('live_weight_pct', 0):.2f}%</td>
            <td class="num {u_cls}">{fmt_usd(h.get('unrealized_pnl', 0), True)} ({fmt_pct(h.get('unrealized_pct', 0))})</td>
        </tr>"""

    # AI Brief section
    if tldr_bullets or red_alerts or catalysts:
        alert_box = (
            '<div class="alert-red"><strong>🚨 TIER 1 RED ALERTS:</strong><ul>'
            + "".join(f"<li>{html.escape(a)}</li>" for a in red_alerts) + "</ul></div>"
            if red_alerts else '<div class="alert-ok">✅ All Core & Satellite theses intact — 0 Tier 1 Red Alerts.</div>'
        )
        tldr_html = "<ul>" + "".join(f"<li>{html.escape(b)}</li>" for b in tldr_bullets) + "</ul>" if tldr_bullets else ""
        cat_html = "<ul>" + "".join(f"<li>{html.escape(c)}</li>" for c in catalysts) + "</ul>" if catalysts else ""
        ai_section = f"""<section class="card">
            <div class="sec-head"><h2>🧠 AI Thesis-Drift Executive Brief</h2><span class="muted small">Updated {html.escape(ai_updated)}</span></div>
            {alert_box}
            {f'<h3>Key Takeaways</h3>{tldr_html}' if tldr_html else ''}
            {f'<h3>Upcoming Catalysts</h3>{cat_html}' if cat_html else ''}
        </section>"""
    else:
        ai_section = '<section class="card"><div class="alert-ok">✅ Live market, SEC EDGAR, and news data refreshed. AI Thesis-Drift commentary populates automatically at 8:00 PM ET.</div></section>'

    doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Master Portfolio Cockpit — John</title>
<style>
  :root {{ --bg:#0b0f17; --card:#121826; --border:#1f293d; --text:#e6edf7; --muted:#8b9bb4; --pos:#22c55e; --neg:#ef4444; --accent:#60a5fa; --warn:#f59e0b; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,'Inter','Segoe UI',sans-serif; background:var(--bg); color:var(--text); line-height:1.45; }}
  .wrap {{ max-width:1280px; margin:0 auto; padding:24px; }}
  header {{ display:flex; justify-content:space-between; align-items:flex-end; flex-wrap:wrap; gap:12px; margin-bottom:20px; border-bottom:1px solid var(--border); padding-bottom:16px; }}
  h1 {{ margin:0; font-size:24px; letter-spacing:-0.3px; }}
  h2 {{ margin:0 0 12px 0; font-size:17px; }}
  h3 {{ margin:14px 0 6px 0; font-size:14px; color:var(--accent); text-transform:uppercase; letter-spacing:0.5px; }}
  a {{ color:var(--accent); text-decoration:none; }} a:hover {{ text-decoration:underline; }}
  .kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:12px; margin-bottom:20px; }}
  .kpi {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:14px 16px; }}
  .kpi .label {{ font-size:12px; color:var(--muted); text-transform:uppercase; letter-spacing:0.5px; }}
  .kpi .val {{ font-size:22px; font-weight:700; margin-top:4px; }}
  .kpi .sub {{ font-size:12px; color:var(--muted); margin-top:2px; }}
  .card {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:18px; margin-bottom:18px; }}
  .sec-head {{ display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap; margin-bottom:10px; }}
  .pos {{ color:var(--pos); }} .neg {{ color:var(--neg); }} .muted {{ color:var(--muted); }} .small {{ font-size:13px; }}
  .badge {{ display:inline-block; font-size:11px; padding:2px 7px; border-radius:999px; background:#1e293b; color:#cbd5e1; }}
  .badge.warn {{ background:rgba(245,158,11,0.18); color:#fbbf24; }}
  .alert-ok {{ background:rgba(34,197,94,0.12); border:1px solid rgba(34,197,94,0.35); color:#86efac; padding:10px 14px; border-radius:8px; font-size:14px; }}
  .alert-red {{ background:rgba(239,68,68,0.14); border:1px solid rgba(239,68,68,0.45); color:#fca5a5; padding:10px 14px; border-radius:8px; font-size:14px; }}
  .chips {{ display:flex; flex-wrap:wrap; gap:8px; margin:8px 0; }}
  .chip {{ background:#0f172a; border:1px solid var(--border); padding:6px 10px; border-radius:8px; font-size:13px; }}
  table {{ width:100%; border-collapse:collapse; font-size:13.5px; }}
  th, td {{ padding:9px 10px; border-bottom:1px solid var(--border); text-align:left; vertical-align:top; }}
  th {{ color:var(--muted); font-weight:600; font-size:12px; text-transform:uppercase; }}
  td.num, th.num {{ text-align:right; font-variant-numeric:tabular-nums; }}
  .filters {{ display:flex; gap:6px; flex-wrap:wrap; }}
  .filters button {{ background:#1e293b; color:var(--text); border:1px solid var(--border); padding:5px 11px; border-radius:8px; cursor:pointer; font-size:12px; }}
  .filters button.active {{ background:var(--accent); color:#0b0f17; font-weight:600; }}
  .news-grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(300px,1fr)); gap:12px; }}
  .news-card {{ background:#0f172a; border:1px solid var(--border); border-radius:8px; padding:12px; }}
  .news-card h4 {{ margin:0 0 6px 0; color:var(--accent); font-size:14px; }}
  .news-card ul {{ margin:0; padding-left:16px; font-size:12.5px; }}
  .news-card li {{ margin-bottom:4px; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>📊 Master Portfolio Cockpit</h1>
      <div class="muted small">Primary: John's J.P. Morgan Portfolio (37 Holdings + Cash) &nbsp;•&nbsp; Secondary: Mom's Portfolio (Exception-Only)</div>
    </div>
    <div class="small muted">
      Data Refreshed: <strong>{html.escape(payload.get('generated_at_local', payload.get('generated_at_utc', '')))}</strong> &nbsp;|&nbsp;
      <a href="https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}/edit" target="_blank">Google Sheet ↗</a>
    </div>
  </header>

  <div class="kpis">
    <div class="kpi"><div class="label">Total Portfolio Value</div><div class="val">{fmt_usd(tot_val)}</div><div class="sub">Cash & MMF: {fmt_usd(CASH_BALANCE)} ({CASH_BALANCE/tot_val*100 if tot_val else 0:.1f}%)</div></div>
    <div class="kpi"><div class="label">Today's P&L</div><div class="val {'pos' if day_pnl>=0 else 'neg'}">{fmt_usd(day_pnl, True)}</div><div class="sub {'pos' if day_pct>=0 else 'neg'}">{fmt_pct(day_pct)} vs SPY {fmt_pct(spy_pct)} ({fmt_pct(alpha)} alpha)</div></div>
    <div class="kpi"><div class="label">Total Unrealized Gain</div><div class="val {'pos' if unreal>=0 else 'neg'}">{fmt_usd(unreal, True)}</div><div class="sub">Cost Basis: {fmt_usd(s.get('total_cost_basis', 0))}</div></div>
    <div class="kpi"><div class="label">Signals ({payload.get('lookback_since','Recent')})</div><div class="val">{len(red_alerts)} Red / {len(material_filings)} Filings</div><div class="sub">Mom Material Updates: {len(mom_filings)} &nbsp;•&nbsp; Form 4s suppressed: {len(form4_filings)}</div></div>
  </div>

  {ai_section}

  <section class="card">
    <h2>⚡ Today's Big Movers & ±3% Unusual Move Radar</h2>
    <div class="small muted">Top Dollar Gainers:</div>
    <div class="chips">{mover_chips(s.get('top_gainers', []))}</div>
    <div class="small muted">Top Dollar Losers:</div>
    <div class="chips">{mover_chips(s.get('top_losers', []))}</div>
    <h3>Unusual Movers (≥ ±3.0% Today)</h3>
    <table><thead><tr><th>Ticker</th><th class="num">Day %</th><th class="num">Day P&L</th><th class="num">Position</th><th>Top Headline</th></tr></thead><tbody>{movers_rows}</tbody></table>
  </section>

  <section class="card">
    <div class="sec-head"><h2>🏛️ Your Material SEC Filings (Direct EDGAR)</h2><span class="muted small">Since {html.escape(payload.get('lookback_since',''))} • Routine Form 4s suppressed ({len(form4_filings)})</span></div>
    <table><thead><tr><th>Date</th><th>Ticker</th><th>Form</th><th>Summary & SEC Items</th><th>Link</th></tr></thead><tbody>{filing_rows}</tbody></table>
  </section>

  <section class="card">
    <div class="sec-head"><h2>👵 Mom's Portfolio — Significant Updates (Exception-Only)</h2><span class="muted small">Monitoring 20 non-overlapping stocks for material 8-K / 10-K / 10-Q / 13D only</span></div>
    {f'<table><thead><tr><th>Date</th><th>Ticker</th><th>Form</th><th>Items</th><th>Link</th></tr></thead><tbody>{mom_rows}</tbody></table>' if mom_rows else '<div class="alert-ok">✅ No significant material filings on Mom’s 20 non-overlapping stocks.</div>'}
  </section>

  <section class="card">
    <div class="sec-head">
      <h2>💼 All 37 J.P. Morgan Holdings</h2>
      <div class="filters">
        <button class="active" onclick="filterTier('ALL', this)">All (37)</button>
        <button onclick="filterTier('Core', this)">Core ≥2%</button>
        <button onclick="filterTier('Satellite', this)">Satellite</button>
        <button onclick="filterTier('ETF', this)">ETFs</button>
        <button onclick="filterTier('Stub', this)">Stubs &lt;0.5%</button>
      </div>
    </div>
    <table id="holdingsTable">
      <thead><tr><th>Ticker</th><th>Company</th><th>Tier</th><th class="num">Shares</th><th class="num">Live Price</th><th class="num">Day %</th><th class="num">Day P&L</th><th class="num">Mkt Value</th><th class="num">Weight</th><th class="num">Total Unrealized G/L</th></tr></thead>
      <tbody>{holdings_rows}</tbody>
    </table>
  </section>

  <section class="card">
    <h2>📰 Core & Satellite News (Last 48h)</h2>
    <div class="news-grid">{news_html or '<div class="muted">No recent headlines.</div>'}</div>
  </section>
</div>
<script>
function filterTier(tier, btn) {{
  document.querySelectorAll('.filters button').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  document.querySelectorAll('#holdingsTable tbody tr').forEach(tr => {{
    tr.style.display = (tier === 'ALL' || tr.dataset.tier === tier) ? '' : 'none';
  }});
}}
</script>
</body>
</html>"""
    DASHBOARD_PATH.write_text(doc, encoding="utf-8")
    return DASHBOARD_PATH


def main():
    parser = argparse.ArgumentParser(description="Master Portfolio Collector & Dashboard Builder v3")
    parser.add_argument("--lookback-days", type=int, default=4)
    parser.add_argument("--render-only", action="store_true", help="Re-render dashboard.html from existing daily_events.json + latest_brief.json (offline)")
    parser.add_argument("--output", type=str, default=str(DATA_DIR / "daily_events.json"))
    args = parser.parse_args()

    out_path = Path(args.output)
    if args.render_only:
        from render_dashboard import render_dashboard_html as render_bloomberg
        payload = json.loads(out_path.read_text(encoding="utf-8"))
        dash = render_bloomberg(payload)
        print(f"[dashboard] Re-rendered {dash}", file=sys.stderr)
        return

    now_utc = dt.datetime.now(dt.timezone.utc)
    now_local = dt.datetime.now().strftime("%Y-%m-%d %I:%M %p")
    cutoff_date = (now_utc - dt.timedelta(days=args.lookback_days)).strftime("%Y-%m-%d")

    universe = load_universe()
    theses = load_theses()
    cik_map = load_cik_map()

    enriched_holdings, market_summary = enrich_holdings_with_quotes(universe["primary_holdings"])
    mom_stocks = universe["mom_exception_only_stocks"]

    # Live-price Mom's consolidated Schwab holdings so her tab reflects today's real prices & 1-day P&L
    mom_full = universe.get("mom_full_portfolio", {})
    mom_live_holdings = []
    mom_tot_val = 0.0
    mom_day_pnl = 0.0
    mom_tot_cost = 0.0
    for mh in mom_full.get("holdings", []):
        item = dict(mh)
        tkr = item["ticker"]
        sh = float(item.get("shares", 0))
        cost = float(item.get("cost_basis", 0))
        if tkr in ("CASH", "SWVXX"):
            px = 1.0
            mkt_val = float(item.get("market_value", sh))
            d_pct = 0.0
            d_pnl = 0.0
        else:
            q = fetch_yahoo_quote(tkr)
            if q and q["price"] > 0 and sh > 0:
                px = q["price"]
                mkt_val = round(sh * px, 2)
                d_pct = q["day_chg_pct"]
                d_pnl = round(sh * (px - q["prev_close"]), 2)
            else:
                px = float(item.get("price", 0))
                mkt_val = float(item.get("market_value", 0))
                d_pct = 0.0
                d_pnl = 0.0
        unreal_pnl = round(mkt_val - cost, 2) if tkr not in ("CASH", "SWVXX") else 0.0
        unreal_pct = round(unreal_pnl / cost * 100.0, 2) if (cost > 0 and tkr not in ("CASH", "SWVXX")) else 0.0
        item.update({
            "live_price": px,
            "day_chg_pct": d_pct,
            "day_pnl": d_pnl,
            "live_value": mkt_val,
            "unrealized_pnl": unreal_pnl,
            "unrealized_pct": unreal_pct,
        })
        mom_tot_val += mkt_val
        mom_day_pnl += d_pnl
        mom_tot_cost += (cost if tkr not in ("CASH", "SWVXX") else mkt_val)
        mom_live_holdings.append(item)

    mom_tot_val = round(mom_tot_val, 2)
    for item in mom_live_holdings:
        item["live_weight_pct"] = round(item["live_value"] / mom_tot_val * 100.0, 2) if mom_tot_val else 0.0
    mom_prev_val = mom_tot_val - mom_day_pnl
    mom_day_pct = round(mom_day_pnl / mom_prev_val * 100.0, 2) if mom_prev_val else 0.0
    mom_summary = {
        "total_value": mom_tot_val,
        "total_cost_basis": round(mom_tot_cost, 2),
        "total_unrealized_pnl": round(sum(x["unrealized_pnl"] for x in mom_live_holdings), 2),
        "day_pnl_dollar": round(mom_day_pnl, 2),
        "day_pnl_pct": mom_day_pct,
        "spy_day_pct": market_summary["spy_day_pct"],
        "alpha_vs_spy_pct": round(mom_day_pct - market_summary["spy_day_pct"], 2),
    }

    my_filings = poll_edgar_for_tickers(enriched_holdings, cik_map, PRIMARY_FORMS, cutoff_date)
    mom_material_filings = poll_edgar_for_tickers(mom_stocks, cik_map, MOM_MATERIAL_FORMS, cutoff_date)

    focus_tickers = [h["ticker"] for h in enriched_holdings if h["tier"] in ("Core", "Satellite")]
    news = fetch_google_news_rss(focus_tickers, per_ticker=3)

    payload = {
        "generated_at_utc": now_utc.isoformat(),
        "generated_at_local": now_local,
        "lookback_since": cutoff_date,
        "spreadsheet_id": SPREADSHEET_ID,
        "processed_label_id": PROCESSED_LABEL_ID,
        "alerted_label_id": ALERTED_LABEL_ID,
        "primary_portfolio": {
            "owner": universe["primary_owner"],
            "total_value": market_summary["total_value"],
            "market_summary": market_summary,
            "holdings_count": len(enriched_holdings),
            "holdings": enriched_holdings,
            "filings_found": len(my_filings),
            "filings": my_filings,
            "news_headlines": news,
        },
        "mom_exception_only": {
            "monitored_non_overlapping_count": len(mom_stocks),
            "material_filings_found": len(mom_material_filings),
            "material_filings": mom_material_filings,
            "market_summary": mom_summary,
            "holdings": sorted(mom_live_holdings, key=lambda x: -x["live_value"]),
        },
        "stored_theses": theses,
    }

    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    from render_dashboard import render_dashboard_html as render_bloomberg
    dash = render_bloomberg(payload)
    print(
        f"[collector v3] Value=${market_summary['total_value']:,.2f} | DayPnL=${market_summary['day_pnl_dollar']:+,.2f} ({market_summary['day_pnl_pct']:+.2f}%) | MyFilings={len(my_filings)} | MomMaterial={len(mom_material_filings)} | Dashboard={dash}",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
