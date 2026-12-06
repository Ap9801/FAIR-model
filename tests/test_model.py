"""Sanity checks for the FAIR engine. Run: python -m pytest -q"""

import copy
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fair_model import (  # noqa: E402
    AssumptionError,
    analyst_estimates,
    card_brand_charges,
    derived_values,
    exceedance_curve,
    load_assumptions,
    max_effectiveness,
    pert_mean,
    poisson_from_uniform,
    rosi,
    sample,
    scale_effectiveness,
    scale_frequency,
    scale_input,
    simulate_scenario,
    uncited_inputs,
    validate_assumptions,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def cfg():
    c = load_assumptions(ROOT / "assumptions.yaml")
    c["simulation"]["iterations"] = 20_000
    return c


def test_pert_mean_matches_formula():
    rng = np.random.default_rng(1)
    x = sample({"dist": "pert", "min": 2, "most_likely": 5, "max": 20}, 400_000, rng, {})
    assert x.min() >= 2 and x.max() <= 20
    assert x.mean() == pytest.approx(pert_mean(2, 5, 20), rel=0.01)


def test_lognormal_hits_its_90pct_interval():
    rng = np.random.default_rng(2)
    x = sample({"dist": "lognormal", "p05": 1000, "p95": 50000}, 400_000, rng, {})
    assert np.percentile(x, 5) == pytest.approx(1000, rel=0.03)
    assert np.percentile(x, 95) == pytest.approx(50000, rel=0.03)


def test_lognormal_cap_is_respected():
    rng = np.random.default_rng(3)
    x = sample({"dist": "lognormal", "p05": 1000, "p95": 50000, "cap": 60000}, 100_000, rng, {})
    assert x.max() <= 60000


def test_poisson_from_uniform_mean_and_monotone():
    u = np.random.default_rng(4).random(300_000)
    lam = np.full(u.size, 0.7)
    n_hi = poisson_from_uniform(u, lam)
    n_lo = poisson_from_uniform(u, lam * 0.3)
    assert n_hi.mean() == pytest.approx(0.7, rel=0.02)
    assert (n_lo <= n_hi).all()  # lowering the rate never adds events


def test_ale_matches_analytic_expectation(cfg):
    """With constant inputs, ALE = TEF x Vuln x (sum of p_i x amount_i)."""
    c = copy.deepcopy(cfg)
    c["scenarios"] = {"toy": {
        "tef": {"dist": "constant", "value": 4},
        "vulnerability": {"dist": "constant", "value": 0.25},
        "loss_components": [
            {"name": "a", "dist": "constant", "value": 10_000},
            {"name": "b", "dist": "constant", "value": 20_000, "probability": 0.5},
        ],
    }}
    c["controls"] = {}
    c["simulation"]["iterations"] = 200_000
    r = simulate_scenario(c, "toy")
    assert r.annual_loss.mean() == pytest.approx(1.0 * (10_000 + 0.5 * 20_000), rel=0.02)


def test_neutral_control_changes_nothing(cfg):
    """A control whose multipliers are all exactly 1 must reproduce the baseline."""
    c = copy.deepcopy(cfg)
    ctl = c["controls"]["mfa_callbacks"]
    for eff in ctl["effects"]:
        eff["multiplier"] = {"dist": "constant", "value": 1.0}
    base = simulate_scenario(c, "bec")
    same = simulate_scenario(c, "bec", ["mfa_callbacks"])
    np.testing.assert_array_equal(base.annual_loss, same.annual_loss)


@pytest.mark.parametrize("control", ["offline_backups", "emv_terminals", "mfa_callbacks"])
def test_each_control_reduces_ale(cfg, control):
    s = cfg["controls"][control]["applies_to"]
    assert simulate_scenario(cfg, s, [control]).annual_loss.mean() < simulate_scenario(cfg, s).annual_loss.mean()


def test_reproducible_with_same_seed(cfg):
    a = simulate_scenario(cfg, "ransomware").annual_loss
    b = simulate_scenario(cfg, "ransomware").annual_loss
    np.testing.assert_array_equal(a, b)


def test_exceedance_curve_basics():
    losses = np.array([0, 0, 0, 0, 0, 0, 0, 0, 100, 1000], dtype=float)
    p = exceedance_curve(losses, np.array([0.0, 50, 500, 5000]))
    np.testing.assert_allclose(p, [0.2, 0.2, 0.1, 0.0])


def test_rosi():
    assert rosi(10_000, 4_000, 2_000) == pytest.approx(2.0)


def _tef_vuln(sc, vuln_max=0.5):
    """Switch a scenario from direct LEF to TEF x Vulnerability."""
    sc.pop("lef")
    sc["tef"] = {"dist": "constant", "value": 3}
    sc["vulnerability"] = {"dist": "pert", "min": 0.1, "most_likely": 0.2, "max": vuln_max}


def test_tef_vulnerability_path_still_works(cfg):
    c = copy.deepcopy(cfg)
    _tef_vuln(c["scenarios"]["bec"])
    c["controls"]["mfa_callbacks"]["effects"][0]["target"] = "vulnerability"
    validate_assumptions(c)
    r = simulate_scenario(c, "bec")
    assert r.lef.mean() == pytest.approx(3 * (0.1 + 0.8 + 0.5) / 6, rel=0.02)


def test_scale_frequency_scales_ale(cfg):
    base = simulate_scenario(cfg, "bec").annual_loss.mean()
    doubled = simulate_scenario(scale_frequency(cfg, "bec", 2.0), "bec").annual_loss.mean()
    assert doubled / base == pytest.approx(2.0, rel=0.08)
    assert cfg["scenarios"]["bec"]["lef"]["min"] == 0.10  # original left untouched


def test_uncited_inputs_flags_placeholders_only(cfg):
    missing = uncited_inputs(cfg)
    assert "controls.offline_backups.effect -> loss.total_incident_cost.backups_compromised" not in missing  # Sophos 2024
    assert "controls.offline_backups.effect -> loss.total_incident_cost.ransom_share_of_incident_cost" not in missing
    assert "controls.offline_backups.effect -> loss.total_incident_cost.ransom_payment_rate" not in missing  # Sophos
    assert "controls.emv_terminals.effect -> loss.card_brand_charges.factors.non_chip_share" not in missing  # Visa
    assert "controls.mfa_callbacks.effect -> lef.mfa_ato_effectiveness" not in missing  # Meyer et al.
    assert "pos_breach.loss.pfi_forensics" not in missing                  # SecurityMetrics
    assert "controls.mfa_callbacks.cost" not in missing                    # Yubico store
    assert "ransomware.loss.total_incident_cost" not in missing
    assert "business_profile.annual_in_store_sales_per_store" not in missing


def test_analyst_estimates_are_labelled(cfg):
    est = analyst_estimates(cfg)
    for path in ("ransomware.lef", "pos_breach.lef", "bec.lef", "business_profile.in_store_gross_margin",
                 "pos_breach.loss.legal_counsel",
                 "pos_breach.loss.card_brand_charges.factors.card_share",
                 "pos_breach.loss.card_brand_charges.factors.days_undetected",
                 "pos_breach.loss.card_brand_charges.factors.unique_card_factor",
                 "pos_breach.loss.card_brand_charges.factors.non_chip_share",
                 "pos_breach.loss.card_brand_charges.brand_rules.visa",
                 "pos_breach.loss.card_brand_charges.brand_rules.mastercard",
                 "pos_breach.loss.card_brand_charges.factors.chain_wide_probability",
                 "pos_breach.loss.card_brand_charges.factors.hybrid_terminal_share",
                 "pos_breach.loss.card_brand_charges.factors.relief_disqualified_probability",
                 "controls.emv_terminals.effect -> loss.card_brand_charges.factors.chain_wide_probability",
                 "controls.mfa_callbacks.effect -> lef.bec_ato_share",
                 "pos_breach.loss.card_brand_charges.factors.mag_stripe_only_share",
                 "pos_breach.loss.pfi_forensics.probability_rule"):
        assert path in est, path
    assert "ransomware.loss.total_incident_cost" not in est


def test_derived_in_store_transactions(cfg):
    d = derived_values(cfg["business_profile"])
    assert d["in_store_transactions_per_store_per_year"] == pytest.approx(2245106 / 7.69)
    assert d["in_store_transactions_chain_per_year"] == pytest.approx(5 * 2245106 / 7.69)


def _f(n=1, **kw):
    base = dict(in_store_transactions_per_store_per_year=365_000.0, stores_in_chain=5.0,
                chain_wide_probability=0.0, card_share=1.0, days_undetected=365.0,
                unique_card_factor=1.0, non_chip_share=0.10, per_card_charge=10.0,
                hybrid_terminal_share=1.0, relief_disqualified_probability=0.0,
                mag_stripe_only_share=0.0)
    base.update(kw)
    return {k: np.full(n, float(v)) for k, v in base.items()}


VISA = {"visa": {"volume_share": 1.0, "count": "non_chip", "min_accounts": 30000, "min_recovery": 300000}}
MC = {"mastercard": {"volume_share": 1.0, "count": "all", "min_accounts": 30000,
                     "chip_halve_at": 0.75, "chip_waive_at": 0.95}}


def test_card_brand_visa_needs_both_thresholds():
    rng = np.random.default_rng(0)
    # 365,000 cards x 10% non-chip = 36,500 eligible >= 30,000; x $10 = $365K >= $300K -> charged
    amt, d = card_brand_charges(_f(), VISA, rng)
    assert amt[0] == pytest.approx(365_000)
    # same accounts at $5/card = $182.5K < $300K -> not charged (recovery threshold)
    amt, _ = card_brand_charges(_f(per_card_charge=5), VISA, rng)
    assert amt[0] == 0
    # 5% non-chip -> 18,250 eligible < 30,000 -> not charged (account threshold / chip safe harbor)
    amt, _ = card_brand_charges(_f(non_chip_share=0.05), VISA, rng)
    assert amt[0] == 0
    assert d["cards_exposed"][0] == pytest.approx(365_000)


def test_card_brand_mastercard_chip_reductions():
    rng = np.random.default_rng(0)
    full = 365_000 * 10.0
    assert card_brand_charges(_f(non_chip_share=0.30), MC, rng)[0][0] == pytest.approx(full)        # chip 70%
    assert card_brand_charges(_f(non_chip_share=0.10), MC, rng)[0][0] == pytest.approx(full * 0.5)  # chip 90%
    assert card_brand_charges(_f(non_chip_share=0.05), MC, rng)[0][0] == 0                          # chip 95%
    small = _f(in_store_transactions_per_store_per_year=20_000, non_chip_share=0.30)                          # 20K < 30K
    assert card_brand_charges(small, MC, rng)[0][0] == 0


def test_card_brand_threshold_list_is_sampled_evenly():
    rng = np.random.default_rng(1)
    rules = {"mastercard": dict(MC["mastercard"], min_accounts=[30000, 50000])}
    f = _f(n=100_000, in_store_transactions_per_store_per_year=40_000, non_chip_share=0.30)  # 40K: meets 30K only
    _, d = card_brand_charges(f, rules, rng)
    assert d["mastercard_threshold_met"].mean() == pytest.approx(0.5, abs=0.01)


MC_HYBRID = {"mastercard": dict(MC["mastercard"], relief_basis="hybrid_terminal_share",
                                 relief_disqualifier="relief_disqualified_probability")}


def test_exposure_path_scales_cards_exposed():
    rng = np.random.default_rng(0)
    _, single = card_brand_charges(_f(chain_wide_probability=0.0), MC, rng)
    _, chain = card_brand_charges(_f(chain_wide_probability=1.0), MC, rng)
    assert single["cards_exposed"][0] == pytest.approx(365_000)
    assert chain["cards_exposed"][0] == pytest.approx(5 * 365_000)
    _, mix = card_brand_charges(_f(n=100_000, chain_wide_probability=0.2), MC, rng)
    assert mix["chain_wide"].mean() == pytest.approx(0.2, abs=0.01)


def test_mastercard_relief_uses_hybrid_terminal_share_not_chip_read():
    rng = np.random.default_rng(0)
    # 30% non-chip (chip-read 70%) but 100% hybrid coverage -> waived under hybrid basis
    assert card_brand_charges(_f(non_chip_share=0.30), MC_HYBRID, rng)[0][0] == 0
    assert card_brand_charges(_f(non_chip_share=0.30), MC, rng)[0][0] > 0          # chip-read basis: charged
    # 80% coverage -> halved; disqualified -> full charge
    assert card_brand_charges(_f(hybrid_terminal_share=0.80), MC_HYBRID, rng)[0][0] == pytest.approx(1_825_000)
    assert card_brand_charges(_f(relief_disqualified_probability=1.0), MC_HYBRID, rng)[0][0] == \
        pytest.approx(3_650_000)


def test_relief_disqualifier_probability_is_respected():
    rng = np.random.default_rng(2)
    _, d = card_brand_charges(_f(n=100_000, relief_disqualified_probability=0.1), MC_HYBRID, rng)
    assert d["mastercard_charged"].mean() == pytest.approx(0.1, abs=0.01)


def test_mastercard_excludes_mag_stripe_only_accounts():
    rng = np.random.default_rng(0)
    rules = {"mastercard": dict(MC["mastercard"], exclude_share="mag_stripe_only_share", min_accounts=0)}
    _, d = card_brand_charges(_f(mag_stripe_only_share=0.10), rules, rng)
    assert d["mastercard_eligible_accounts"][0] == pytest.approx(365_000 * 0.9)


def test_mastercard_threshold_is_50k_per_manual(cfg):
    mc = cfg["scenarios"]["pos_breach"]["loss_components"][3]["brand_rules"]["mastercard"]
    assert mc["min_accounts"] == 50000
    assert mc["exclude_share"] == "mag_stripe_only_share"
    assert mc["relief_basis"] == "hybrid_terminal_share"


def test_pfi_probability_rule(cfg):
    r = simulate_scenario(cfg, "pos_breach")
    d = r.diagnostics
    occurs, chain = d["pfi_forensics.occurs"], d["card_brand_charges.chain_wide"]
    small_single = (~chain) & (d["card_brand_charges.cards_exposed"] < 50_000)
    assert occurs[chain].all()                                   # chain-wide: PFI always
    assert occurs[~small_single].all()                           # >= 50K accounts: PFI always
    assert occurs[small_single].mean() == pytest.approx(0.5, abs=0.03)   # PERT 0.3/0.5/0.7 mean


def test_terminal_control_shrinks_chain_wide_path(cfg):
    b = simulate_scenario(cfg, "pos_breach").diagnostics["card_brand_charges.chain_wide"].mean()
    a = simulate_scenario(cfg, "pos_breach", ["emv_terminals"]).diagnostics["card_brand_charges.chain_wide"].mean()
    assert b == pytest.approx(0.20, abs=0.02)
    assert a == pytest.approx(0.10, abs=0.02)


def test_terminal_control_cuts_brand_charge_probability(cfg):
    b = simulate_scenario(cfg, "pos_breach").diagnostics["card_brand_charges.any_brand_charge"].mean()
    a = simulate_scenario(cfg, "pos_breach", ["emv_terminals"]).diagnostics[
        "card_brand_charges.any_brand_charge"].mean()
    assert a < b


def test_scale_input_respects_cap(cfg):
    path = "loss.card_brand_charges.factors.non_chip_share"
    c = scale_input(cfg, "pos_breach", path, 10.0, cap=1.0)
    spec = c["scenarios"]["pos_breach"]["loss_components"][3]["factors"]["non_chip_share"]
    assert spec["max"] == 1.0 and spec["min"] == pytest.approx(0.2)


def test_no_fuel_inclusive_transaction_input(cfg):
    assert "transactions_per_store_per_day" not in cfg["business_profile"]


def test_zero_effectiveness_reproduces_baseline(cfg):
    """Scaling a control's effectiveness to 0 must give exactly the no-control result."""
    base = simulate_scenario(cfg, "bec").annual_loss
    none = simulate_scenario(scale_effectiveness(cfg, "mfa_callbacks", 0.0), "bec", ["mfa_callbacks"]).annual_loss
    np.testing.assert_array_equal(base, none)


def test_effectiveness_scaling_is_monotone_and_capped(cfg):
    ales = [simulate_scenario(scale_effectiveness(cfg, "mfa_callbacks", k), "bec", ["mfa_callbacks"])
            .annual_loss.mean() for k in (0.5, 1.0, 1.5)]
    assert ales[0] > ales[1] > ales[2]
    spec = scale_effectiveness(cfg, "mfa_callbacks", 1.5)["controls"]["mfa_callbacks"]["effects"][0]["multiplier"]
    assert spec["scale"] == 1.5
    capped = scale_effectiveness(cfg, "mfa_callbacks", 3.0)["controls"]["mfa_callbacks"]["effects"][0]["multiplier"]
    draws = sample(capped, 10_000, np.random.default_rng(1), {})
    assert draws.min() >= 0.0  # 3 x 0.9922 x up-to-0.6 > 1 -> capped at removing 100%


def test_effectiveness_form_is_one_minus_product():
    spec = {"dist": "effectiveness", "factors": {
        "a": {"dist": "constant", "value": 0.9922},
        "b": {"dist": "constant", "value": 0.45},
        "c": {"dist": "constant", "value": 0.40, "complement": True}}}
    draws = sample(spec, 100, np.random.default_rng(0), {})
    np.testing.assert_allclose(draws, 1 - 0.9922 * 0.45 * 0.60)
    assert max_effectiveness(spec) == pytest.approx(0.9922 * 0.45 * 0.60)


def test_mfa_and_backup_effects_match_spec(cfg):
    mfa = sample(cfg["controls"]["mfa_callbacks"]["effects"][0]["multiplier"], 50_000, np.random.default_rng(2), {})
    assert 1 - mfa.max() == pytest.approx(0.9922 * 0.30, abs=0.01)
    assert 1 - mfa.min() == pytest.approx(0.9922 * 0.60, abs=0.01)
    bk = sample(cfg["controls"]["offline_backups"]["effects"][0]["multiplier"], 50_000, np.random.default_rng(3), {})
    intact = 1 - pert_mean(0.25, 0.40, 0.54)
    assert (1 - bk).mean() == pytest.approx(intact * 0.49 * pert_mean(0.30, 0.40, 0.50), abs=0.005)
    assert (1 - bk).max() <= 0.75 * 0.49 * 0.50 + 1e-9  # best case: 25% compromised, 50% ransom share


def test_chain_wide_break_even_gives_zero_rosi(cfg):
    from run_analysis import chain_wide_break_even
    from fair_model import annualized_cost
    be = chain_wide_break_even(cfg)
    p = be["break_even_chain_wide_share"]
    assert 0 < p < 1

    def rosi_at(q):
        c = copy.deepcopy(cfg)
        c["scenarios"]["pos_breach"]["loss_components"][3]["factors"]["chain_wide_probability"] = \
            {"dist": "constant", "value": q}
        b = simulate_scenario(c, "pos_breach").annual_loss.mean()
        a = simulate_scenario(c, "pos_breach", ["emv_terminals"]).annual_loss.mean()
        return rosi(b, a, annualized_cost(c["controls"]["emv_terminals"]["cost"]))
    # ROSI is a step function at finite iterations: negative just below p, non-negative just above
    assert rosi_at(p - 0.01) < 0 <= rosi_at(p + 0.01)


@pytest.mark.parametrize("mutate, message", [
    (lambda c: c["scenarios"]["bec"]["lef"].update(min=0.9), "min <= most_likely"),
    (lambda c: c["scenarios"]["bec"].update(tef={"dist": "constant", "value": 3}), "not both"),
    (lambda c: _tef_vuln(c["scenarios"]["bec"], vuln_max=1.5), "max must be <= 1"),
    (lambda c: c["controls"]["emv_terminals"]["effects"][0].update(target="loss.nope"), "does not match"),
    (lambda c: c["controls"]["emv_terminals"]["effects"][0].update(target="tef"), "does not match"),
    (lambda c: c["simulation"].update(iterations=500), "at least 10,000"),
    (lambda c: c["controls"]["mfa_callbacks"]["effects"][0]["multiplier"]["factors"]["bec_ato_share"]
     .update(max=1.4), "between 0 and 1"),
    (lambda c: c["controls"]["mfa_callbacks"]["effects"][0]["multiplier"].update(factors={}), "at least one factor"),
    (lambda c: c["scenarios"]["pos_breach"]["loss_components"][3]["factors"].pop("non_chip_share"),
     "card_brand component needs factors"),
    (lambda c: c["scenarios"]["pos_breach"]["loss_components"][3]["brand_rules"]["visa"].update(volume_share=0.7),
     "more than 100%"),
    (lambda c: c["scenarios"]["pos_breach"]["loss_components"][3]["factors"]["card_share"].update(max=1.2),
     "between 0 and 1"),
    (lambda c: c["scenarios"]["pos_breach"]["loss_components"][0]["probability_rule"].update(source="legal_counsel"),
     "card_brand component"),
    (lambda c: c["scenarios"]["pos_breach"]["loss_components"][3]["factors"].pop("mag_stripe_only_share"),
     "card_brand component needs factors"),
])
def test_validation_rejects_bad_inputs(cfg, mutate, message):
    c = copy.deepcopy(cfg)
    mutate(c)
    with pytest.raises(AssumptionError, match=message):
        validate_assumptions(c)


def test_lower_bound_of_backups_compromised_is_labelled_estimate(cfg):
    assert "controls.offline_backups.effect -> loss.total_incident_cost.backups_compromised" in analyst_estimates(cfg)


def test_criterion_c_outcomes_order_and_encrypting_pos(cfg):
    from run_analysis import criterion_c_comparison
    rows = {r["criterion_c_outcome"].split(":")[0]: r for r in criterion_c_comparison(cfg)}
    met, not_met = rows["Criterion C met"], rows["Criterion C not met"]
    # Acquirer-led investigation makes converted single-store events cheaper, so the control saves more
    assert met["rosi_status_quo"] > rows["As modelled"]["rosi_status_quo"] > not_met["rosi_status_quo"]
    assert met["break_even_chain_wide_share"] < not_met["break_even_chain_wide_share"]
    # With no chain-wide path, the control avoids (almost) nothing under either outcome
    for r in rows.values():
        assert r["rosi_pos_already_encrypts"] == pytest.approx(-1.0, abs=0.02)


def test_html_report_is_self_contained(tmp_path):
    """run_analysis writes outputs/report.html with embedded data and no external requests."""
    import re
    from run_analysis import run
    run(ROOT / "assumptions.yaml", tmp_path, 20_000)
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert "/*__DATA__*/null" not in html                     # data was embedded
    assert '"break_even"' in html and '"crit_c"' in html
    assert not re.search(r'<(script|link|img)[^>]+(src|href)=["\']https?:', html)  # nothing loaded remotely
    assert html.count("</script>") == 1                        # embedded JSON can't close the script tag
