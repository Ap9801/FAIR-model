"""FAIR Monte Carlo engine.

Reads the structure defined in assumptions.yaml and simulates annual losses.

Model, per scenario and per simulated year i:
    LEF_i  ~ distribution            (expected loss events / year), either given
                                     directly or as TEF_i x Vulnerability_i
    N_i    ~ Poisson(LEF_i)          (loss events that actually happen this year)
    Loss_i = sum over the N_i events of the event's loss magnitude, where an
             event's magnitude = sum of its loss components (each one occurring
             with its own probability).

Component kinds: a single range (default), `product` (multiply factors), and
`card_brand` (Visa GCAR / Mastercard ADC charges with account thresholds and
chip rules; see card_brand_charges).

Frequency is sampled once per year, so uncertainty about the *rate* (not just
year-to-year luck) widens the tail. Controls multiply individual inputs by an
uncertain factor, also sampled once per year.

Common random numbers: each model input draws from its own named random stream
and event counts come from an inverse-CDF Poisson on a shared uniform, so a
"with control" or sensitivity run differs from the baseline only by the change
being tested.
"""

from __future__ import annotations

import copy
import hashlib
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import yaml

Z95 = 1.6448536269514722  # standard normal 95th percentile
CARD_BRAND_FACTORS = ("in_store_transactions_per_store_per_year", "stores_in_chain",
                      "chain_wide_probability", "card_share", "days_undetected",
                      "unique_card_factor", "non_chip_share", "per_card_charge")
SHARE_FACTORS = ("chain_wide_probability", "card_share", "unique_card_factor", "non_chip_share",
                 "hybrid_terminal_share", "relief_disqualified_probability")


# ---------------------------------------------------------------------------
# Loading & validation
# ---------------------------------------------------------------------------
class AssumptionError(ValueError):
    """Raised when assumptions.yaml contains an invalid or inconsistent input."""


def load_assumptions(path: str | Path) -> dict:
    with open(path, encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    validate_assumptions(cfg)
    return cfg


def pert_mean(lo: float, ml: float, hi: float) -> float:
    return (lo + 4 * ml + hi) / 6


def point_value(v) -> float:
    """A plain number, or the mean of a range spec (used for context figures)."""
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, dict):
        if v.get("dist") == "pert":
            return pert_mean(v["min"], v["most_likely"], v["max"])
        if v.get("dist") == "constant":
            return float(v["value"])
        if v.get("dist") == "lognormal":
            ln05, ln95 = np.log(v["p05"]), np.log(v["p95"])
            mu, sigma = (ln05 + ln95) / 2, (ln95 - ln05) / (2 * Z95)
            return float(np.exp(mu + sigma ** 2 / 2))
    raise AssumptionError(f"cannot take a point value of {v!r}")


def derived_values(profile: dict) -> dict:
    """Values computed from the business profile (never entered directly)."""
    out = {}
    sales, basket = profile.get("annual_in_store_sales_per_store"), profile.get("avg_in_store_basket")
    if isinstance(sales, (int, float)) and isinstance(basket, (int, float)) and basket > 0:
        per_store = sales / basket
        out["in_store_transactions_per_store_per_year"] = per_store
        if isinstance(profile.get("stores"), (int, float)):
            out["in_store_transactions_chain_per_year"] = per_store * profile["stores"]
    return out


def _check_dist(spec: dict, where: str, profile: dict) -> None:
    if "ref" in spec:
        _resolve_ref(spec["ref"], profile, where)
        return
    dist = spec.get("dist")
    if dist == "pert":
        lo, ml, hi = spec.get("min"), spec.get("most_likely"), spec.get("max")
        if None in (lo, ml, hi):
            raise AssumptionError(f"{where}: PERT needs min, most_likely and max")
        if not lo <= ml <= hi:
            raise AssumptionError(f"{where}: need min <= most_likely <= max, got {lo}, {ml}, {hi}")
    elif dist == "lognormal":
        p05, p95 = spec.get("p05"), spec.get("p95")
        if p05 is None or p95 is None:
            raise AssumptionError(f"{where}: lognormal needs p05 and p95")
        if not 0 < p05 < p95:
            raise AssumptionError(f"{where}: lognormal needs 0 < p05 < p95, got {p05}, {p95}")
        cap = spec.get("cap")
        if cap is not None and cap <= p95:
            raise AssumptionError(f"{where}: cap ({cap}) must exceed p95 ({p95})")
    elif dist == "constant":
        if "value" not in spec:
            raise AssumptionError(f"{where}: constant needs a value")
    else:
        raise AssumptionError(f"{where}: unknown dist '{dist}' (use pert, lognormal, constant or ref)")


def _check_probability(p, where: str) -> None:
    if not 0 <= p <= 1:
        raise AssumptionError(f"{where}: probability must be between 0 and 1, got {p}")


def _check_card_brand(comp: dict, where: str) -> None:
    rules = comp.get("brand_rules") or {}
    if not rules:
        raise AssumptionError(f"{where}: card_brand component needs brand_rules")
    needed = list(CARD_BRAND_FACTORS)
    for r in rules.values():
        if r.get("relief_basis", "chip_share") != "chip_share":
            needed.append(r["relief_basis"])
        if r.get("relief_disqualifier"):
            needed.append(r["relief_disqualifier"])
        if r.get("exclude_share"):
            needed.append(r["exclude_share"])
    missing = [f for f in needed if f not in comp.get("factors", {})]
    if missing:
        raise AssumptionError(f"{where}: card_brand component needs factors {missing}")
    for f in SHARE_FACTORS:
        spec = comp["factors"].get(f)
        if spec is None:
            continue
        lo_hi = ((spec["min"], spec["max"]) if spec.get("dist") == "pert"
                 else (spec["value"], spec["value"]) if spec.get("dist") == "constant" else (0, 1))
        if lo_hi[0] < 0 or lo_hi[1] > 1:
            raise AssumptionError(f"{where}.factors.{f}: a share must be between 0 and 1")
    total_share = 0.0
    for brand, r in rules.items():
        w = f"{where}.brand_rules.{brand}"
        if not 0 < r.get("volume_share", 0) <= 1:
            raise AssumptionError(f"{w}: volume_share must be in (0, 1]")
        total_share += r["volume_share"]
        if r.get("count", "all") not in ("all", "non_chip"):
            raise AssumptionError(f"{w}: count must be 'all' or 'non_chip'")
        thresholds = np.atleast_1d(r.get("min_accounts", 0))
        if (thresholds < 0).any():
            raise AssumptionError(f"{w}: min_accounts must be >= 0")
        for key in ("chip_halve_at", "chip_waive_at"):
            if r.get(key) is not None and not 0 <= r[key] <= 1:
                raise AssumptionError(f"{w}: {key} must be between 0 and 1")
        if r.get("chip_halve_at") is not None and r.get("chip_waive_at") is not None \
                and r["chip_halve_at"] > r["chip_waive_at"]:
            raise AssumptionError(f"{w}: chip_halve_at must be <= chip_waive_at")
    if total_share > 1 + 1e-9:
        raise AssumptionError(f"{where}: brand volume shares add up to more than 100%")


def _check_probability_rule(rule: dict, scenario: dict, where: str, profile: dict) -> None:
    sources = {c["name"]: c for c in scenario["loss_components"]}
    src = sources.get(rule.get("source"))
    if src is None or src.get("kind") != "card_brand":
        raise AssumptionError(f"{where}: source must name a card_brand component in this scenario")
    when = rule.get("when", {})
    if when.get("path") not in (None, "single_store", "chain_wide"):
        raise AssumptionError(f"{where}: when.path must be single_store or chain_wide")
    _check_dist(rule["probability"], f"{where}.probability", profile)
    spec = rule["probability"]
    if spec.get("dist") == "pert" and (spec["min"] < 0 or spec["max"] > 1):
        raise AssumptionError(f"{where}.probability: must be between 0 and 1")
    _check_probability(rule.get("otherwise", 1.0), f"{where}.otherwise")


def validate_assumptions(cfg: dict) -> None:
    sim = cfg.get("simulation", {})
    if sim.get("iterations", 0) < 10_000:
        raise AssumptionError("simulation.iterations must be at least 10,000")
    profile = cfg.get("business_profile", {})

    for s_name, sc in cfg["scenarios"].items():
        if "lef" in sc:
            if "tef" in sc or "vulnerability" in sc:
                raise AssumptionError(f"{s_name}: give either lef or tef + vulnerability, not both")
            _check_dist(sc["lef"], f"{s_name}.lef", profile)
            if sc["lef"].get("min", 0) < 0:
                raise AssumptionError(f"{s_name}.lef: frequency cannot be negative")
        else:
            if "tef" not in sc or "vulnerability" not in sc:
                raise AssumptionError(f"{s_name}: needs lef, or both tef and vulnerability")
            _check_dist(sc["tef"], f"{s_name}.tef", profile)
            _check_dist(sc["vulnerability"], f"{s_name}.vulnerability", profile)
            if sc["vulnerability"].get("dist") == "pert" and sc["vulnerability"]["max"] > 1:
                raise AssumptionError(f"{s_name}.vulnerability: max must be <= 1 (it is a probability)")
        names = set()
        for comp in sc["loss_components"]:
            where = f"{s_name}.loss.{comp['name']}"
            if comp["name"] in names:
                raise AssumptionError(f"{where}: duplicate component name")
            names.add(comp["name"])
            _check_probability(comp.get("probability", 1.0), where)
            if comp.get("probability_rule"):
                _check_probability_rule(comp["probability_rule"], sc, f"{where}.probability_rule", profile)
            kind = comp.get("kind")
            if kind in ("product", "card_brand"):
                for f_name, f_spec in comp["factors"].items():
                    _check_dist(f_spec, f"{where}.factors.{f_name}", profile)
                if kind == "card_brand":
                    _check_card_brand(comp, where)
            elif kind is None:
                _check_dist(comp, where, profile)
            else:
                raise AssumptionError(f"{where}: unknown kind '{kind}'")

    for c_name, ctl in cfg.get("controls", {}).items():
        if ctl["applies_to"] not in cfg["scenarios"]:
            raise AssumptionError(f"control {c_name}: unknown scenario '{ctl['applies_to']}'")
        cost = ctl["cost"]
        if cost.get("amortization_years", 1) <= 0:
            raise AssumptionError(f"control {c_name}: amortization_years must be > 0")
        if annualized_cost(cost) <= 0:
            raise AssumptionError(f"control {c_name}: annualized cost must be > 0 to compute ROSI")
        sc = cfg["scenarios"][ctl["applies_to"]]
        for eff in ctl["effects"]:
            where = f"control {c_name} -> {eff['target']}"
            if eff["multiplier"].get("dist") == "effectiveness":
                _check_effectiveness(eff["multiplier"], where, profile)
            else:
                _check_dist(eff["multiplier"], where, profile)
            _check_target(eff["target"], sc, f"control {c_name}")


def _spec_bounds(spec: dict, profile: dict) -> tuple[float, float]:
    """(lowest, highest) value a pert / constant / ref spec can take."""
    if "ref" in spec:
        v = _resolve_ref(spec["ref"], profile)
        return v, v
    if spec.get("dist") == "constant":
        return float(spec["value"]), float(spec["value"])
    if spec.get("dist") == "pert":
        return float(spec["min"]), float(spec["max"])
    raise AssumptionError("effectiveness factors must be pert, constant or ref")


def _check_effectiveness(spec: dict, where: str, profile: dict) -> None:
    """Effectiveness form: multiplier = 1 - scale x product(factors), each factor in [0, 1]."""
    factors = spec.get("factors")
    if not factors:
        raise AssumptionError(f"{where}: effectiveness needs at least one factor")
    for f_name, f_spec in factors.items():
        fw = f"{where}.factors.{f_name}"
        _check_dist(f_spec, fw, profile)
        try:
            lo, hi = _spec_bounds(f_spec, profile)
        except AssumptionError as e:
            raise AssumptionError(f"{fw}: {e}") from None
        if lo < 0 or hi > 1:
            raise AssumptionError(f"{fw}: effectiveness factors must be between 0 and 1, got {lo}-{hi}")
    if spec.get("scale", 1.0) < 0:
        raise AssumptionError(f"{where}: scale must be >= 0")


def max_effectiveness(spec: dict, profile: dict | None = None) -> float:
    """Largest reduction (1 - multiplier) a control multiplier spec can imply, before capping."""
    profile = profile or {}
    if spec.get("dist") == "effectiveness":
        out = spec.get("scale", 1.0)
        for f_spec in spec["factors"].values():
            lo, hi = _spec_bounds(f_spec, profile)
            out *= (1 - lo) if f_spec.get("complement") else hi
        return out
    return 1.0 - min(spec[k] for k in ("min", "most_likely", "max", "value") if spec.get(k) is not None)


def _check_target(target: str, scenario: dict, where: str) -> None:
    parts = target.split(".")
    freq_targets = [["lef"]] if "lef" in scenario else [["tef"], ["vulnerability"]]
    if parts in freq_targets:
        return
    comps = {c["name"]: c for c in scenario["loss_components"]}
    if parts[0] != "loss" or len(parts) < 2 or parts[1] not in comps:
        raise AssumptionError(f"{where}: target '{target}' does not match any input")
    comp = comps[parts[1]]
    if len(parts) == 2 or parts[2:] == ["probability"]:
        return
    if len(parts) == 4 and parts[2] == "factors" and parts[3] in comp.get("factors", {}):
        return
    raise AssumptionError(f"{where}: target '{target}' does not match any input")


def _resolve_ref(ref: str, profile: dict, where: str = "") -> float:
    prefix, _, key = ref.partition(".")
    if prefix == "business_profile" and key in profile:
        val = profile[key]
        if not isinstance(val, (int, float)):
            raise AssumptionError(f"{where}: ref '{ref}' points at a range; refs need a single number")
        return float(val)
    if prefix == "derived":
        d = derived_values(profile)
        if key in d:
            return float(d[key])
    raise AssumptionError(f"{where}: unknown ref '{ref}'")


def annualized_cost(cost: dict) -> float:
    return cost.get("upfront", 0) / cost.get("amortization_years", 1) + cost.get("annual", 0)


# ---------------------------------------------------------------------------
# Sampling
# ---------------------------------------------------------------------------
def sample(spec: dict, n: int, rng: np.random.Generator, profile: dict) -> np.ndarray:
    """Draw n samples from a distribution spec (see assumptions.yaml header)."""
    if "ref" in spec:
        return np.full(n, _resolve_ref(spec["ref"], profile))
    dist = spec["dist"]
    if dist == "effectiveness":
        # multiplier = 1 - scale x product of factors (complement: true uses 1 - factor)
        eff = np.ones(n)
        for f_spec in spec["factors"].values():
            x = sample(f_spec, n, rng, profile)
            eff *= (1.0 - x) if f_spec.get("complement") else x
        return 1.0 - np.clip(eff * spec.get("scale", 1.0), 0.0, 1.0)
    if dist == "constant":
        return np.full(n, float(spec["value"]))
    if dist == "pert":
        lo, ml, hi = float(spec["min"]), float(spec["most_likely"]), float(spec["max"])
        if hi == lo:
            return np.full(n, lo)
        a = 1 + 4 * (ml - lo) / (hi - lo)
        b = 1 + 4 * (hi - ml) / (hi - lo)
        return lo + rng.beta(a, b, n) * (hi - lo)
    if dist == "lognormal":
        ln05, ln95 = np.log(spec["p05"]), np.log(spec["p95"])
        mu, sigma = (ln05 + ln95) / 2, (ln95 - ln05) / (2 * Z95)
        x = rng.lognormal(mu, sigma, n)
        if spec.get("cap") is not None:
            x = np.minimum(x, spec["cap"])
        return x
    raise AssumptionError(f"unknown dist {dist}")


def poisson_from_uniform(u: np.ndarray, lam: np.ndarray) -> np.ndarray:
    """Inverse-CDF Poisson: smallest k with CDF(k; lam) >= u.

    Using a shared u across runs makes counts monotone in lam, so a control that
    lowers the rate never *adds* events in any simulated year.
    """
    n = np.zeros(u.shape, dtype=np.int64)
    p = np.exp(-lam)
    cdf = p.copy()
    k = 0
    active = u > cdf
    while active.any() and k < 10_000:
        n[active] += 1
        k += 1
        p = p * lam / k
        cdf = cdf + p
        active = u > cdf
    return n


class Streams:
    """Independent, reproducible random stream per named model input."""

    def __init__(self, seed: int, scenario: str):
        self.seed, self.scenario = seed, scenario

    def __call__(self, name: str) -> np.random.Generator:
        digest = hashlib.sha256(f"{self.seed}|{self.scenario}|{name}".encode()).digest()
        return np.random.default_rng(int.from_bytes(digest[:8], "little"))


# ---------------------------------------------------------------------------
# Card-brand charges
# ---------------------------------------------------------------------------
def card_brand_charges(f: dict[str, np.ndarray], rules: dict,
                       rng: np.random.Generator) -> tuple[np.ndarray, dict]:
    """Per-event Visa GCAR / Mastercard ADC charges.

    exposure path  = chain-wide with probability chain_wide_probability (all
                     stores' volume exposed), else single-store (one store's volume)
    cards exposed  = transactions/yr on that path x card share x days undetected/365
                     x unique-card factor
    per brand:
      accounts     = cards exposed x brand volume share
                     (x non-chip share if count == "non_chip": chip safe harbor)
      threshold    = min_accounts (a list = one value sampled uniformly per event)
                     AND accounts x per-card charge >= min_recovery (if given)
      relief share = chip-read share (1 - non-chip) by default, or the factor named
                     in relief_basis (e.g. hybrid_terminal_share)
      charge       = accounts x per-card charge, x 0.5 if relief share >= chip_halve_at,
                     x 0 if relief share >= chip_waive_at; relief is lost (x 1) when
                     the event is disqualified (probability = factor in relief_disqualifier)
    """
    clip = lambda x: np.clip(x, 0.0, 1.0)  # noqa: E731
    n = f["per_card_charge"].size
    chain = rng.random(n) < clip(f["chain_wide_probability"])  # path draw comes first
    txns = f["in_store_transactions_per_store_per_year"] * np.where(chain, f["stores_in_chain"], 1.0)
    cards = txns * clip(f["card_share"]) * f["days_undetected"] / 365.0 * clip(f["unique_card_factor"])
    non_chip = clip(f["non_chip_share"])
    charge = f["per_card_charge"]
    total = np.zeros(n)
    any_charged = np.zeros(n, dtype=bool)
    diag: dict[str, np.ndarray] = {"cards_exposed": cards, "chain_wide": chain}
    for brand, r in rules.items():
        accounts = cards * r["volume_share"]
        if r.get("count", "all") == "non_chip":
            accounts = accounts * non_chip
        if r.get("exclude_share"):   # e.g. mag-stripe-only accounts don't count
            accounts = accounts * (1.0 - clip(f[r["exclude_share"]]))
        options = np.atleast_1d(np.asarray(r.get("min_accounts", 0), dtype=float))
        u = rng.random(n)  # always drawn, so streams stay aligned across runs
        threshold = options[np.minimum((u * options.size).astype(int), options.size - 1)]
        met = accounts >= threshold
        if r.get("min_recovery") is not None:
            met &= accounts * charge >= r["min_recovery"]
        basis = r.get("relief_basis", "chip_share")
        share = 1.0 - non_chip if basis == "chip_share" else clip(f[basis])
        mult = np.ones(n)
        if r.get("chip_halve_at") is not None:
            mult = np.where(share >= r["chip_halve_at"], 0.5, mult)
        if r.get("chip_waive_at") is not None:
            mult = np.where(share >= r["chip_waive_at"], 0.0, mult)
        if r.get("relief_disqualifier"):
            disq = rng.random(n) < clip(f[r["relief_disqualifier"]])
            mult = np.where(disq, 1.0, mult)
            diag[f"{brand}_relief_disqualified"] = disq
        amount = np.where(met, accounts * charge * mult, 0.0)
        total += amount
        any_charged |= amount > 0
        diag[f"{brand}_eligible_accounts"] = accounts
        diag[f"{brand}_threshold_met"] = met
        diag[f"{brand}_charged"] = amount > 0
        diag[f"{brand}_amount"] = amount
    diag["any_brand_charge"] = any_charged
    return total, diag


# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------
@dataclass
class ScenarioResult:
    name: str
    label: str
    annual_loss: np.ndarray            # shape (iterations,)
    lef: np.ndarray                    # expected loss events per year, per iteration
    events: np.ndarray                 # realised loss events per year
    event_loss: np.ndarray             # loss per individual event (all events pooled)
    year_of_event: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=int))
    component_annual: dict[str, np.ndarray] = field(default_factory=dict)
    component_labels: dict[str, str] = field(default_factory=dict)
    diagnostics: dict[str, np.ndarray] = field(default_factory=dict)  # per-event arrays


def _rule_probability(rule: dict, diagnostics: dict, n: int, rng: np.random.Generator,
                      profile: dict) -> np.ndarray:
    """Per-event probability from a probability_rule.

    Events matching `when` (exposure path and/or cards exposed below a threshold,
    read from the `source` card_brand component) get a probability drawn from
    `probability`; all other events get `otherwise`.
    """
    src, when = rule["source"], rule.get("when", {})
    cond = np.ones(n, dtype=bool)
    chain = diagnostics[f"{src}.chain_wide"]
    if when.get("path") == "single_store":
        cond &= ~chain
    elif when.get("path") == "chain_wide":
        cond &= chain
    if when.get("cards_exposed_below") is not None:
        cond &= diagnostics[f"{src}.cards_exposed"] < when["cards_exposed_below"]
    p_alt = sample(rule["probability"], n, rng, profile)
    return np.where(cond, p_alt, float(rule.get("otherwise", 1.0)))


def _by_event(mult, year_of_event):
    """Map a per-year multiplier (array) or scalar 1.0 onto individual events."""
    return mult[year_of_event] if isinstance(mult, np.ndarray) else mult


def simulate_scenario(cfg: dict, name: str, controls: list[str] | None = None,
                      iterations: int | None = None) -> ScenarioResult:
    """Simulate one scenario, optionally with one or more controls applied."""
    sc = cfg["scenarios"][name]
    profile = cfg.get("business_profile", {})
    n = int(iterations or cfg["simulation"]["iterations"])
    streams = Streams(cfg["simulation"]["seed"], name)

    # Control multipliers: one draw per simulated year per effect.
    mult: dict[str, np.ndarray] = {}
    for c in controls or []:
        ctl = cfg["controls"][c]
        if ctl["applies_to"] != name:
            continue
        for eff in ctl["effects"]:
            draw = sample(eff["multiplier"], n, streams(f"ctl|{c}|{eff['target']}"), profile)
            mult[eff["target"]] = mult.get(eff["target"], 1.0) * draw

    def m(target: str):
        return mult.get(target, 1.0)

    # --- Frequency --------------------------------------------------------
    if "lef" in sc:  # frequency estimated directly as loss events / year
        lef = sample(sc["lef"], n, streams("lef"), profile) * m("lef")
    else:
        tef = sample(sc["tef"], n, streams("tef"), profile) * m("tef")
        vuln = np.clip(sample(sc["vulnerability"], n, streams("vulnerability"), profile)
                       * m("vulnerability"), 0, 1)
        lef = tef * vuln
    events = poisson_from_uniform(streams("event_count").random(n), lef)

    # --- Magnitude (per event) ---------------------------------------------
    total_events = int(events.sum())
    year_of_event = np.repeat(np.arange(n), events)
    event_loss = np.zeros(total_events)
    component_annual, component_labels, diagnostics = {}, {}, {}

    # Pass 1: amounts (before occurrence) and diagnostics for every component, so a
    # component's probability_rule can depend on another component's per-event state.
    amounts = {}
    for comp in sc["loss_components"]:
        cname = comp["name"]
        kind = comp.get("kind")
        if kind in ("product", "card_brand"):
            f = {}
            for f_name, f_spec in comp["factors"].items():
                v = sample(f_spec, total_events, streams(f"loss|{cname}|{f_name}"), profile)
                f[f_name] = v * _by_event(m(f"loss.{cname}.factors.{f_name}"), year_of_event)
            if kind == "product":
                amount = np.prod(np.vstack(list(f.values())), axis=0) if f else np.ones(total_events)
            else:
                amount, diag = card_brand_charges(f, comp["brand_rules"],
                                                  streams(f"loss|{cname}|thresholds"))
                diagnostics.update({f"{cname}.{k}": v for k, v in diag.items()})
        else:
            amount = sample(comp, total_events, streams(f"loss|{cname}"), profile)
        amounts[cname] = amount * _by_event(m(f"loss.{cname}"), year_of_event)

    # Pass 2: does each component occur in each event?
    for comp in sc["loss_components"]:
        cname = comp["name"]
        amount = amounts[cname]
        p_base = comp.get("probability", 1.0)
        rule = comp.get("probability_rule")
        if rule:
            p_base = _rule_probability(rule, diagnostics, total_events,
                                       streams(f"loss|{cname}|rule_p"), profile)
        p_event = np.clip(p_base * _by_event(m(f"loss.{cname}.probability"), year_of_event), 0, 1)
        occurs = streams(f"loss|{cname}|occurs").random(total_events) < p_event
        if rule:
            diagnostics[f"{cname}.occurs"] = occurs
        amount = np.where(occurs, amount, 0.0)

        event_loss += amount
        component_annual[cname] = np.bincount(year_of_event, weights=amount, minlength=n)
        component_labels[cname] = comp.get("label", cname)

    annual = np.bincount(year_of_event, weights=event_loss, minlength=n)
    return ScenarioResult(name, sc.get("label", name), annual, lef, events, event_loss,
                          year_of_event, component_annual, component_labels, diagnostics)


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------
def summarize(annual: np.ndarray) -> dict:
    """Headline metrics for an array of simulated annual losses."""
    n = annual.size
    return {
        "ale": float(annual.mean()),
        "ale_std_error": float(annual.std(ddof=1) / np.sqrt(n)),
        "median": float(np.percentile(annual, 50)),
        "p90": float(np.percentile(annual, 90)),
        "p95": float(np.percentile(annual, 95)),
        "p99": float(np.percentile(annual, 99)),
        "prob_any_loss": float((annual > 0).mean()),
        "max_simulated": float(annual.max()),
    }


def exceedance_curve(annual: np.ndarray, thresholds: np.ndarray) -> np.ndarray:
    """P(annual loss > x) for each threshold x."""
    s = np.sort(annual)
    return 1.0 - np.searchsorted(s, thresholds, side="right") / s.size


def rosi(ale_before: float, ale_after: float, cost_per_year: float) -> float:
    """Return on security investment = (risk reduction - cost) / cost."""
    return (ale_before - ale_after - cost_per_year) / cost_per_year


# ---------------------------------------------------------------------------
# Sensitivity helpers
# ---------------------------------------------------------------------------
_SCALABLE = ("min", "most_likely", "max", "p05", "p95", "cap", "value")


def _get_input(scenario: dict, path: str) -> dict:
    parts = path.split(".")
    if parts[0] in ("lef", "tef", "vulnerability"):
        return scenario[parts[0]]
    comp = {c["name"]: c for c in scenario["loss_components"]}[parts[1]]
    if len(parts) == 2:
        return comp
    return comp["factors"][parts[3]]


def scale_input(cfg: dict, scenario: str, path: str, factor: float,
                cap: float | None = None) -> dict:
    """Copy of cfg with one input range multiplied by factor (optionally capped).

    Every range parameter is scaled, so each sampled value scales exactly and the
    run shares random numbers with the baseline.
    """
    out = copy.deepcopy(cfg)
    spec = _get_input(out["scenarios"][scenario], path)
    for key in _SCALABLE:
        if spec.get(key) is not None:
            v = spec[key] * factor
            spec[key] = min(v, cap) if cap is not None else v
    return out


def scale_frequency(cfg: dict, scenario: str, factor: float) -> dict:
    """Copy of cfg with one scenario's frequency (lef, or tef) multiplied by factor."""
    sc = cfg["scenarios"][scenario]
    return scale_input(cfg, scenario, "lef" if "lef" in sc else "tef", factor)


def scale_effectiveness(cfg: dict, control: str, factor: float) -> dict:
    """Copy of cfg with one control's effectiveness scaled by factor.

    Effectiveness = the reduction a multiplier implies (1 - multiplier). Each
    range parameter m becomes 1 - factor * (1 - m), floored at 0 (a control
    can't remove more than 100%). factor 0.5 = half as effective, 1.5 = 50%
    more effective, 0 = no effect at all. For a `dist: effectiveness` multiplier
    the product of factors is scaled instead, and sample() caps it at 100%.
    """
    out = copy.deepcopy(cfg)
    for eff in out["controls"][control]["effects"]:
        spec = eff["multiplier"]
        if spec.get("dist") == "effectiveness":  # scale the product; sample() caps it at 100%
            spec["scale"] = spec.get("scale", 1.0) * factor
            continue
        for key in _SCALABLE:
            if spec.get(key) is not None:
                spec[key] = max(0.0, 1.0 - factor * (1.0 - spec[key]))
    return out


# ---------------------------------------------------------------------------
# Citation helpers
# ---------------------------------------------------------------------------
_UNSOURCED_PREFIXES = ("PLACEHOLDER", "TO SOURCE")


def _walk_inputs(cfg: dict):
    """Yield (path, citations) for every input that should carry a citation."""
    bpc = cfg.get("business_profile_citations", {})
    for key in cfg.get("business_profile", {}):
        yield f"business_profile.{key}", bpc.get(key)
    for s_name, sc in cfg["scenarios"].items():
        for freq in ("lef", "tef", "vulnerability"):
            if freq in sc:
                yield f"{s_name}.{freq}", sc[freq].get("citations")
        for comp in sc["loss_components"]:
            base = f"{s_name}.loss.{comp['name']}"
            if comp.get("kind") in ("product", "card_brand"):
                for f_name, f_spec in comp["factors"].items():
                    if "ref" not in f_spec:
                        yield f"{base}.factors.{f_name}", f_spec.get("citations")
                for brand, rule in (comp.get("brand_rules") or {}).items():
                    yield f"{base}.brand_rules.{brand}", rule.get("citations")
            else:
                yield base, comp.get("citations")
            if comp.get("probability_rule"):
                yield f"{base}.probability_rule", comp["probability_rule"].get("citations")
    for c_name, ctl in cfg.get("controls", {}).items():
        yield f"controls.{c_name}.cost", ctl["cost"].get("citations")
        for eff in ctl["effects"]:
            base = f"controls.{c_name}.effect -> {eff['target']}"
            if eff["multiplier"].get("dist") == "effectiveness":
                for f_name, f_spec in eff["multiplier"]["factors"].items():
                    yield f"{base}.{f_name}", f_spec.get("citations")
            else:
                yield base, eff.get("citations")


def _text(c) -> str:
    return str(c.get("your_citation", "")).strip()


def _is_unsourced(citations) -> bool:
    if not citations:
        return True
    return any(not _text(c) or _text(c).upper().startswith(_UNSOURCED_PREFIXES) for c in citations)


def uncited_inputs(cfg: dict) -> list[str]:
    """Paths of inputs with no citation or a PLACEHOLDER / TO SOURCE citation."""
    return [p for p, cits in _walk_inputs(cfg) if _is_unsourced(cits)]


def analyst_estimates(cfg: dict) -> list[str]:
    """Paths of inputs that rest (wholly or partly) on a labelled analyst estimate."""
    return [p for p, cits in _walk_inputs(cfg)
            if any(_text(c).lower().startswith("analyst estimate") for c in (cits or []))]
