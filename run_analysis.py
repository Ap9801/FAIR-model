"""Run the full analysis: scenarios, combined portfolio, controls, ROSI, sensitivity.

Usage:
    python run_analysis.py                       # uses assumptions.yaml
    python run_analysis.py --assumptions my.yaml --iterations 200000 --out outputs

Writes to the output folder:
    scenario_summary.csv        ALE, percentiles, event frequency per scenario + combined
    loss_breakdown.csv          average annual loss by loss component
    control_roi.csv             before/after, annual cost, ROSI, break-even per control
    sensitivity_key_inputs.csv  ALE when each frequency (and the non-chip share) is halved / doubled
    card_brand_stats.csv        cards exposed and card-brand trigger probabilities
    sensitivity_effectiveness.csv  ROSI when each control is 50% less / more effective
    lec_baseline.png            loss exceedance curves, today
    lec_controls.png            loss exceedance curves, today vs. with each control
    control_value.png           annual loss avoided vs. annual cost per control
    sensitivity_key_inputs.png  tornado chart of the key-input sensitivity
    results.md                  all of the above as readable tables
"""

from __future__ import annotations

import argparse
import copy
import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.ticker import FuncFormatter, PercentFormatter  # noqa: E402

from fair_model import (  # noqa: E402
    analyst_estimates,
    annualized_cost,
    derived_values,
    exceedance_curve,
    load_assumptions,
    max_effectiveness,
    point_value,
    rosi,
    scale_effectiveness,
    scale_frequency,
    scale_input,
    simulate_scenario,
    summarize,
    uncited_inputs,
)
from report_html import lec_view, write_html_report

# --- Chart styling (validated categorical palette, light surface) -------------
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_2 = "#52514e"
GRID = "#e4e3df"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a"]   # categorical slots 1-3, fixed order
BASELINE = "#8d8c87"                         # neutral for "today" comparisons
SENS_FACTORS = (0.5, 2.0)        # frequency halved / doubled
EFF_FACTORS = (0.5, 1.0, 1.5)    # control effectiveness 50% lower / as modelled / 50% higher

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": GRID, "axes.labelcolor": INK_2, "xtick.color": INK_2, "ytick.color": INK_2,
    "text.color": INK, "font.size": 10, "axes.titlesize": 11, "axes.titleweight": "bold",
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "grid.color": GRID, "grid.linewidth": 0.8, "legend.frameon": False,
})


def money(x: float) -> str:
    if abs(x) >= 1e6:
        return f"${x / 1e6:,.2f}M"
    return f"${x:,.0f}"


def money_axis(x, _pos=None) -> str:
    if x >= 1e6:
        return f"${x / 1e6:g}M"
    if x >= 1e3:
        return f"${x / 1e3:g}k"
    return f"${x:g}"


def pct(x: float, digits: int = 1) -> str:
    return f"{x * 100:,.{digits}f}%"


def _ctl_row(label, scenario, status, before, after, cost, cost_block=None):
    reduction = before["ale"] - after["ale"]
    cb = cost_block or {}
    return {
        "control": label, "scenario": scenario, "cost_status": status,
        "upfront": cb.get("upfront", float("nan")),
        "amortization_years": cb.get("amortization_years", float("nan")),
        "annual": cb.get("annual", float("nan")),
        "annualized_cost": cost,
        "ale_before": before["ale"], "ale_after": after["ale"],
        "risk_reduction_per_year": reduction,
        "p95_before": before["p95"], "p95_after": after["p95"],
        "p99_before": before["p99"], "p99_after": after["p99"],
        "net_benefit_per_year": reduction - cost,
        "rosi": rosi(before["ale"], after["ale"], cost),
        # share of the scenario's ALE the control must remove to pay for itself
        "break_even_reduction": cost / before["ale"] if before["ale"] else float("nan"),
    }


# ---------------------------------------------------------------------------
def run(assumptions: Path, out: Path, iterations: int | None) -> None:
    cfg = load_assumptions(assumptions)
    if iterations:
        if iterations < 10_000:
            raise SystemExit("--iterations must be at least 10,000")
        cfg["simulation"]["iterations"] = iterations
    n = cfg["simulation"]["iterations"]
    out.mkdir(parents=True, exist_ok=True)
    scen_names = list(cfg["scenarios"])
    controls = cfg.get("controls", {})
    ctl_names = list(controls)

    # ---- Baseline & controls ----------------------------------------------------
    base = {s: simulate_scenario(cfg, s) for s in scen_names}
    combined = sum(r.annual_loss for r in base.values())
    with_ctl = {c: simulate_scenario(cfg, controls[c]["applies_to"], [c]) for c in ctl_names}
    all_ctl = {s: simulate_scenario(cfg, s, ctl_names) for s in scen_names}
    combined_all_ctl = sum(r.annual_loss for r in all_ctl.values())

    # ---- Scenario summary ---------------------------------------------------------
    rows = []
    for s, r in base.items():
        sle = r.event_loss
        rows.append({
            "scenario": r.label,
            "mean_loss_events_per_year": float(r.lef.mean()),
            "prob_at_least_one_event": float((r.events > 0).mean()),
            "avg_cost_per_event": float(sle.mean()) if sle.size else 0.0,
            "p90_cost_per_event": float(np.percentile(sle, 90)) if sle.size else 0.0,
            **summarize(r.annual_loss),
        })
    rows.append({
        "scenario": "COMBINED (all three)",
        "mean_loss_events_per_year": float(sum(r.lef.mean() for r in base.values())),
        "prob_at_least_one_event": float((sum(r.events for r in base.values()) > 0).mean()),
        "avg_cost_per_event": float("nan"), "p90_cost_per_event": float("nan"),
        **summarize(combined),
    })
    total_ale = rows[-1]["ale"]
    for r in rows:
        r["share_of_total_ale"] = r["ale"] / total_ale if total_ale else float("nan")
    write_csv(out / "scenario_summary.csv", rows)

    # ---- Loss breakdown -------------------------------------------------------------
    breakdown = []
    for s, r in base.items():
        total = r.annual_loss.mean()
        for cname, arr in r.component_annual.items():
            breakdown.append({
                "scenario": r.label, "component": r.component_labels[cname],
                "avg_annual_loss": float(arr.mean()),
                "share_of_scenario_ale": float(arr.mean() / total) if total else 0.0,
            })
    write_csv(out / "loss_breakdown.csv", breakdown)

    # ---- Controls & ROSI --------------------------------------------------------------
    ctl_rows = []
    for c in ctl_names:
        ctl = controls[c]
        s = ctl["applies_to"]
        ctl_rows.append(_ctl_row(
            ctl["label"], base[s].label, ctl["cost"].get("cost_status", "placeholder"),
            summarize(base[s].annual_loss), summarize(with_ctl[c].annual_loss),
            annualized_cost(ctl["cost"]), ctl["cost"]))
    if ctl_names:
        statuses = {str(controls[c]["cost"].get("cost_status", "placeholder")) for c in ctl_names}
        ctl_rows.append(_ctl_row(
            "ALL CONTROLS TOGETHER", "COMBINED (all three)",
            "provided" if statuses == {"provided"} else "partly pending",
            summarize(combined), summarize(combined_all_ctl),
            sum(annualized_cost(controls[c]["cost"]) for c in ctl_names)))
    write_csv(out / "control_roi.csv", ctl_rows)

    # ---- Sensitivity of key judgment inputs (halve / double) ----------------------------
    #   every scenario's frequency, plus the card-breach non-chip share (it drives the
    #   Visa chip safe harbor and Mastercard's chip-share reductions)
    cases = [(f"{_short(base[s].label)} frequency", s, None, None) for s in scen_names]
    for s, sc in cfg["scenarios"].items():
        for comp in sc["loss_components"]:
            if comp.get("kind") == "card_brand" and "non_chip_share" in comp["factors"]:
                cases.append((f"{_short(base[s].label)}: non-chip share", s,
                              f"loss.{comp['name']}.factors.non_chip_share", 1.0))
    sens = []
    base_comb = summarize(combined)
    for label, s, path, cap in cases:
        own_ctls = [c for c in ctl_names if controls[c]["applies_to"] == s]
        for k in SENS_FACTORS:
            cfg_k = scale_frequency(cfg, s, k) if path is None else scale_input(cfg, s, path, k, cap)
            r_k = simulate_scenario(cfg_k, s)
            comb_k = combined - base[s].annual_loss + r_k.annual_loss
            row = {
                "input": label, "scenario": base[s].label, "factor": k,
                "scenario_ale_base": float(base[s].annual_loss.mean()),
                "scenario_ale": float(r_k.annual_loss.mean()),
                "combined_ale_base": base_comb["ale"],
                "combined_ale": float(comb_k.mean()),
                "combined_p95": float(np.percentile(comb_k, 95)),
            }
            for c in own_ctls:
                after = simulate_scenario(cfg_k, s, [c]).annual_loss.mean()
                row["control"] = controls[c]["label"]
                row["control_rosi"] = rosi(r_k.annual_loss.mean(), after, annualized_cost(controls[c]["cost"]))
            sens.append(row)
    write_csv(out / "sensitivity_key_inputs.csv", sens)

    # ---- Card-brand charge statistics (today and with each card-breach control) -----------
    cb_rows = []
    for s, r in base.items():
        st = card_brand_stats(r, n)
        if st:
            cb_rows.append({"case": "Today", **st})
            for c in ctl_names:
                if controls[c]["applies_to"] == s:
                    st_c = card_brand_stats(with_ctl[c], n)
                    if st_c:
                        cb_rows.append({"case": f"With {controls[c].get('short_label', c)}", **st_c})
    if cb_rows:
        write_csv(out / "card_brand_stats.csv", cb_rows)

    # ---- Control-effectiveness sensitivity (50% lower / as modelled / 50% higher) --------
    eff_sens = []
    for c in ctl_names:
        s = controls[c]["applies_to"]
        before = base[s].annual_loss.mean()
        cost = annualized_cost(controls[c]["cost"])
        for k in EFF_FACTORS:
            cfg_k = scale_effectiveness(cfg, c, k)
            after = simulate_scenario(cfg_k, s, [c]).annual_loss.mean()
            capped = any(k * max_effectiveness(e["multiplier"], cfg.get("business_profile")) > 1.0
                         for e in controls[c]["effects"])
            eff_sens.append({
                "control": controls[c]["label"], "effectiveness_factor": k,
                "loss_avoided_per_year": float(before - after),
                "share_of_scenario_ale_removed": float((before - after) / before) if before else float("nan"),
                "annualized_cost": cost, "rosi": rosi(before, after, cost),
                "capped_at_100pct": capped,
            })
    write_csv(out / "sensitivity_effectiveness.csv", eff_sens)

    # ---- Fragility of the card-breach control's case ------------------------------------
    fragility = terminal_fragility(cfg, combined, base)
    break_even = chain_wide_break_even(cfg)
    crit_c = criterion_c_comparison(cfg)
    if fragility:
        write_csv(out / "fragility_terminal.csv", fragility)
    if break_even:
        write_csv(out / "break_even_chain_wide.csv", [break_even])
    if crit_c:
        write_csv(out / "criterion_c_comparison.csv", crit_c)

    # ---- Charts & report ----------------------------------------------------------------
    plot_lec_baseline(base, combined, out / "lec_baseline.png")
    plot_lec_controls(cfg, base, with_ctl, combined, combined_all_ctl, out / "lec_controls.png")
    plot_control_value(ctl_rows, out / "control_value.png")
    plot_sensitivity(sens, base_comb["ale"], out / "sensitivity_key_inputs.png")
    missing = uncited_inputs(cfg)
    estimates = analyst_estimates(cfg)
    write_report(cfg, assumptions, n, rows, breakdown, ctl_rows, sens, eff_sens, cb_rows,
                 missing, estimates, out / "results.md", fragility, break_even, crit_c)
    lec_views = [lec_view("combined", "All three scenarios", combined, combined_all_ctl, "With all three controls")]
    for c in ctl_names:
        s = controls[c]["applies_to"]
        lec_views.append(lec_view(c, base[s].label, base[s].annual_loss, with_ctl[c].annual_loss,
                                  "With " + controls[c].get("short_label", controls[c]["label"])))
    write_html_report(out / "report.html", cfg=cfg, assumptions=assumptions, n=n, rows=rows,
                      breakdown=breakdown, ctl_rows=ctl_rows, sens=sens, eff_sens=eff_sens, cb_rows=cb_rows,
                      fragility=fragility, break_even=break_even, crit_c=crit_c, missing=missing,
                      estimates=estimates, ctx=_context(cfg), lec_views=lec_views)
    print_console(rows, ctl_rows, sens, eff_sens, cb_rows, missing, estimates, cfg, out, break_even)


def _card_control(cfg):
    """(scenario, card_brand component index, control) for the card-breach control, or None."""
    found = [(s, i) for s, sc in cfg["scenarios"].items()
             for i, comp in enumerate(sc["loss_components"]) if comp.get("kind") == "card_brand"]
    if not found:
        return None
    s, i = found[0]
    ctls = [c for c, ctl in cfg.get("controls", {}).items() if ctl["applies_to"] == s]
    return (s, i, ctls[0]) if ctls else None


def _set_chain(s, i, p):
    """Mutator: fix the card_brand component's chain_wide_probability at p."""
    def f(x):
        x["scenarios"][s]["loss_components"][i]["factors"]["chain_wide_probability"] = \
            {"dist": "constant", "value": p}
    return f


def _set_pfi(s, p):
    """Mutator: fix the probability in every probability_rule of scenario s at p."""
    def f(x):
        for comp in x["scenarios"][s]["loss_components"]:
            if comp.get("probability_rule"):
                comp["probability_rule"]["probability"] = {"dist": "constant", "value": p}
    return f


def chain_wide_break_even(cfg, mutate=None, tol: float = 0.0005) -> dict | None:
    """Share of card-breach events on the chain-wide path at which the card control's ROSI = 0.

    Bisection on the baseline chain_wide_probability (applied with and without the
    control), after applying `mutate` to a copy of cfg. Every run shares random
    numbers, so ROSI is a near-smooth function of p.
    """
    found = _card_control(cfg)
    if not found:
        return None
    s, i, c = found
    if mutate:
        cfg = copy.deepcopy(cfg)
        mutate(cfg)
    cost = annualized_cost(cfg["controls"][c]["cost"])
    modelled = point_value(cfg["scenarios"][s]["loss_components"][i]["factors"]["chain_wide_probability"])

    def at(p):
        x = copy.deepcopy(cfg)
        x["scenarios"][s]["loss_components"][i]["factors"]["chain_wide_probability"] = \
            {"dist": "constant", "value": p}
        b, a = simulate_scenario(x, s).annual_loss.mean(), simulate_scenario(x, s, [c]).annual_loss.mean()
        return rosi(b, a, cost), b - a

    lo, hi = 0.0, 1.0
    r_lo, r_hi = at(lo)[0], at(hi)[0]
    out = {"control": cfg["controls"][c]["label"], "modelled_chain_wide_share": modelled,
           "annualized_cost": cost, "rosi_all_single_store": r_lo, "rosi_all_chain_wide": r_hi}
    if r_lo >= 0 or r_hi < 0:   # pays off everywhere, or nowhere
        out["break_even_chain_wide_share"] = 0.0 if r_lo >= 0 else float("nan")
        return out
    while hi - lo > tol:
        mid = (lo + hi) / 2
        if at(mid)[0] < 0:
            lo = mid
        else:
            hi = mid
    out["break_even_chain_wide_share"] = (lo + hi) / 2
    return out


def criterion_c_comparison(cfg) -> list[dict]:
    """Card control ROSI and break-even under both Mastercard §10.5 Criterion C outcomes.

    Each outcome applies to the runs with and without the control. Two exposure
    scenarios: the status-quo chain-wide share, and 0 ("current POS already
    encrypts at the reader").
    """
    found = _card_control(cfg)
    if not found:
        return []
    s, i, c = found
    rule = next((comp["probability_rule"] for comp in cfg["scenarios"][s]["loss_components"]
                 if comp.get("probability_rule")), None)
    if rule is None:
        return []
    pr = rule["probability"]
    band = (f"{pr['min']:.0%}–{pr['max']:.0%}" if pr.get("dist") == "pert"
            else f"{point_value(pr):.0%}")
    cost = annualized_cost(cfg["controls"][c]["cost"])
    status_quo = point_value(cfg["scenarios"][s]["loss_components"][i]["factors"]["chain_wide_probability"])

    def rosi_under(*mutators):
        x = copy.deepcopy(cfg)
        for m in mutators:
            m(x)
        b, a = simulate_scenario(x, s).annual_loss.mean(), simulate_scenario(x, s, [c]).annual_loss.mean()
        return rosi(b, a, cost), b - a

    outcomes = [
        (f"As modelled: PFI required {band} of the time when eligible", None),
        ("Criterion C met: acquirer-led investigation when eligible (no PFI)", _set_pfi(s, 0.0)),
        ("Criterion C not met: full PFI every time", _set_pfi(s, 1.0)),
    ]
    rows = []
    for label, m in outcomes:
        ms = [m] if m else []
        r_sq, av_sq = rosi_under(*ms)
        r_enc, av_enc = rosi_under(*ms, _set_chain(s, i, 0.0))
        be = chain_wide_break_even(cfg, m)
        rows.append({
            "criterion_c_outcome": label, "control": cfg["controls"][c]["label"],
            "status_quo_chain_wide_share": status_quo,
            "rosi_status_quo": r_sq, "loss_avoided_status_quo": av_sq,
            "rosi_pos_already_encrypts": r_enc, "loss_avoided_pos_already_encrypts": av_enc,
            "break_even_chain_wide_share": be["break_even_chain_wide_share"],
            "annualized_cost": cost,
        })
    return rows


def terminal_fragility(cfg, combined, base) -> list[dict]:
    """ROSI of the card-breach control under alternative readings of the card-brand rules."""
    found = _card_control(cfg)
    if not found:
        return []
    s, i, c = found
    cost = annualized_cost(cfg["controls"][c]["cost"])
    other = float((combined - base[s].annual_loss).mean())

    def comp_of(x):
        return x["scenarios"][s]["loss_components"][i]

    def mc(x):
        return comp_of(x)["brand_rules"].setdefault("mastercard", {})

    def set_chain(p):
        return lambda x: comp_of(x)["factors"].update(chain_wide_probability={"dist": "constant", "value": p})

    def pfi_always(x):
        for comp in x["scenarios"][s]["loss_components"]:
            if comp.get("probability_rule"):
                comp["probability_rule"]["probability"] = {"dist": "constant", "value": 1.0}

    def none(x):
        return None

    # (label, group, change for the no-control run, change for the with-control run)
    variants = [
        ("As modelled", "base", none, none),
        ("(b) Every incident single-store", "b", set_chain(0.0), set_chain(0.0)),
        ("(b) Every incident chain-wide", "b", set_chain(1.0), set_chain(1.0)),
        ("(d) PFI always required (Criterion C never met)", "d", pfi_always, pfi_always),
        ("(d) Criterion C met today, lost after switching to Square", "d", none, pfi_always),
    ]
    rows = []
    for label, group, mutate_base, mutate_ctl in variants:
        xb, xc = copy.deepcopy(cfg), copy.deepcopy(cfg)
        mutate_base(xb)
        mutate_ctl(xc)
        b, a = simulate_scenario(xb, s), simulate_scenario(xc, s, [c])
        key = [k for k in b.diagnostics if k.endswith(".any_brand_charge")]
        arr = b.diagnostics[key[0]] if key else np.zeros(0)
        rows.append({
            "case": label, "group": group, "control": cfg["controls"][c]["label"],
            "scenario_ale": float(b.annual_loss.mean()),
            "combined_ale": other + float(b.annual_loss.mean()),
            "p_brand_charge_per_event": float(arr.mean()) if arr.size else 0.0,
            "control_loss_avoided": float(b.annual_loss.mean() - a.annual_loss.mean()),
            "annualized_cost": cost,
            "control_rosi": rosi(b.annual_loss.mean(), a.annual_loss.mean(), cost),
        })
    return rows


def _short(label: str) -> str:
    return label.split(" on ")[0].split(" /")[0]


def card_brand_stats(res, n_years: int) -> dict | None:
    """Per-event and per-year statistics for a card_brand component, if present."""
    keys = [k for k in res.diagnostics if k.endswith(".any_brand_charge")]
    if not keys:
        return None
    cname = keys[0].rsplit(".", 1)[0]
    d = {k[len(cname) + 1:]: v for k, v in res.diagnostics.items() if k.startswith(cname + ".")}
    anyc = d["any_brand_charge"]
    if anyc.size == 0:
        return None
    brands = [k[: -len("_threshold_met")] for k in d if k.endswith("_threshold_met")]
    brand_total = sum(d[f"{b}_amount"] for b in brands)
    years_with = np.bincount(res.year_of_event, weights=anyc.astype(float), minlength=n_years) > 0
    cards = d["cards_exposed"]
    chain = d.get("chain_wide")
    out = {
        "events_simulated": int(anyc.size),
        "cards_exposed_mean": float(cards.mean()),
        "cards_exposed_p10": float(np.percentile(cards, 10)),
        "cards_exposed_p90": float(np.percentile(cards, 90)),
        "p_any_brand_charge_per_event": float(anyc.mean()),
        "p_any_brand_charge_per_year": float(years_with.mean()),
        "avg_brand_charge_when_triggered": float(brand_total[anyc].mean()) if anyc.any() else 0.0,
        "avg_brand_charge_per_event": float(brand_total.mean()),
    }
    for k, v in res.diagnostics.items():
        if k.endswith(".occurs") and v.size:
            out[f"p_{k[: -len('.occurs')]}_required"] = float(v.mean())
    if chain is not None:
        out["p_chain_wide_path"] = float(chain.mean())
        out["p_any_charge_single_store"] = float(anyc[~chain].mean()) if (~chain).any() else 0.0
        out["p_any_charge_chain_wide"] = float(anyc[chain].mean()) if chain.any() else 0.0
    for b in brands:
        out[f"{b}_eligible_accounts_mean"] = float(d[f"{b}_eligible_accounts"].mean())
        out[f"p_{b}_threshold_met"] = float(d[f"{b}_threshold_met"].mean())
        out[f"p_{b}_charged"] = float(d[f"{b}_charged"].mean())
    return out


# ---------------------------------------------------------------------------
def write_csv(path: Path, rows: list[dict]) -> None:
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})


def _thresholds(*arrays) -> np.ndarray:
    hi = max(np.percentile(a, 99.9) for a in arrays)
    return np.logspace(3, np.log10(max(hi, 1e4)), 400)


def _style_lec(ax, title: str) -> None:
    ax.set_xscale("log")
    ax.xaxis.set_major_formatter(FuncFormatter(money_axis))
    ax.yaxis.set_major_formatter(PercentFormatter(1.0, decimals=0))
    ax.set_ylim(bottom=0)
    top = ax.get_ylim()[1]
    ax.set_title(title, loc="left")
    ax.set_xlabel("Annual loss of at least…")
    ax.set_ylabel("Chance in any given year")
    for y, lab in ((0.10, "1-in-10-year"), (0.05, "1-in-20-year")):
        if y > top * 0.95:   # skip reference lines above the plotted range
            continue
        ax.axhline(y, color=INK_2, lw=0.8, ls=(0, (2, 3)), zorder=1)
        ax.annotate(lab, (1, y), xycoords=("axes fraction", "data"), xytext=(-2, 3),
                    textcoords="offset points", ha="right", va="bottom", fontsize=8, color=INK_2)


def _label_plateau(ax, x, y, text, above=True):
    """Direct label on the curve's flat left end (the 'chance of any loss')."""
    i = 8
    ax.annotate(f"{text} ({y[i] * 100:.0f}%)", (x[i], y[i]), xytext=(0, 4 if above else -4),
                textcoords="offset points", fontsize=8.5, color=INK, ha="left",
                va="bottom" if above else "top")


def plot_lec_baseline(base, combined, path: Path) -> None:
    arrays = [r.annual_loss for r in base.values()] + [combined]
    x = _thresholds(*arrays)
    fig, ax = plt.subplots(figsize=(9, 5.4), dpi=150)
    curves = []
    for (s, r), color in zip(base.items(), SERIES):
        y = exceedance_curve(r.annual_loss, x)
        ax.plot(x, y, color=color, lw=2, label=r.label, zorder=3)
        curves.append((y, r.label.split(" on ")[0].split(" /")[0]))
    # Stagger labels for curves whose plateaus sit close together.
    curves.sort(key=lambda c: -c[0][8])
    for k, (y, text) in enumerate(curves):
        close_to_prev = k > 0 and abs(curves[k - 1][0][8] - y[8]) < 0.03
        _label_plateau(ax, x, y, text, above=not close_to_prev)
    y = exceedance_curve(combined, x)
    ax.plot(x, y, color=INK, lw=2.4, label="Combined (all three)", zorder=4)
    _label_plateau(ax, x, y, "Combined")
    _style_lec(ax, "Loss exceedance curve: current state (no new controls)")
    ax.legend(loc="upper right", bbox_to_anchor=(1, 0.92), fontsize=8.5)
    fig.text(0.01, 0.01, "Inputs: assumptions.yaml (Nov 2026). Frequencies are analyst estimates. "
             "Read: 'there is a Y% chance that annual losses reach at least X'.",
             fontsize=7.5, color=INK_2)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(path)
    plt.close(fig)


def plot_lec_controls(cfg, base, with_ctl, combined, combined_all, path: Path) -> None:
    panels = []
    for c, r in with_ctl.items():
        s = cfg["controls"][c]["applies_to"]
        color = SERIES[list(base).index(s) % len(SERIES)]
        ctl = cfg["controls"][c]
        panels.append((base[s].label, base[s].annual_loss, r.annual_loss,
                       "With " + ctl.get("short_label", ctl["label"]), color))
    panels.append(("Combined: all three scenarios", combined, combined_all, "With all controls", INK))

    cols = 2
    rows_n = int(np.ceil(len(panels) / cols))
    fig, axes = plt.subplots(rows_n, cols, figsize=(11, 4.2 * rows_n), dpi=150)
    axes = np.atleast_1d(axes).ravel()
    for ax, (title, before, after, after_label, color) in zip(axes, panels):
        x = _thresholds(before, after)
        yb, ya = exceedance_curve(before, x), exceedance_curve(after, x)
        ax.plot(x, yb, color=BASELINE, lw=2, ls=(0, (5, 3)), label="Today", zorder=3)
        ax.plot(x, ya, color=color, lw=2, label=after_label, zorder=4)
        _style_lec(ax, title)
        ax.legend(loc="best", fontsize=8, frameon=True, facecolor=SURFACE,
                  edgecolor="none", framealpha=1).set_zorder(5)
    for ax in axes[len(panels):]:
        ax.set_visible(False)
    fig.suptitle("How each control shifts the loss exceedance curve", x=0.01, ha="left",
                 fontweight="bold", fontsize=12)
    fig.text(0.01, 0.005, "Dashed gray = today. Solid = with the control. A curve further "
             "down/left means smaller and rarer losses. Control effectiveness is partly sourced; see assumptions.yaml.",
             fontsize=7.5, color=INK_2)
    fig.tight_layout(rect=(0, 0.02, 1, 0.97))
    fig.savefig(path)
    plt.close(fig)


def plot_control_value(ctl_rows, path: Path) -> None:
    rows = [r for r in ctl_rows if r["control"] != "ALL CONTROLS TOGETHER"]
    if not rows:
        return
    labels = [r["control"] for r in rows]
    red = [r["risk_reduction_per_year"] for r in rows]
    cost = [r["annualized_cost"] for r in rows]
    yy = np.arange(len(rows))
    h = 0.34
    fig, ax = plt.subplots(figsize=(9.5, 1.3 + 1.1 * len(rows)), dpi=150)
    ax.barh(yy - h / 2 - 0.01, red, height=h, color=SERIES[0], label="Expected annual loss avoided")
    ax.barh(yy + h / 2 + 0.01, cost, height=h, color=SERIES[1], label="Annualized control cost")
    for i, (rv, cv, r) in enumerate(zip(red, cost, rows)):
        ax.annotate(money(rv), (rv, i - h / 2), xytext=(4, 0), textcoords="offset points",
                    va="center", fontsize=8.5, color=INK)
        ax.annotate(f"{money(cv)}   (ROSI {r['rosi'] * 100:,.0f}%)", (cv, i + h / 2),
                    xytext=(4, 0), textcoords="offset points", va="center", fontsize=8.5, color=INK)
    ax.set_yticks(yy, labels)
    ax.invert_yaxis()
    ax.xaxis.set_major_formatter(FuncFormatter(money_axis))
    ax.grid(axis="y", visible=False)
    ax.set_axisbelow(True)
    ax.set_xlim(0, max(red + cost) * 1.3)
    fig.suptitle("Per control: loss avoided vs. what it costs, per year", x=0.01, ha="left",
                 fontweight="bold", fontsize=11)
    ax.legend(loc="lower right", fontsize=8.5)
    pending = [r["control"] for r in rows if r["cost_status"] != "provided"]
    note = ("Cost pending confirmation: " + "; ".join(pending) + ". ") if pending else ""
    fig.text(0.01, 0.01, note + "Control effectiveness is partly sourced; see assumptions.yaml.",
             fontsize=7.5, color=INK_2)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(path)
    plt.close(fig)


def plot_sensitivity(sens, base_ale, path: Path) -> None:
    by_s: dict[str, dict] = {}
    for r in sens:
        by_s.setdefault(r["input"], {})[r["factor"]] = r["combined_ale"]
    items = sorted(by_s.items(), key=lambda kv: -abs(kv[1][2.0] - kv[1][0.5]))
    fig, ax = plt.subplots(figsize=(9.5, 1.6 + 0.9 * len(items)), dpi=150)
    for i, (s, v) in enumerate(items):
        lo, hi = v[0.5], v[2.0]
        ax.barh(i, base_ale - lo, left=lo, height=0.5, color=SERIES[0],
                label="Input halved" if i == 0 else None)
        ax.barh(i, hi - base_ale, left=base_ale, height=0.5, color=SERIES[1],
                label="Input doubled" if i == 0 else None)
        ax.annotate(money(lo), (lo, i), xytext=(-4, 0), textcoords="offset points",
                    ha="right", va="center", fontsize=8.5, color=INK)
        ax.annotate(money(hi), (hi, i), xytext=(4, 0), textcoords="offset points",
                    ha="left", va="center", fontsize=8.5, color=INK)
    ax.axvline(base_ale, color=INK, lw=1.2, zorder=4)
    ax.annotate(f"Base case {money(base_ale)}", (base_ale, -0.55), ha="center", va="bottom",
                fontsize=8.5, color=INK)
    ax.set_yticks(range(len(items)), [s for s, _ in items])
    ax.set_ylim(len(items) - 0.5, -0.9)
    ax.xaxis.set_major_formatter(FuncFormatter(money_axis))
    lo_all = min(v[0.5] for _, v in items)
    hi_all = max(v[2.0] for _, v in items)
    pad = (hi_all - lo_all) * 0.18
    ax.set_xlim(max(0, lo_all - pad), hi_all + pad)
    ax.grid(axis="y", visible=False)
    ax.set_axisbelow(True)
    fig.suptitle("Combined expected annual loss if one judgment input is halved or doubled",
                 x=0.01, ha="left", fontweight="bold", fontsize=11)
    ax.legend(loc="lower right", fontsize=8.5)
    fig.text(0.01, 0.01, "Each row changes one analyst-estimate input and holds everything else at base case.",
             fontsize=7.5, color=INK_2)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(path)
    plt.close(fig)


# ---------------------------------------------------------------------------
def _context(cfg) -> dict | None:
    """Business context. In-store transactions are derived, never entered."""
    bp = cfg.get("business_profile", {})
    if "annual_in_store_sales_per_store" not in bp:
        return None
    sales = bp["stores"] * bp["annual_in_store_sales_per_store"]
    m_spec = bp.get("in_store_gross_margin", float("nan"))
    margin = point_value(m_spec)                                   # mean if a range
    m_lo = m_spec["min"] if isinstance(m_spec, dict) and "min" in m_spec else margin
    m_hi = m_spec["max"] if isinstance(m_spec, dict) and "max" in m_spec else margin
    gp = sales * margin
    ctx = {"sales": sales, "gross_profit": gp, "margin": margin, "margin_lo": m_lo, "margin_hi": m_hi,
           # outage cost valued at GROSS margin (net profit is context only)
           "outage_gp_per_day": gp / 365,
           "outage_gp_per_day_lo": sales * m_lo / 365, "outage_gp_per_day_hi": sales * m_hi / 365}
    d = derived_values(bp)
    if "in_store_transactions_per_store_per_year" in d:
        ctx["txn_per_store_year"] = d["in_store_transactions_per_store_per_year"]
        ctx["txn_per_store_day"] = ctx["txn_per_store_year"] / 365
        ctx["txn_chain_year"] = d.get("in_store_transactions_chain_per_year")
    return ctx


def _cross_checks(cfg, ctx, cb_rows) -> list[str]:
    """Plain-language sanity checks tying loss ranges back to the business profile."""
    out = []
    comps = {c["name"]: c for s in cfg["scenarios"].values() for c in s["loss_components"]}
    rw = comps.get("total_incident_cost")
    if rw and ctx.get("outage_gp_per_day"):
        out.append(f"Ransomware most-likely cost ({money(rw['most_likely'])}) equals "
                   f"{rw['most_likely'] / ctx['outage_gp_per_day']:.0f} days of whole-chain in-store gross "
                   f"profit at the mean margin; the max ({money(rw['max'])}) equals "
                   f"{rw['max'] / ctx['outage_gp_per_day']:.0f} days.")
    if cb_rows and ctx.get("txn_chain_year"):
        t = cb_rows[0]
        out.append(f"Cards exposed per card-breach event: mean {t['cards_exposed_mean']:,.0f} "
                   f"(10th-90th pct {t['cards_exposed_p10']:,.0f}-{t['cards_exposed_p90']:,.0f}), i.e. about "
                   f"{t['cards_exposed_mean'] / ctx['txn_chain_year']:.0%} of the chain's annual in-store "
                   f"transactions. Mix of paths: {t.get('p_chain_wide_path', float('nan')):.0%} of events "
                   f"chain-wide (all stores exposed), the rest single-store.")
    return out


def write_report(cfg, assumptions, n, rows, breakdown, ctl_rows, sens, eff_sens, cb_rows,
                 missing, estimates, path: Path, fragility=None, break_even=None,
                 crit_c=None) -> None:
    ctx = _context(cfg)
    controls = cfg.get("controls", {})
    pending = [controls[c]["label"] + f" ({controls[c]['cost'].get('cost_status')})"
               for c in controls if controls[c]["cost"].get("cost_status") != "provided"]
    L = [
        "# Results (auto-generated by run_analysis.py; do not edit by hand)",
        "",
        f"- Assumptions file: `{assumptions}`",
        f"- Iterations: {n:,} simulated years per scenario; seed {cfg['simulation']['seed']}",
        "- Ransomware/BEC magnitudes, card-breach fixed costs and card-brand rules, control costs and "
        "the main control-effectiveness figures are sourced (see citations in the assumptions file). "
        f"**{len(estimates)} inputs are analyst estimates** (including every event frequency), "
        "listed at the end of this file.",
        (f"- **{len(missing)} inputs still have no citation** (placeholders), listed at the end of this file."
         if missing else "- **Every input has a citation** (sourced, or a labelled analyst estimate)."),
    ]
    if pending:
        L.append("- Control costs pending confirmation: " + "; ".join(pending))
    if ctx:
        bp = cfg["business_profile"]
        L += ["", "## Business context (in-store only; fuel excluded)", "",
              f"- Chain in-store sales: {money(ctx['sales'])}/yr ({bp['stores']} stores)",
              f"- Derived in-store transactions: {ctx['txn_per_store_year']:,.0f} per store per year "
              f"(≈ {ctx['txn_per_store_day']:,.0f}/day) = in-store sales ÷ ${bp['avg_in_store_basket']} basket",
              f"- In-store gross margin (analyst estimate): {pct(ctx['margin_lo'], 0)} / "
              f"{pct(bp['in_store_gross_margin'].get('most_likely', ctx['margin']), 0)} / "
              f"{pct(ctx['margin_hi'], 0)} (mean {pct(ctx['margin'])}) → in-store gross profit "
              f"≈ {money(ctx['gross_profit'])}/yr at the mean"
              if isinstance(bp.get("in_store_gross_margin"), dict) else
              f"- In-store gross profit at the {pct(ctx['margin'], 0)} margin: {money(ctx['gross_profit'])}/yr",
              f"- Outage cost valued at gross margin: {money(ctx['outage_gp_per_day'])} per day at the mean "
              f"(range {money(ctx['outage_gp_per_day_lo'])}–{money(ctx['outage_gp_per_day_hi'])}) if all "
              f"{bp['stores']} stores lose all in-store sales "
              f"(net profit per transaction, ${bp.get('net_profit_per_in_store_transaction')}, is context only)",
              "", "Cross-checks:", ""]
        L += [f"- {c}" for c in _cross_checks(cfg, ctx, cb_rows)]
    L += ["", "## Annualized loss by scenario (current state)", "",
          "| Scenario | Loss events / yr | Chance of ≥1 event / yr | Avg cost per event | "
          "ALE (avg / yr) | Share of total ALE | ALE % of sales | 90th pct | 95th pct | 99th pct |",
          "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        ape = "n/a" if np.isnan(r["avg_cost_per_event"]) else money(r["avg_cost_per_event"])
        share = pct(r["ale"] / ctx["sales"], 2) if ctx else "n/a"
        L.append(f"| {r['scenario']} | {r['mean_loss_events_per_year']:.3f} | "
                 f"{pct(r['prob_at_least_one_event'])} | {ape} | **{money(r['ale'])}** "
                 f"(± {money(1.96 * r['ale_std_error'])}) | {pct(r['share_of_total_ale'])} | {share} | "
                 f"{money(r['p90'])} | {money(r['p95'])} | {money(r['p99'])} |")
    if ctx:
        comb = rows[-1]
        L += ["", f"Combined 1-in-20-year loss = {pct(comb['p95'] / ctx['gross_profit'])} of annual "
              f"in-store gross profit; 1-in-100-year = {pct(comb['p99'] / ctx['gross_profit'])}."]
    L += ["", "*± is the 95% Monte Carlo sampling error on the ALE (simulation noise only).*", "",
          "## Where the money goes (average annual loss by component)", "",
          "| Scenario | Component | Avg / yr | Share |", "|---|---|---:|---:|"]
    for b in breakdown:
        L.append(f"| {b['scenario']} | {b['component']} | {money(b['avg_annual_loss'])} | "
                 f"{pct(b['share_of_scenario_ale'], 0)} |")
    L += ["", "## Control costs", "", "| Control | Calculation | Annualized cost | Status |",
          "|---|---|---:|---|"]
    for c, ctl in controls.items():
        L.append(f"| {ctl['label']} | {ctl['cost'].get('calculation', '')} | "
                 f"{money(annualized_cost(ctl['cost']))} | {ctl['cost'].get('cost_status')} |")
    L += ["", "## Controls and return on security investment (ROSI)", "",
          "ROSI = (expected annual loss avoided − annualized cost) ÷ annualized cost. "
          "Break-even = the share of the scenario's ALE the control must remove to pay for itself.", "",
          "| Control | Scenario | ALE before | ALE after | Loss avoided / yr | 95th pct before → after | "
          "Annualized cost | ROSI | Break-even |",
          "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for r in ctl_rows:
        L.append(f"| {r['control']} | {r['scenario']} | {money(r['ale_before'])} | "
                 f"{money(r['ale_after'])} | {money(r['risk_reduction_per_year'])} | "
                 f"{money(r['p95_before'])} → {money(r['p95_after'])} | {money(r['annualized_cost'])} | "
                 f"**{r['rosi'] * 100:,.0f}%** | {pct(r['break_even_reduction'])} |")
    if cb_rows:
        L += ["", "## Card-brand charges (Visa GCAR / Mastercard ADC)", "",
              "Charges apply only when program thresholds are met. Per-event probabilities are conditional "
              "on a card-breach event happening; per-year probability is the chance in any given year.", "",
              "| Metric | " + " | ".join(r["case"] for r in cb_rows) + " |",
              "|---|" + "---:|" * len(cb_rows)]
        def _row(name, key, fmt):
            return f"| {name} | " + " | ".join(fmt(r[key]) for r in cb_rows) + " |"
        if "p_chain_wide_path" in cb_rows[0]:
            L.append(_row("Share of events on the chain-wide path", "p_chain_wide_path", pct))
            L.append(_row("P(any card-brand charge) per single-store event", "p_any_charge_single_store", pct))
            L.append(_row("P(any card-brand charge) per chain-wide event", "p_any_charge_chain_wide", pct))
        L.append(_row("Cards exposed per event (mean)", "cards_exposed_mean", lambda v: f"{v:,.0f}"))
        for key in [k for k in cb_rows[0] if k.startswith("p_") and k.endswith("_required")]:
            L.append(_row(f"P({key[2:-len('_required')].replace('_', ' ')} required) per event", key, pct))
        for key in [k for k in cb_rows[0] if k.endswith("_eligible_accounts_mean")]:
            b = key[: -len("_eligible_accounts_mean")]
            L.append(_row(f"{b.title()} eligible accounts (mean)", key, lambda v: f"{v:,.0f}"))
            L.append(_row(f"P({b.title()} threshold met) per event", f"p_{b}_threshold_met", pct))
            L.append(_row(f"P({b.title()} actually charged) per event", f"p_{b}_charged", pct))
        L.append(_row("**P(any card-brand charge) per event**", "p_any_brand_charge_per_event", pct))
        L.append(_row("**P(any card-brand charge) per year**", "p_any_brand_charge_per_year", lambda v: pct(v, 2)))
        L.append(_row("Avg card-brand charge when triggered", "avg_brand_charge_when_triggered", money))
        L.append(_row("Avg card-brand charge per event", "avg_brand_charge_per_event", money))
    if fragility:
        L += ["", "## Where the conclusions are fragile: " + fragility[0]["control"], "",
              "ROSI of the card-breach control under the open questions that remain after reading "
              "Mastercard SRP Chapter 10 (each row changes one thing).", "",
              "| Case | Card-breach ALE | Combined ALE | P(card-brand charge) per event | "
              "Loss avoided / yr | ROSI |", "|---|---:|---:|---:|---:|---:|"]
        for r in fragility:
            L.append(f"| {r['case']} | {money(r['scenario_ale'])} | {money(r['combined_ale'])} | "
                     f"{pct(r['p_brand_charge_per_event'])} | {money(r['control_loss_avoided'])} | "
                     f"**{r['control_rosi'] * 100:,.0f}%** |")
    if break_even:
        be = break_even["break_even_chain_wide_share"]
        L += ["", "### Decision threshold: break-even share of chain-wide card breaches", ""]
        if np.isnan(be):
            L.append(f"{break_even['control']} does not pay for itself even if every card breach is chain-wide.")
        elif be == 0:
            L.append(f"{break_even['control']} pays for itself even if every card breach is single-store.")
        else:
            L.append(f"{break_even['control']} breaks even (ROSI = 0) when **{pct(be)}** of card-breach "
                     f"events follow the chain-wide path (POS malware / back-office). The model assumes "
                     f"{pct(break_even['modelled_chain_wide_share'])}. Above the threshold the control pays "
                     f"for itself; below it, it doesn't. ROSI ranges from "
                     f"{break_even['rosi_all_single_store'] * 100:,.0f}% (all single-store) to "
                     f"{break_even['rosi_all_chain_wide'] * 100:,.0f}% (all chain-wide).")
    if crit_c:
        sq = crit_c[0]["status_quo_chain_wide_share"]
        L += ["", "### Square under both §10.5 Criterion C outcomes", "",
              "Each outcome applies with and without the control. Status quo = legacy POS, "
              f"{pct(sq)} of card breaches chain-wide. 'Current POS already encrypts at the reader' = 0% "
              "chain-wide, so Square adds no security value. An acquirer-led investigation is costed at $0 "
              "to the merchant.", "",
              f"| Criterion C outcome | ROSI: status quo ({pct(sq, 0)} chain-wide) | "
              "ROSI: current POS already encrypts (0%) | Break-even chain-wide share |",
              "|---|---:|---:|---:|"]
        for r in crit_c:
            be = r["break_even_chain_wide_share"]
            L.append(f"| {r['criterion_c_outcome']} | **{r['rosi_status_quo'] * 100:,.0f}%** | "
                     f"**{r['rosi_pos_already_encrypts'] * 100:,.0f}%** | "
                     f"{'never' if np.isnan(be) else pct(be)} |")
    L += ["", "## Sensitivity: key judgment inputs halved or doubled", "",
          "Each row changes one analyst-estimate input and holds everything else at base case.", "",
          "| Input | Change | Scenario ALE | Combined ALE | Combined 95th pct | ROSI of its control |",
          "|---|---:|---:|---:|---:|---:|"]
    for r in sens:
        L.append(f"| {r['input']} | ×{r['factor']:g} | {money(r['scenario_ale_base'])} → "
                 f"{money(r['scenario_ale'])} | {money(r['combined_ale_base'])} → {money(r['combined_ale'])} | "
                 f"{money(r['combined_p95'])} | {r.get('control_rosi', float('nan')) * 100:,.0f}% |")
    L += ["", "## Sensitivity: control effectiveness 50% lower / higher", "",
          "Effectiveness = the reduction each control's multipliers imply. ×0.5 = half as "
          "effective; ×1.5 = 50% more effective, capped at removing 100%.", "",
          "| Control | Effectiveness | Share of scenario ALE removed | Loss avoided / yr | "
          "Annualized cost | ROSI | Note |", "|---|---:|---:|---:|---:|---:|---|"]
    for r in eff_sens:
        label = {0.5: "50% lower", 1.0: "as modelled", 1.5: "50% higher"}.get(
            r["effectiveness_factor"], f"×{r['effectiveness_factor']:g}")
        note = "hits 100% cap" if r["capped_at_100pct"] else ""
        L.append(f"| {r['control']} | {label} | {pct(r['share_of_scenario_ale_removed'])} | "
                 f"{money(r['loss_avoided_per_year'])} | {money(r['annualized_cost'])} | "
                 f"**{r['rosi'] * 100:,.0f}%** | {note} |")
    L += ["", "## Analyst estimates (judgment, labelled in the assumptions file)", ""]
    L += [f"- `{e}`" for e in estimates] or ["- none"]
    L += ["", "## Inputs still without a citation", ""]
    L += [f"- `{m}`" for m in missing] or ["- none"]
    L += ["", "## Charts", "",
          "![Loss exceedance, current state](lec_baseline.png)", "",
          "![Loss exceedance with controls](lec_controls.png)", "",
          "![Control value](control_value.png)", "",
          "![Key-input sensitivity](sensitivity_key_inputs.png)", ""]
    path.write_text("\n".join(L), encoding="utf-8")


def print_console(rows, ctl_rows, sens, eff_sens, cb_rows, missing, estimates, cfg, out: Path,
                  break_even=None) -> None:
    print(f"\nFAIR Monte Carlo, {cfg['simulation']['iterations']:,} iterations per scenario\n")
    print(f"{'Scenario':42s} {'ALE':>10s} {'Share':>7s} {'Per event':>10s} {'P95':>10s} {'P99':>10s} {'P(loss)':>8s}")
    for r in rows:
        ape = "" if np.isnan(r["avg_cost_per_event"]) else money(r["avg_cost_per_event"])
        print(f"{r['scenario'][:42]:42s} {money(r['ale']):>10s} {pct(r['share_of_total_ale']):>7s} "
              f"{ape:>10s} {money(r['p95']):>10s} {money(r['p99']):>10s} {pct(r['prob_any_loss']):>8s}")
    print(f"\n{'Control':52s} {'Avoided/yr':>11s} {'Cost/yr':>9s} {'ROSI':>9s} {'Break-even':>11s}")
    for r in ctl_rows:
        print(f"{r['control'][:52]:52s} {money(r['risk_reduction_per_year']):>11s} "
              f"{money(r['annualized_cost']):>9s} {r['rosi'] * 100:>8,.0f}% "
              f"{pct(r['break_even_reduction']):>11s}")
    for r in cb_rows:
        print(f"\nCard-brand charges [{r['case']}]: P(any) per event {pct(r['p_any_brand_charge_per_event'])}, "
              f"per year {pct(r['p_any_brand_charge_per_year'], 2)}; mean cards exposed "
              f"{r['cards_exposed_mean']:,.0f}")
    print("\nKey-input sensitivity (combined ALE):")
    for r in sens:
        print(f"  {r['input'][:42]:42s} x{r['factor']:<4g} {money(r['combined_ale']):>12s}")
    print("\nControl effectiveness sensitivity (ROSI):")
    for r in eff_sens:
        cap = " (capped)" if r["capped_at_100pct"] else ""
        print(f"  {r['control'][:52]:52s} x{r['effectiveness_factor']:<4g} {r['rosi'] * 100:>9,.0f}%{cap}")
    if break_even and not np.isnan(break_even["break_even_chain_wide_share"]):
        print(f"\nCard control break-even: {pct(break_even['break_even_chain_wide_share'])} of card breaches "
              f"chain-wide (modelled: {pct(break_even['modelled_chain_wide_share'])})")
    print(f"\n{len(missing)} inputs still without a citation (see results.md)")
    print(f"Outputs written to {out.resolve()}/")
    print(f"Open the report: {(out / 'report.html').resolve()}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--assumptions", type=Path, default=Path("assumptions.yaml"))
    ap.add_argument("--out", type=Path, default=Path("outputs"))
    ap.add_argument("--iterations", type=int, default=None, help="override simulation.iterations")
    ap.add_argument("--open", action="store_true", help="open outputs/report.html in your browser when done")
    args = ap.parse_args()
    run(args.assumptions, args.out, args.iterations)
    if args.open:
        import webbrowser
        webbrowser.open((args.out / "report.html").resolve().as_uri())


if __name__ == "__main__":
    main()
