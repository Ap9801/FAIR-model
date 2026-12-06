"""Self-contained HTML report for the FAIR model (written by run_analysis.py).

One file, no external requests: inline CSS, inline JS, data embedded as JSON.
Charts are hand-built SVG/HTML with hover tooltips and a table view for each.
"""
from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path

import numpy as np

from fair_model import exceedance_curve


def _clean(x):
    """Recursively convert numpy types and NaN/inf to JSON-safe values."""
    if isinstance(x, dict):
        return {str(k): _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating, float)):
        v = float(x)
        return None if math.isnan(v) or math.isinf(v) else v
    if isinstance(x, (np.bool_,)):
        return bool(x)
    return x


def lec_view(key: str, label: str, today: np.ndarray, after: np.ndarray, after_label: str,
             points: int = 160) -> dict:
    """Loss-exceedance data for one view: P(annual loss >= x) today and with controls."""
    hi = max(np.percentile(today, 99.9), np.percentile(after, 99.9), 1e4)
    x = np.logspace(3, np.log10(hi), points)
    return {
        "key": key, "label": label, "after_label": after_label,
        "x": [round(float(v)) for v in x],
        "today": [round(float(v), 5) for v in exceedance_curve(today, x)],
        "after": [round(float(v), 5) for v in exceedance_curve(after, x)],
    }


CARD_ROWS = [
    ("Share of incidents on the chain-wide path", "p_chain_wide_path", "pct"),
    ("Cards exposed per incident (mean)", "cards_exposed_mean", "int"),
    ("Chance a PFI is required, per incident", "p_pfi_forensics_required", "pct"),
    ("Mastercard 50,000-account threshold met, per incident", "p_mastercard_threshold_met", "pct"),
    ("Chance any card-brand charge triggers, per incident", "p_any_brand_charge_per_event", "pct"),
    ("… for a single-store incident", "p_any_charge_single_store", "pct"),
    ("… for a chain-wide incident", "p_any_charge_chain_wide", "pct"),
    ("Chance any card-brand charge triggers, per year", "p_any_brand_charge_per_year", "pct2"),
    ("Average card-brand charge when triggered", "avg_brand_charge_when_triggered", "money"),
]


def write_html_report(path: Path, *, cfg, assumptions, n, rows, breakdown, ctl_rows, sens, eff_sens,
                      cb_rows, fragility, break_even, crit_c, missing, estimates, ctx, lec_views) -> None:
    controls = cfg.get("controls", {})
    data = {
        "meta": {
            "iterations": n, "seed": cfg["simulation"]["seed"], "generated": date.today().isoformat(),
            "assumptions": str(assumptions), "stores": cfg.get("business_profile", {}).get("stores"),
        },
        "context": ctx,
        "scenarios": [r for r in rows if not r["scenario"].startswith("COMBINED")],
        "combined": next(r for r in rows if r["scenario"].startswith("COMBINED")),
        "breakdown": breakdown,
        "controls": ctl_rows,
        "control_labels": {c["label"]: c.get("short_label", c["label"]) for c in controls.values()},
        "sens": sens, "eff_sens": eff_sens,
        "card": [{"case": r["case"], **{k: r.get(k) for _, k, _ in CARD_ROWS}} for r in cb_rows],
        "card_rows": CARD_ROWS,
        "fragility": fragility or [], "break_even": break_even, "crit_c": crit_c or [],
        "missing": missing, "estimates": estimates,
        "lec": lec_views,
    }
    blob = json.dumps(_clean(data), ensure_ascii=False).replace("</", "<\\/")
    path.write_text(TEMPLATE.replace("/*__DATA__*/null", blob), encoding="utf-8")


TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cyber Risk Report</title>
<style>
:root {
  color-scheme: light;
  --bg: #f4f3f0; --surface-1: #fcfcfb; --surface-2: #f0efec; --border: #e4e3df;
  --text-primary: #0b0b0b; --text-secondary: #52514e; --text-muted: #6f6e69;
  --grid: #e4e3df; --axis: #c9c8c2;
  --series-1: #2a78d6; --series-2: #eb6834; --baseline: #8d8c87;
  --div-low: #2a78d6; --div-high: #e34948;
  --good: #0ca30c; --good-text: #006300; --critical: #d03b3b; --critical-text: #b42c2c;
  --band: rgba(42,120,214,.10); --accent-wash: rgba(42,120,214,.08);
  --shadow: 0 1px 2px rgba(0,0,0,.05), 0 4px 16px rgba(0,0,0,.04);
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    color-scheme: dark;
    --bg: #121211; --surface-1: #1a1a19; --surface-2: #242422; --border: #2f2f2c;
    --text-primary: #f0efec; --text-secondary: #c3c2b7; --text-muted: #9a998f;
    --grid: #2f2f2c; --axis: #4a4a46;
    --series-1: #3987e5; --series-2: #d95926; --baseline: #8d8c87;
    --div-low: #3987e5; --div-high: #e66767;
    --good: #0ca30c; --good-text: #4cc24c; --critical: #d03b3b; --critical-text: #ef7a7a;
    --band: rgba(57,135,229,.16); --accent-wash: rgba(57,135,229,.12);
    --shadow: none;
  }
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --bg: #121211; --surface-1: #1a1a19; --surface-2: #242422; --border: #2f2f2c;
  --text-primary: #f0efec; --text-secondary: #c3c2b7; --text-muted: #9a998f;
  --grid: #2f2f2c; --axis: #4a4a46;
  --series-1: #3987e5; --series-2: #d95926; --baseline: #8d8c87;
  --div-low: #3987e5; --div-high: #e66767;
  --good: #0ca30c; --good-text: #4cc24c; --critical: #d03b3b; --critical-text: #ef7a7a;
  --band: rgba(57,135,229,.16); --accent-wash: rgba(57,135,229,.12);
  --shadow: none;
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0; background: var(--bg); color: var(--text-primary);
  font: 15px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
}
.wrap { max-width: 1120px; margin: 0 auto; padding: 32px 16px 64px; }
header.top { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; margin-bottom: 24px; }
h1 { font-size: 28px; line-height: 1.2; margin: 0 0 6px; font-weight: 650; letter-spacing: -.01em; }
h2 { font-size: 19px; margin: 0 0 4px; font-weight: 620; }
h3 { font-size: 15px; margin: 0 0 8px; font-weight: 620; }
.sub { color: var(--text-secondary); margin: 0; }
.card > .sub.small { margin-bottom: 14px; }
.muted { color: var(--text-muted); }
.small { font-size: 13px; }
.theme-btn {
  flex: none; border: 1px solid var(--border); background: var(--surface-1); color: var(--text-secondary);
  border-radius: 8px; padding: 6px 10px; font: inherit; font-size: 13px; cursor: pointer;
}
.theme-btn:hover { color: var(--text-primary); }
.note {
  background: var(--accent-wash); border-radius: 10px; padding: 10px 14px; margin: 0 0 24px;
  color: var(--text-secondary); font-size: 14px;
}
section { margin-top: 36px; }
.section-head { margin-bottom: 14px; }
.card {
  background: var(--surface-1); border: 1px solid var(--border); border-radius: 14px;
  padding: 20px; box-shadow: var(--shadow); min-width: 0;
}
.grid { display: grid; gap: 16px; }
.g-hero { grid-template-columns: 1.4fr 1fr 1fr; }
.g-2 { grid-template-columns: 1fr 1fr; }
.g-3 { grid-template-columns: repeat(3, 1fr); }
@media (max-width: 860px) { .g-hero, .g-2, .g-3 { grid-template-columns: 1fr; } }
.hero-label { color: var(--text-secondary); font-size: 14px; }
.hero-value { font-size: 52px; font-weight: 650; line-height: 1.05; letter-spacing: -.02em; margin: 6px 0 8px; }
.hero-after { color: var(--text-secondary); }
.hero-after strong { color: var(--text-primary); }
.tiles { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
.tile .label { color: var(--text-secondary); font-size: 13px; }
.tile .value { font-size: 26px; font-weight: 640; line-height: 1.15; margin-top: 4px; }
.tile .delta { color: var(--text-muted); font-size: 13px; margin-top: 2px; }
.verdict { display: flex; flex-direction: column; gap: 10px; }
.status { display: inline-flex; align-items: center; gap: 6px; font-weight: 600; font-size: 14px; }
.status svg { width: 18px; height: 18px; flex: none; }
.status.good { color: var(--good-text); } .status.bad { color: var(--critical-text); }
.verdict .rosi { font-size: 30px; font-weight: 650; line-height: 1.1; }
.verdict .kv { display: grid; grid-template-columns: 1fr auto; gap: 2px 12px; font-size: 13px; color: var(--text-secondary); }
.verdict .kv span:nth-child(even) { color: var(--text-primary); font-variant-numeric: tabular-nums; text-align: right; }
.verdict p { margin: 0; font-size: 13px; color: var(--text-secondary); }
/* charts */
.chart { position: relative; }
.legend { display: flex; flex-wrap: wrap; gap: 6px 16px; font-size: 13px; color: var(--text-secondary); margin: 2px 0 10px; }
.legend .key { display: inline-flex; align-items: center; gap: 6px; }
.legend .sw { width: 12px; height: 12px; border-radius: 3px; display: inline-block; }
.legend .ln { width: 16px; height: 2px; border-radius: 2px; display: inline-block; }
.legend .ln.dash { background: none !important; border-top: 2px dashed var(--baseline); height: 0; }
.hbars { display: grid; gap: 10px; }
.hrow { display: grid; grid-template-columns: minmax(110px, 30%) 1fr; gap: 12px; align-items: center; cursor: default; border-radius: 6px; padding: 2px 0; }
.hrow:focus { outline: 2px solid var(--series-1); outline-offset: 2px; }
.hrow .name { font-size: 13px; color: var(--text-secondary); line-height: 1.3; }
.hrow .bars { display: grid; gap: 4px; }
.btrack { display: flex; align-items: center; gap: 8px; min-width: 0; }
.bar { height: 18px; border-radius: 0 4px 4px 0; min-width: 2px; transition: filter .12s; }
.hrow:hover .bar, .hrow:focus .bar { filter: brightness(1.12); }
.bval { font-size: 13px; color: var(--text-primary); font-variant-numeric: tabular-nums; white-space: nowrap; }
.tornado .trow { display: grid; grid-template-columns: minmax(120px, 28%) 1fr; gap: 12px; align-items: center; padding: 4px 0; }
.tornado .ttrack { position: relative; height: 22px; }
.tornado .mid { position: absolute; top: -4px; bottom: -4px; width: 1px; background: var(--axis); }
.tornado .tb { position: absolute; top: 2px; height: 18px; }
.tornado .tb.lo { border-radius: 4px 0 0 4px; background: var(--div-low); }
.tornado .tb.hi { border-radius: 0 4px 4px 0; background: var(--div-high); }
.tornado .tl { position: absolute; top: 2px; font-size: 12px; line-height: 18px; color: var(--text-secondary); white-space: nowrap; font-variant-numeric: tabular-nums; }
.tornado .trow:hover .tb { filter: brightness(1.12); }
.seg { display: inline-flex; background: var(--surface-2); border-radius: 9px; padding: 3px; gap: 2px; flex-wrap: wrap; margin-bottom: 12px; }
.seg button { border: 0; background: transparent; color: var(--text-secondary); font: inherit; font-size: 13px; padding: 5px 10px; border-radius: 7px; cursor: pointer; }
.seg button[aria-pressed="true"] { background: var(--surface-1); color: var(--text-primary); font-weight: 600; box-shadow: var(--shadow); }
svg text { font-family: inherit; }
.axis-text { fill: var(--text-muted); font-size: 11px; font-variant-numeric: tabular-nums; }
.tooltip {
  position: fixed; z-index: 10; pointer-events: none; opacity: 0; transition: opacity .08s;
  background: var(--surface-1); border: 1px solid var(--border); border-radius: 10px; padding: 8px 10px;
  box-shadow: 0 4px 18px rgba(0,0,0,.14); font-size: 12px; color: var(--text-secondary); max-width: 280px;
}
.tooltip .tt-title { color: var(--text-primary); font-weight: 600; margin-bottom: 4px; }
.tooltip .tt-row { display: flex; align-items: center; gap: 8px; }
.tooltip .tt-row strong { color: var(--text-primary); font-variant-numeric: tabular-nums; }
.tooltip .tt-key { width: 12px; height: 2px; border-radius: 2px; flex: none; }
/* tables */
details.tv { margin-top: 14px; }
details.tv > summary { cursor: pointer; color: var(--text-muted); font-size: 13px; }
.tablewrap { overflow-x: auto; margin-top: 8px; }
@media (max-width: 600px) {
  .tablewrap table { min-width: 560px; }
  .tablewrap td:first-child, .tablewrap th:first-child { min-width: 180px; }
  th, td { padding: 6px 6px; }
  .tablewrap #effTable { min-width: 0; }
  .tablewrap #effTable td:first-child, .tablewrap #effTable th:first-child { min-width: 0; }
}
table { border-collapse: collapse; width: 100%; font-size: 13px; }
th, td { padding: 7px 10px; border-bottom: 1px solid var(--border); text-align: left; vertical-align: top; }
th { color: var(--text-secondary); font-weight: 600; background: var(--surface-2); }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
tr.total td { font-weight: 640; }
.pos { color: var(--good-text); } .neg { color: var(--critical-text); }
.decision svg { display: block; width: 100%; height: auto; overflow: visible; }
ul.plain { margin: 6px 0 0; padding-left: 18px; color: var(--text-secondary); font-size: 13px; }
ul.plain code { font-size: 12px; }
code { background: var(--surface-2); border-radius: 4px; padding: 1px 5px; }
footer { margin-top: 40px; color: var(--text-muted); font-size: 13px; }
</style>
</head>
<body>
<div class="wrap">
  <header class="top">
    <div>
      <h1>Cyber risk in dollars</h1>
      <p class="sub" id="subtitle"></p>
    </div>
    <button class="theme-btn" id="themeBtn" type="button" aria-label="Toggle light or dark theme">Theme</button>
  </header>
  <p class="note">Hypothetical, representative 5-store convenience chain, not a real client. Results are a FAIR Monte Carlo estimate built on cited sources and labelled analyst estimates; see the assumptions list at the bottom and <code>assumptions.yaml</code>.</p>

  <div class="grid g-hero" id="heroRow"></div>

  <section>
    <div class="section-head"><h2>What to buy</h2><p class="sub small">Return on security investment (ROSI) = (loss avoided per year − cost per year) ÷ cost per year.</p></div>
    <div class="grid g-3" id="verdicts"></div>
  </section>

  <section>
    <div class="grid g-2">
      <div class="card"><h3>Where the expected loss comes from</h3><p class="sub small">Average annual loss by scenario, today</p><div class="chart" id="aleChart"></div></div>
      <div class="card"><h3>Loss avoided vs. cost, per year</h3><div class="chart" id="ctlChart"></div></div>
    </div>
  </section>

  <section>
    <div class="card">
      <h3>How bad could a year get?</h3>
      <p class="sub small">Loss exceedance: the chance that a year's total loss reaches at least each amount. Down and to the left = smaller, rarer losses.</p>
      <div class="seg" id="lecSeg" role="group" aria-label="Choose scenario"></div>
      <div class="chart" id="lecChart"></div>
    </div>
  </section>

  <section>
    <div class="section-head"><h2>The Square terminal decision</h2><p class="sub small" id="squareSub"></p></div>
    <div class="card decision">
      <h3>Break-even share of chain-wide card breaches</h3>
      <p class="sub small">The upgrade pays for itself only if at least this share of card breaches would hit every store at once (POS malware / back-office).</p>
      <div id="decisionChart"></div>
      <div class="tablewrap"><table id="critTable"></table></div>
      <p class="muted small" style="margin:10px 0 0">Each Criterion C outcome applies with and without the upgrade. An acquirer-led investigation is costed at $0. Square is not a PCI-listed validated P2PE solution, so its effect on the chain-wide share is an analyst estimate and PCI scope reduction can't be assumed.</p>
      <details class="tv"><summary>Other open questions (fragility)</summary><div class="tablewrap"><table id="fragTable"></table></div></details>
      <details class="tv"><summary>Card-brand charge detail</summary><div class="tablewrap"><table id="cardTable"></table></div></details>
    </div>
  </section>

  <section>
    <div class="section-head"><h2>How sensitive is this?</h2></div>
    <div class="grid g-2">
      <div class="card"><h3>Judgment inputs halved or doubled</h3><p class="sub small">Combined expected loss per year; centre line = base case</p><div class="chart" id="tornado"></div></div>
      <div class="card"><h3>Control effectiveness 50% lower / higher</h3><p class="sub small">ROSI if each control works half as well, as modelled, or 50% better</p><div class="tablewrap"><table id="effTable"></table></div></div>
    </div>
  </section>

  <section>
    <div class="section-head"><h2>Inputs</h2></div>
    <div class="grid g-2">
      <div class="card"><h3>Analyst estimates</h3><p class="sub small">Labelled judgment calls in the assumptions file</p><ul class="plain" id="estList"></ul></div>
      <div class="card"><h3>Inputs without a citation</h3><ul class="plain" id="missList"></ul>
        <h3 style="margin-top:16px">Scenario detail</h3><div class="tablewrap"><table id="scenTable"></table></div></div>
    </div>
  </section>

  <footer id="footer"></footer>
</div>
<div class="tooltip" id="tt" role="status" aria-live="polite"></div>

<script>
"use strict";
const DATA = /*__DATA__*/null;

/* ---------- helpers ---------- */
const $ = (id) => document.getElementById(id);
function el(tag, attrs, text) {
  const e = document.createElement(tag);
  if (attrs) for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v; else if (k === "style") e.style.cssText = v; else e.setAttribute(k, v);
  }
  if (text !== undefined && text !== null) e.textContent = text;
  return e;
}
const SVGNS = "http://www.w3.org/2000/svg";
function sv(tag, attrs, text) {
  const e = document.createElementNS(SVGNS, tag);
  if (attrs) for (const [k, v] of Object.entries(attrs)) {
    // theme colours go through CSS so they follow light/dark switches without a redraw
    if (typeof v === "string" && v.startsWith("var(")) e.style.setProperty(k, v); else e.setAttribute(k, v);
  }
  if (text !== undefined) e.textContent = text;
  return e;
}
const isNum = (v) => typeof v === "number" && isFinite(v);
function money(v, compact) {
  if (!isNum(v)) return "–";
  const a = Math.abs(v), s = v < 0 ? "−" : "";
  if (compact && a >= 1e6) return s + "$" + (a / 1e6).toFixed(a >= 1e7 ? 0 : 2).replace(/\.?0+$/, "") + "M";
  if (compact && a >= 1e4) return s + "$" + (a / 1e3).toFixed(0) + "K";
  return s + "$" + Math.round(a).toLocaleString("en-US");
}
function pct(v, d = 1) { return isNum(v) ? (v * 100).toFixed(d) + "%" : "–"; }
function rosiTxt(v) { return isNum(v) ? (v < 0 ? "−" : "") + Math.round(Math.abs(v) * 100).toLocaleString("en-US") + "%" : "–"; }
function short(label) {
  const s = (DATA.control_labels && DATA.control_labels[label]) || label;
  return s.charAt(0).toUpperCase() + s.slice(1);
}
function scenShort(label) { return label.split(" on ")[0].split(" /")[0]; }

/* ---------- tooltip ---------- */
const tt = $("tt");
function showTip(evt, title, rows) {
  tt.replaceChildren();
  if (title) tt.appendChild(el("div", { class: "tt-title" }, title));
  for (const r of rows) {
    const row = el("div", { class: "tt-row" });
    if (r.color) row.appendChild(el("span", { class: "tt-key", style: "background:" + r.color }));
    row.appendChild(el("strong", null, r.value));
    row.appendChild(el("span", null, r.label));
    tt.appendChild(row);
  }
  let x, y;
  if (evt && "clientX" in evt && evt.clientX) { x = evt.clientX; y = evt.clientY; }
  else { const b = evt.target.getBoundingClientRect(); x = b.left + b.width / 2; y = b.top; }
  tt.style.opacity = "1";
  const w = tt.offsetWidth, h = tt.offsetHeight;
  let left = x + 14, top = y - h - 10;
  if (left + w > window.innerWidth - 8) left = x - w - 14;
  if (left < 8) left = 8;
  if (top < 8) top = y + 16;
  tt.style.left = left + "px"; tt.style.top = top + "px";
}
function hideTip() { tt.style.opacity = "0"; }
function hoverable(node, fn) {
  node.tabIndex = 0;
  node.addEventListener("pointermove", (e) => fn(e));
  node.addEventListener("focus", (e) => fn(e));
  node.addEventListener("pointerleave", hideTip);
  node.addEventListener("blur", hideTip);
}

function table(node, head, body, opts = {}) {
  node.replaceChildren();
  const thead = el("thead"), tr = el("tr");
  head.forEach((h, i) => tr.appendChild(el("th", { class: opts.num && opts.num.includes(i) ? "num" : "" }, h)));
  thead.appendChild(tr); node.appendChild(thead);
  const tb = el("tbody");
  for (const row of body) {
    const r = el("tr", row.total ? { class: "total" } : null);
    row.cells.forEach((c, i) => {
      const td = el("td", { class: opts.num && opts.num.includes(i) ? "num" : "" });
      if (c && typeof c === "object") { td.textContent = c.text; if (c.cls) td.classList.add(c.cls); }
      else td.textContent = c;
      r.appendChild(td);
    });
    tb.appendChild(r);
  }
  node.appendChild(tb);
}
function tableView(parent, head, body, num) {
  const d = el("details", { class: "tv" });
  d.appendChild(el("summary", null, "Show as table"));
  const w = el("div", { class: "tablewrap" }), t = el("table");
  w.appendChild(t); d.appendChild(w); parent.appendChild(d);
  table(t, head, body, { num });
}

/* ---------- header & hero ---------- */
const M = DATA.meta, C = DATA.combined;
const ctlRows = DATA.controls.filter((r) => !r.control.startsWith("ALL"));
const allCtl = DATA.controls.find((r) => r.control.startsWith("ALL"));
$("subtitle").textContent = `FAIR Monte Carlo · ${M.iterations.toLocaleString("en-US")} simulated years per scenario · seed ${M.seed} · generated ${M.generated}`;

(function hero() {
  const row = $("heroRow");
  const h = el("div", { class: "card" });
  h.appendChild(el("div", { class: "hero-label" }, "Expected cyber loss per year, today"));
  h.appendChild(el("div", { class: "hero-value" }, money(C.ale)));
  const after = el("div", { class: "hero-after" });
  after.append("With all three controls: ");
  after.appendChild(el("strong", null, money(allCtl.ale_after)));
  after.append(` (−${money(allCtl.risk_reduction_per_year)} a year for ${money(allCtl.annualized_cost)})`);
  h.appendChild(after);
  if (DATA.context) h.appendChild(el("p", { class: "muted small", style: "margin:10px 0 0" },
    `About ${pct(C.ale / DATA.context.sales)} of in-store sales (${money(DATA.context.sales, true)}/yr) and ${pct(C.ale / DATA.context.gross_profit)} of gross profit.`));
  row.appendChild(h);
  const tiles = [
    ["Chance of at least one incident a year", pct(C.prob_at_least_one_event, 0), null],
    ["A bad year (1 in 20)", money(C.p95, true), `→ ${money(allCtl.p95_after, true)} with controls`],
    ["A very bad year (1 in 100)", money(C.p99, true), `→ ${money(allCtl.p99_after, true)} with controls`],
    ["ROSI, all three controls", rosiTxt(allCtl.rosi), `${money(allCtl.annualized_cost)} per year`],
  ];
  const wrap = el("div", { class: "tiles" });
  for (const [l, v, d] of tiles) {
    const t = el("div", { class: "card tile" });
    t.appendChild(el("div", { class: "label" }, l));
    t.appendChild(el("div", { class: "value" }, v));
    if (d) t.appendChild(el("div", { class: "delta" }, d));
    wrap.appendChild(t);
  }
  const holder = el("div", { style: "grid-column: span 2; min-width:0" });
  holder.appendChild(wrap);
  row.appendChild(holder);
  if (window.matchMedia("(max-width: 860px)").matches) holder.style.gridColumn = "auto";
})();

/* ---------- verdict cards ---------- */
const ICON_OK = '<svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="9" fill="currentColor" opacity=".14"/><path d="M6 10.4l2.6 2.6L14.2 7" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
const ICON_NO = '<svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="9" fill="currentColor" opacity=".14"/><path d="M7 7l6 6M13 7l-6 6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';
(function verdicts() {
  const box = $("verdicts");
  for (const r of ctlRows) {
    const good = r.rosi > 0;
    const c = el("div", { class: "card verdict" });
    const st = el("div", { class: "status " + (good ? "good" : "bad") });
    st.innerHTML = good ? ICON_OK : ICON_NO;  // static icon markup only
    st.appendChild(el("span", null, good ? "Pays for itself" : "Doesn't pay for itself"));
    c.appendChild(st);
    c.appendChild(el("h3", { style: "margin:0" }, short(r.control)));
    const ro = el("div");
    ro.appendChild(el("span", { class: "rosi" }, rosiTxt(r.rosi)));
    ro.appendChild(el("span", { class: "muted small" }, " ROSI"));
    c.appendChild(ro);
    const kv = el("div", { class: "kv" });
    [["Loss avoided / yr", money(r.risk_reduction_per_year)], ["Cost / yr", money(r.annualized_cost)],
     ["Expected loss", `${money(r.ale_before, true)} → ${money(r.ale_after, true)}`],
     ["Must remove to break even", pct(r.break_even_reduction)]].forEach(([k, v]) => {
      kv.appendChild(el("span", null, k)); kv.appendChild(el("span", null, v));
    });
    c.appendChild(kv);
    c.appendChild(el("p", null, scenShort(r.scenario)));
    box.appendChild(c);
  }
})();

/* ---------- horizontal bar charts (HTML) ---------- */
function hbars(node, items, series, valueFmt) {
  node.replaceChildren();
  if (series.length > 1) {
    const lg = el("div", { class: "legend" });
    for (const s of series) {
      const k = el("span", { class: "key" });
      k.appendChild(el("span", { class: "sw", style: "background:var(" + s.color + ")" }));
      k.appendChild(el("span", null, s.label));
      lg.appendChild(k);
    }
    node.appendChild(lg);
  }
  const max = Math.max(...items.flatMap((it) => series.map((s) => it[s.key] || 0)));
  const box = el("div", { class: "hbars" });
  for (const it of items) {
    const row = el("div", { class: "hrow", "aria-label": it.label });
    row.appendChild(el("div", { class: "name" }, it.label));
    const bars = el("div", { class: "bars" });
    for (const s of series) {
      const tr = el("div", { class: "btrack" });
      const w = max > 0 ? Math.max(0.4, 100 * (it[s.key] || 0) / max) : 0;
      tr.appendChild(el("div", { class: "bar", style: `width:calc((100% - 96px) * ${(w / 100).toFixed(4)});background:var(${s.color})` }));
      tr.appendChild(el("span", { class: "bval" }, valueFmt(it[s.key], it, s)));
      bars.appendChild(tr);
    }
    row.appendChild(bars);
    hoverable(row, (e) => showTip(e, it.label, it.tip));
    box.appendChild(row);
  }
  node.appendChild(box);
}

(function aleChart() {
  const items = DATA.scenarios.map((s) => ({
    label: scenShort(s.scenario), ale: s.ale,
    tip: [
      { value: money(s.ale), label: "expected loss / yr" },
      { value: pct(s.share_of_total_ale), label: "of total" },
      { value: pct(s.prob_at_least_one_event), label: "chance of ≥1 incident / yr" },
      { value: money(s.avg_cost_per_event), label: "average cost per incident" },
      { value: money(s.p95), label: "1-in-20 year" },
    ],
  }));
  hbars($("aleChart"), items, [{ key: "ale", label: "Expected loss", color: "--series-1" }],
    (v, it) => `${money(v)} · ${pct(v / C.ale, 0)}`);
  tableView($("aleChart"), ["Scenario", "Expected loss / yr", "Share", "P(≥1 / yr)", "Avg per incident", "1-in-20", "1-in-100"],
    DATA.scenarios.map((s) => ({ cells: [scenShort(s.scenario), money(s.ale), pct(s.share_of_total_ale), pct(s.prob_at_least_one_event), money(s.avg_cost_per_event), money(s.p95), money(s.p99)] }))
      .concat([{ total: true, cells: ["All three", money(C.ale), "100%", pct(C.prob_at_least_one_event), "", money(C.p95), money(C.p99)] }]),
    [1, 2, 3, 4, 5, 6]);
})();

(function ctlChart() {
  const items = ctlRows.map((r) => ({
    label: short(r.control), avoided: r.risk_reduction_per_year, cost: r.annualized_cost,
    tip: [
      { value: money(r.risk_reduction_per_year), label: "loss avoided / yr", color: "var(--series-1)" },
      { value: money(r.annualized_cost), label: "cost / yr", color: "var(--series-2)" },
      { value: rosiTxt(r.rosi), label: "ROSI" },
    ],
  }));
  hbars($("ctlChart"), items, [
    { key: "avoided", label: "Loss avoided / yr", color: "--series-1" },
    { key: "cost", label: "Cost / yr", color: "--series-2" },
  ], (v) => money(v));
  tableView($("ctlChart"), ["Control", "Loss before → after", "Avoided / yr", "Cost / yr", "ROSI", "Break-even"],
    DATA.controls.map((r) => ({ total: r.control.startsWith("ALL"), cells: [
      r.control.startsWith("ALL") ? "All three together" : short(r.control),
      `${money(r.ale_before)} → ${money(r.ale_after)}`, money(r.risk_reduction_per_year), money(r.annualized_cost),
      { text: rosiTxt(r.rosi), cls: r.rosi > 0 ? "pos" : "neg" }, pct(r.break_even_reduction)] })),
    [1, 2, 3, 4, 5]);
})();

/* ---------- loss exceedance curve (SVG) ---------- */
let lecKey = DATA.lec[0].key;
function niceMax(v) {
  const steps = [0.01, 0.02, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.8, 1];
  return steps.find((s) => s >= v * 1.05) || 1;
}
function drawLec() {
  const view = DATA.lec.find((v) => v.key === lecKey);
  const node = $("lecChart");
  node.replaceChildren();
  const lg = el("div", { class: "legend" });
  [[view.after_label, "--series-1", false], ["Today", "--baseline", true]].forEach(([l, c, dash]) => {
    const k = el("span", { class: "key" });
    k.appendChild(el("span", { class: "ln" + (dash ? " dash" : ""), style: "background:var(" + c + ")" }));
    k.appendChild(el("span", null, l));
    lg.appendChild(k);
  });
  node.appendChild(lg);

  const W = Math.max(300, node.clientWidth), H = Math.round(Math.min(380, Math.max(240, W * 0.42)));
  const m = { l: 46, r: 16, t: 10, b: 30 };
  const iw = W - m.l - m.r, ih = H - m.t - m.b;
  const xs = view.x, x0 = Math.log10(xs[0]), x1 = Math.log10(xs[xs.length - 1]);
  const ymax = niceMax(Math.max(view.today[0], view.after[0]));
  const X = (v) => m.l + (Math.log10(v) - x0) / (x1 - x0) * iw;
  const Y = (p) => m.t + ih - (p / ymax) * ih;
  const svg = sv("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img",
    "aria-label": `Loss exceedance curve, ${view.label}: today versus ${view.after_label}` });

  const yt = 4;
  for (let i = 0; i <= yt; i++) {
    const p = ymax * i / yt, y = Y(p);
    svg.appendChild(sv("line", { x1: m.l, x2: W - m.r, y1: y, y2: y, stroke: "var(--grid)", "stroke-width": 1 }));
    svg.appendChild(sv("text", { x: m.l - 8, y: y + 4, "text-anchor": "end", class: "axis-text" }, (p * 100).toFixed(ymax < 0.05 ? 1 : 0) + "%"));
  }
  const ticks = [1e3, 3e3, 1e4, 3e4, 1e5, 3e5, 1e6, 3e6, 1e7].filter((t) => t >= xs[0] && t <= xs[xs.length - 1]);
  for (const t of ticks) {
    svg.appendChild(sv("text", { x: X(t), y: H - 8, "text-anchor": "middle", class: "axis-text" }, t >= 1e6 ? `$${t / 1e6}M` : `$${t / 1e3}K`));
  }
  svg.appendChild(sv("line", { x1: m.l, x2: W - m.r, y1: Y(0), y2: Y(0), stroke: "var(--axis)", "stroke-width": 1 }));

  const path = (arr) => arr.map((p, i) => `${i ? "L" : "M"}${X(xs[i]).toFixed(1)},${Y(p).toFixed(1)}`).join("");
  const area = sv("path", { d: path(view.after) + `L${X(xs[xs.length - 1])},${Y(0)}L${X(xs[0])},${Y(0)}Z`, fill: "var(--series-1)", opacity: 0.1 });
  svg.appendChild(area);
  svg.appendChild(sv("path", { d: path(view.today), fill: "none", stroke: "var(--baseline)", "stroke-width": 2, "stroke-dasharray": "5 4", "stroke-linejoin": "round", "stroke-linecap": "round" }));
  svg.appendChild(sv("path", { d: path(view.after), fill: "none", stroke: "var(--series-1)", "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }));

  const cross = sv("line", { y1: m.t, y2: m.t + ih, stroke: "var(--axis)", "stroke-width": 1, opacity: 0 });
  const dA = sv("circle", { r: 4.5, fill: "var(--series-1)", stroke: "var(--surface-1)", "stroke-width": 2, opacity: 0 });
  const dT = sv("circle", { r: 4.5, fill: "var(--baseline)", stroke: "var(--surface-1)", "stroke-width": 2, opacity: 0 });
  svg.append(cross, dT, dA);
  const hit = sv("rect", { x: m.l, y: m.t, width: iw, height: ih, fill: "transparent", tabindex: 0 });
  let idx = Math.round(xs.length * 0.6);
  function at(i, e) {
    idx = Math.max(0, Math.min(xs.length - 1, i));
    const x = X(xs[idx]);
    cross.setAttribute("x1", x); cross.setAttribute("x2", x); cross.setAttribute("opacity", 1);
    dA.setAttribute("cx", x); dA.setAttribute("cy", Y(view.after[idx])); dA.setAttribute("opacity", 1);
    dT.setAttribute("cx", x); dT.setAttribute("cy", Y(view.today[idx])); dT.setAttribute("opacity", 1);
    const ev = e && e.clientX ? e : { clientX: svg.getBoundingClientRect().left + x, clientY: svg.getBoundingClientRect().top + Y(view.today[idx]) };
    showTip(ev, `Annual loss of ${money(xs[idx], true)} or more`, [
      { value: pct(view.after[idx]), label: view.after_label, color: "var(--series-1)" },
      { value: pct(view.today[idx]), label: "Today", color: "var(--baseline)" },
    ]);
  }
  hit.addEventListener("pointermove", (e) => {
    const r = svg.getBoundingClientRect(), px = e.clientX - r.left;
    const lv = x0 + (px - m.l) / iw * (x1 - x0);
    let best = 0, bd = Infinity;
    xs.forEach((v, i) => { const d = Math.abs(Math.log10(v) - lv); if (d < bd) { bd = d; best = i; } });
    at(best, e);
  });
  hit.addEventListener("focus", () => at(idx));
  hit.addEventListener("keydown", (e) => {
    if (e.key === "ArrowRight") { at(idx + 4); e.preventDefault(); }
    if (e.key === "ArrowLeft") { at(idx - 4); e.preventDefault(); }
  });
  const off = () => { hideTip(); [cross, dA, dT].forEach((n) => n.setAttribute("opacity", 0)); };
  hit.addEventListener("pointerleave", off); hit.addEventListener("blur", off);
  svg.appendChild(hit);
  node.appendChild(svg);

  const marks = [1e4, 5e4, 1e5, 2.5e5, 5e5, 1e6].filter((t) => t >= xs[0] && t <= xs[xs.length - 1]);
  const near = (t) => xs.reduce((b, v, i) => Math.abs(Math.log(v / t)) < Math.abs(Math.log(xs[b] / t)) ? i : b, 0);
  tableView(node, ["Annual loss of at least", "Today", view.after_label],
    marks.map((t) => { const i = near(t); return { cells: [money(t, true), pct(view.today[i]), pct(view.after[i])] }; }), [1, 2]);
}
(function lecSeg() {
  const seg = $("lecSeg");
  for (const v of DATA.lec) {
    const b = el("button", { type: "button", "aria-pressed": String(v.key === lecKey) }, v.key === "combined" ? "All three" : scenShort(v.label));
    b.addEventListener("click", () => {
      lecKey = v.key;
      seg.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", "false"));
      b.setAttribute("aria-pressed", "true");
      drawLec();
    });
    seg.appendChild(b);
  }
})();

/* ---------- Square decision strip ---------- */
function drawDecision() {
  const node = $("decisionChart");
  node.replaceChildren();
  const be = DATA.break_even, cc = DATA.crit_c;
  if (!be) return;
  const W = Math.max(300, node.clientWidth), narrow = W < 600;
  const axisY = narrow ? 104 : 78, H = axisY + 90;
  const m = { l: 12, r: 12 }, iw = W - m.l - m.r;
  const X = (p) => m.l + p * iw;
  const svg = sv("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img",
    "aria-label": `Square pays for itself only above ${pct(be.break_even_chain_wide_share)} chain-wide; modelled status quo ${pct(be.modelled_chain_wide_share, 0)}` });
  const bes = cc.map((r) => r.break_even_chain_wide_share).filter(isNum);
  const lo = Math.min(...bes, be.break_even_chain_wide_share), hi = Math.max(...bes, be.break_even_chain_wide_share);
  // pays-off zone (right of threshold)
  svg.appendChild(sv("rect", { x: X(be.break_even_chain_wide_share), y: axisY - 16, width: X(1) - X(be.break_even_chain_wide_share), height: 32, fill: "var(--good)", opacity: 0.12, rx: 4 }));
  svg.appendChild(sv("rect", { x: X(0), y: axisY - 16, width: X(be.break_even_chain_wide_share) - X(0), height: 32, fill: "var(--critical)", opacity: 0.07, rx: 4 }));
  svg.appendChild(sv("line", { x1: X(0), x2: X(1), y1: axisY, y2: axisY, stroke: "var(--axis)", "stroke-width": 1 }));
  // Criterion C range: bracket under the axis
  const by = axisY + 46;
  svg.appendChild(sv("path", { d: `M${X(lo)},${by - 5}V${by}H${X(hi)}V${by - 5}`, fill: "none", stroke: "var(--text-muted)", "stroke-width": 1 }));
  bes.forEach((b) => svg.appendChild(sv("line", { x1: X(b), x2: X(b), y1: axisY - 16, y2: axisY + 16, stroke: "var(--text-muted)", "stroke-width": 1, "stroke-dasharray": "2 3" })));
  [0, 0.25, 0.5, 0.75, 1].forEach((p) => {
    svg.appendChild(sv("line", { x1: X(p), x2: X(p), y1: axisY + 16, y2: axisY + 21, stroke: "var(--axis)" }));
    svg.appendChild(sv("text", { x: X(p), y: axisY + 34, "text-anchor": p === 0 ? "start" : p === 1 ? "end" : "middle", class: "axis-text" }, (p * 100) + "%"));
  });
  // threshold line
  const tx = X(be.break_even_chain_wide_share);
  svg.appendChild(sv("line", { x1: tx, x2: tx, y1: axisY - 24, y2: axisY + 16, stroke: "var(--text-primary)", "stroke-width": 2 }));
  svg.appendChild(sv("text", { x: tx, y: axisY - 30, "text-anchor": "middle", fill: "var(--text-primary)", "font-size": 13, "font-weight": 650 }, `Break-even ≈ ${Math.round(be.break_even_chain_wide_share * 100)}%`));
  svg.appendChild(sv("text", { x: X((lo + hi) / 2), y: by + 16, "text-anchor": "middle", class: "axis-text" }, `${Math.round(lo * 100)}–${Math.round(hi * 100)}% across Criterion C outcomes`));
  // status quo marker + encrypting POS marker
  const sq = be.modelled_chain_wide_share;
  svg.appendChild(sv("circle", { cx: X(sq), cy: axisY, r: 6, fill: "var(--series-2)", stroke: "var(--surface-1)", "stroke-width": 2 }));
  // on narrow screens the status-quo label sits one row higher, with a leader line
  const sqY = narrow ? axisY - 46 : axisY - 24;
  if (narrow) svg.appendChild(sv("line", { x1: X(sq), x2: X(sq), y1: sqY + 5, y2: axisY - 7, stroke: "var(--text-muted)", "stroke-width": 1 }));
  svg.appendChild(sv("text", { x: X(sq), y: sqY, "text-anchor": "middle", fill: "var(--text-secondary)", "font-size": 12 }, `Status quo ${Math.round(sq * 100)}%`));
  svg.appendChild(sv("circle", { cx: X(0) + 6, cy: axisY, r: 6, fill: "var(--baseline)", stroke: "var(--surface-1)", "stroke-width": 2 }));
  svg.appendChild(sv("text", { x: X(0), y: 14, "text-anchor": "start", fill: "var(--text-muted)", "font-size": 12 }, "0% = current POS already encrypts"));
  svg.appendChild(sv("text", { x: X(1), y: narrow ? 32 : 14, "text-anchor": "end", fill: "var(--good-text)", "font-size": 12, "font-weight": 600 }, "Pays for itself →"));
  node.appendChild(svg);
}
(function decisionTables() {
  const be = DATA.break_even;
  if (be) $("squareSub").textContent = `ROSI ranges from ${rosiTxt(be.rosi_all_single_store)} (every breach single-store) to ${rosiTxt(be.rosi_all_chain_wide)} (every breach chain-wide).`;
  if (DATA.crit_c.length) {
    const sq = DATA.crit_c[0].status_quo_chain_wide_share;
    table($("critTable"), ["§10.5 Criterion C outcome", `ROSI, status quo (${Math.round(sq * 100)}% chain-wide)`, "ROSI, POS already encrypts (0%)", "Break-even share"],
      DATA.crit_c.map((r) => ({ cells: [r.criterion_c_outcome,
        { text: rosiTxt(r.rosi_status_quo), cls: r.rosi_status_quo > 0 ? "pos" : "neg" },
        { text: rosiTxt(r.rosi_pos_already_encrypts), cls: r.rosi_pos_already_encrypts > 0 ? "pos" : "neg" },
        isNum(r.break_even_chain_wide_share) ? pct(r.break_even_chain_wide_share) : "never"] })), { num: [1, 2, 3] });
  }
  if (DATA.fragility.length) table($("fragTable"), ["Case", "Card-breach loss / yr", "P(card-brand charge) / incident", "Avoided / yr", "ROSI"],
    DATA.fragility.map((r) => ({ cells: [r.case, money(r.scenario_ale), pct(r.p_brand_charge_per_event), money(r.control_loss_avoided),
      { text: rosiTxt(r.control_rosi), cls: r.control_rosi > 0 ? "pos" : "neg" }] })), { num: [1, 2, 3, 4] });
  if (DATA.card.length) {
    const fmt = { pct: (v) => pct(v), pct2: (v) => pct(v, 2), int: (v) => isNum(v) ? Math.round(v).toLocaleString("en-US") : "–", money: (v) => money(v) };
    table($("cardTable"), [""].concat(DATA.card.map((c) => c.case)),
      DATA.card_rows.filter(([, k]) => DATA.card.some((c) => isNum(c[k])))
        .map(([label, k, f]) => ({ cells: [label].concat(DATA.card.map((c) => fmt[f](c[k]))) })),
      { num: DATA.card.map((_, i) => i + 1) });
  }
})();

/* ---------- tornado ---------- */
function drawTornado() {
  const node = $("tornado");
  node.replaceChildren();
  const by = {};
  for (const r of DATA.sens) (by[r.input] = by[r.input] || []).push(r);
  const items = Object.entries(by).map(([input, rs]) => {
    const base = rs[0].combined_ale_base;
    const lo = rs.reduce((a, r) => r.combined_ale < a.combined_ale ? r : a);
    const hi = rs.reduce((a, r) => r.combined_ale > a.combined_ale ? r : a);
    return { input, base, lo, hi, span: hi.combined_ale - lo.combined_ale };
  }).sort((a, b) => b.span - a.span);
  const base = items.length ? items[0].base : 0;
  const maxd = Math.max(...items.map((it) => Math.max(base - it.lo.combined_ale, it.hi.combined_ale - base)), 1);
  const lg = el("div", { class: "legend" });
  [["Lower expected loss", "--div-low"], ["Higher expected loss", "--div-high"]].forEach(([l, c]) => {
    const k = el("span", { class: "key" });
    k.appendChild(el("span", { class: "sw", style: "background:var(" + c + ")" }));
    k.appendChild(el("span", null, l)); lg.appendChild(k);
  });
  node.appendChild(lg);
  const box = el("div", { class: "tornado" });
  for (const it of items) {
    const row = el("div", { class: "trow", "aria-label": it.input });
    row.appendChild(el("div", { class: "hrow name", style: "display:block" }, it.input));
    const tr = el("div", { class: "ttrack" });
    const narrow = node.clientWidth < 520;
    const half = 50, scale = (narrow ? 20 : 34) / maxd;  // leave room for labels
    const xl = (r) => narrow ? money(r.combined_ale, true) : `${money(r.combined_ale, true)} (×${r.factor})`;
    tr.appendChild(el("div", { class: "mid", style: `left:${half}%` }));
    const eps = base * 0.001;  // changes under 0.1% count as no change
    const dl = base - it.lo.combined_ale, dh = it.hi.combined_ale - base;
    if (dl > eps) {
      tr.appendChild(el("div", { class: "tb lo", style: `right:${half}%;width:${dl * scale}%` }));
      tr.appendChild(el("span", { class: "tl", style: `right:calc(${half + dl * scale}% + 6px)` }, xl(it.lo)));
    }
    if (dh > eps) {
      tr.appendChild(el("div", { class: "tb hi", style: `left:${half}%;width:${dh * scale}%` }));
      tr.appendChild(el("span", { class: "tl", style: `left:calc(${half + dh * scale}% + 6px)` }, xl(it.hi)));
    }
    if (dl <= eps && dh <= eps) tr.appendChild(el("span", { class: "tl", style: `left:calc(${half}% + 6px)` }, "no change"));
    row.appendChild(tr);
    const tip = [
      { value: money(it.lo.combined_ale), label: `input ×${it.lo.factor}`, color: "var(--div-low)" },
      { value: money(it.hi.combined_ale), label: `input ×${it.hi.factor}`, color: "var(--div-high)" },
      { value: money(base), label: "base case" },
    ];
    if (isNum(it.lo.control_rosi)) tip.push({ value: `${rosiTxt(it.lo.control_rosi)} / ${rosiTxt(it.hi.control_rosi)}`, label: "ROSI of its control" });
    hoverable(row, (e) => showTip(e, it.input, tip));
    box.appendChild(row);
  }
  node.appendChild(box);
  tableView(node, ["Input", "Change", "Its scenario's loss", "Combined loss", "Combined 1-in-20", "ROSI of its control"],
    DATA.sens.map((r) => ({ cells: [r.input, "×" + r.factor, `${money(r.scenario_ale_base)} → ${money(r.scenario_ale)}`,
      money(r.combined_ale), money(r.combined_p95), rosiTxt(r.control_rosi)] })), [2, 3, 4, 5]);
}

(function effTable() {
  const by = {};
  for (const r of DATA.eff_sens) (by[r.control] = by[r.control] || {})[r.effectiveness_factor] = r;
  table($("effTable"), ["Control", "50% lower", "As modelled", "50% higher"],
    Object.entries(by).map(([c, f]) => ({ cells: [short(c)].concat([0.5, 1, 1.5].map((k) => f[k]
      ? { text: rosiTxt(f[k].rosi) + (f[k].capped_at_100pct ? "*" : ""), cls: f[k].rosi > 0 ? "pos" : "neg" } : "–")) })),
    { num: [1, 2, 3] });
  if (DATA.eff_sens.some((r) => r.capped_at_100pct)) $("effTable").after(el("p", { class: "muted small", style: "margin:8px 0 0" }, "* capped at removing 100% of the targeted input."));
})();

/* ---------- inputs ---------- */
(function inputs() {
  const pretty = (p) => p.replace(/^controls\./, "control: ").replace(/\.effect -> /, " → ").replace(/_/g, " ");
  const est = $("estList");
  DATA.estimates.forEach((p) => { const li = el("li"); li.appendChild(el("code", null, pretty(p))); est.appendChild(li); });
  const ms = $("missList");
  if (!DATA.missing.length) ms.appendChild(el("li", null, "None. Every input is sourced or a labelled analyst estimate."));
  DATA.missing.forEach((p) => { const li = el("li"); li.appendChild(el("code", null, pretty(p))); ms.appendChild(li); });
  table($("scenTable"), ["Scenario", "Incidents / yr", "Avg per incident", "1-in-100 yr"],
    DATA.scenarios.map((s) => ({ cells: [scenShort(s.scenario), s.mean_loss_events_per_year.toFixed(3), money(s.avg_cost_per_event), money(s.p99)] })),
    { num: [1, 2, 3] });
  $("footer").textContent = `Generated by run_analysis.py from ${M.assumptions} on ${M.generated}. ${M.iterations.toLocaleString("en-US")} simulated years per scenario, seed ${M.seed}. Full tables: outputs/results.md.`;
})();

/* ---------- theme & responsive redraw ---------- */
(function theme() {
  const root = document.documentElement, btn = $("themeBtn");
  let saved = null;
  try { saved = localStorage.getItem("fair-theme"); } catch (e) { /* storage unavailable */ }
  if (saved === "light" || saved === "dark") root.setAttribute("data-theme", saved);
  const current = () => root.getAttribute("data-theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  const label = () => { btn.textContent = current() === "dark" ? "Light theme" : "Dark theme"; };
  label();
  btn.addEventListener("click", () => {
    const next = current() === "dark" ? "light" : "dark";
    root.setAttribute("data-theme", next);
    try { localStorage.setItem("fair-theme", next); } catch (e) { /* ignore */ }
    label(); redraw();
  });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { label(); redraw(); });
})();
function redraw() { drawLec(); drawDecision(); drawTornado(); }
redraw();
let rt;
window.addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(redraw, 120); });
</script>
</body>
</html>
"""
