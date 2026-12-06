# Cyber Risk in Dollars: 5-Store Convenience Chain

*A FAIR-model, Monte Carlo estimate of what cyber incidents could cost the business each year, and which security spending pays for itself.*

**See the results:** run `python run_analysis.py --open` to run the model and open **`outputs/report.html`** in your browser (or run it without `--open` and open the file yourself). It's an interactive report with headline numbers, a verdict for each control, loss-exceedance curves, the Square break-even and the sensitivity charts, in light or dark theme. It's one self-contained file that works offline.

> **Status of the inputs (December 2026)**
> - **Scope:** in-store only. Fuel sales and pump skimming are excluded.
> - **Baseline:** EMV-capable (chip) terminals at every register, as for a typical post-2015 US merchant.
> - **Mastercard rules verified** against the primary source: *Security Rules and Procedures — Merchant Edition, 4 August 2026*, §10.3–10.8.
> - **Sourced:** business size, ransomware and email-fraud loss amounts, card-breach forensic and fine costs, card-brand program rules, all control costs, and the main control-effectiveness figures: MFA 99.22% (Microsoft / Meyer et al. 2023), backups compromised up to 54% (Sophos 2024), ransom payment rate 49% and ransom share of cost ≈ 40% (Sophos 2025), and Visa's 76–87% counterfeit-fraud reduction, used as a *proxy* (see [Sources](#12-sources)). Several non-Mastercard links are secondary summaries.
> - **Analyst estimates (20 inputs, labelled *(analyst estimate)*):** every event frequency, gross margin, and most card-breach inputs: exposure path split, card share, days undetected, unique-card factor, non-chip share, mag-stripe-only share, hybrid-terminal coverage, relief-disqualification probability, PFI probability, brand volume split. Also the terminal control's chain-wide effect, the callback time, the share of email fraud that starts with takeover of our own accounts, and the lower bound of the backups-compromised range. `outputs/results.md` lists them on every run.
> - **Unsourced placeholders: none.** Every input is either sourced or a labelled analyst estimate.

---

## Scenario assumptions

These are stated assumptions of the analysis, not findings.

1. **The chain is hypothetical.** It is a representative small US convenience-store chain (5 stores, sized from NACS industry averages), not a real client.
2. **Card-data exposure, before and after Square.**
   - **Status quo:** a legacy c-store POS where store systems can see unencrypted card data. So 20% of card breaches are chain-wide (POS malware / back-office) *(analyst estimate)*.
   - **After Square:** no store POS or back-office system handles unencrypted card data, because card data is encrypted at the reader.
   - **Caveat:** Square is **not** a PCI-listed validated P2PE solution. Its reader is listed only under PCI PTS (device hardware), and Square staff say it has not gone through P2PE validation. So:
     - (a) Square's cut to the chain-wide share (0.20 → 0.05–0.15) is an **analyst estimate**, not a validated property.
     - (b) **PCI scope reduction can't be assumed.** A listed P2PE solution reduces the PCI DSS requirements that apply but doesn't remove them (PCI SSC FAQ 1158). Non-listed encryption can reduce validation effort only after consulting the acquirer or card brands (FAQ 1162).
   - **Alternative scenario, "current POS already encrypts at the reader":** 0% chain-wide. Square adds no security value (ROSI −100%).
   - **Decision rule:** if the status-quo exposure is uncertain, use the **≈ 45% break-even**. Square pays for itself on card-brand liability only if at least that share of card breaches would be chain-wide.
3. **Mastercard §10.5 Criterion C** (payment system not shared with or run by a service provider). Both outcomes are reported side by side, and each applies before and after the switch:

| Criterion C outcome | Square ROSI, status quo (20% chain-wide) | Square ROSI, current POS already encrypts (0%) | Break-even chain-wide share |
|---|---:|---:|---:|
| Met: acquirer-led investigation for eligible incidents (no PFI) | **−47%** | **−100%** | 37% |
| *As modelled:* PFI required 30–70% of the time when eligible | **−57%** | **−100%** | 45% |
| Not met: full PFI every time | **−67%** | **−100%** | 56% |

An acquirer-led investigation is costed at $0 to the merchant. The case where Criterion C holds today but is **lost by switching to Square**, a service provider, is in section 6 (ROSI −143%).

---

## 1. The bottom line

| | Today | With all three controls |
|---|---:|---:|
| **Expected cyber loss per year** (average across many years) | **≈ $60,300** | **≈ $46,200** |
| Chance of at least one incident in a given year | ≈ 35% | ≈ 27% |
| **A bad year** (1-in-20 / 95th percentile) | ≈ $352,000 | ≈ $302,000 |
| **A very bad year** (1-in-100 / 99th percentile) | ≈ $696,000 | ≈ $606,000 |
| Cost of the three controls per year | | ≈ $1,748 |

For scale, the chain's in-store sales are about **$11.2M a year**. In-store gross profit is about **$4.0M** at a 35% average margin *(analyst estimate)*. The expected loss is about 0.5% of sales, or 1.5% of gross profit. A 1-in-20 bad year would cost about 9% of a year's gross profit, and a 1-in-100 year about 18%.

**Recommendation:**
- **Buy MFA + payment callbacks and cloud backups.** Each returns several times its cost (MFA ≈ 2,300%, backups ≈ 580%), and that holds under every assumption tested. With sourced effectiveness both returns are lower than the earlier placeholders gave, and both are conservative: callbacks are given no credit, and backups get credit only for the ransom they make unnecessary.
- **The Square terminal upgrade is not justified on card-brand liability alone for a merchant that already has EMV at every register.**
  - Mastercard's US/Canada hybrid-terminal relief (§10.6.4) waives its charges for a merchant with 95%+ chip-capable coverage.
  - Single-store skimming incidents almost never reach Mastercard's 50,000-account threshold (§10.6.3).
  - So the upgrade avoids about $320 a year for $748 (ROSI −57%).
  - **Decision threshold: the upgrade pays for itself only if at least ≈ 45% of card breaches would be chain-wide** (POS malware / back-office), against the 20% assumed (section 6). The threshold is 37–56% depending on the §10.5 Criterion C outcome (see [Scenario assumptions](#scenario-assumptions)). If the current POS already encrypts at the reader, the upgrade avoids nothing. It could even **increase** losses if moving to Square, a service provider, costs the chain the option of an acquirer-led investigation instead of a PFI (§10.5 Criterion C).
  - Buy the terminals for other reasons (features, fees, compliance effort) if those justify them, not to avoid card-brand charges.

---

## 2. The problem

The chain runs five stores with EMV-capable terminals at every register, has back-office and store computers (6 in total), shares Wi-Fi across devices, and relies on the owner for IT. Three things could plausibly cost real money:

| Scenario | What happens |
|---|---|
| **A. Ransomware** | Malware encrypts the computers and anything else on the network. Ordering, payroll and bookkeeping stop. Criminals demand payment and may threaten to leak stolen data. |
| **B. In-store card-data breach** | Card data is stolen in one of two ways. Most often (80%) a skimmer or overlay sits at **one store**. Less often (20%) POS malware or a compromised back-office system exposes **all five stores**. We pay processor fines and legal counsel, usually a forensic investigation (PFI), and occasionally a card-brand charge. |
| **C. Business email compromise (BEC)** | Someone impersonates a supplier ("our bank details have changed") or hijacks an email account, and we wire a real payment to a criminal. |

---

## 3. The method, in plain English

**FAIR** (Factor Analysis of Information Risk, an open standard maintained by The Open Group) breaks each risk into two questions:

1. **How often?** *Loss Event Frequency*: successful incidents per year *(analyst estimate for all three scenarios)*.
2. **How much each time?** *Loss Magnitude*:
   - **Ransomware and email fraud:** all-in figures from insurance claims data.
   - **Card breach:** built up as described below.

**How a card breach is costed:**

1. **Exposure path:** single-store with 80% probability, chain-wide with 20% *(analyst estimate)*.
2. **Cards exposed** = in-store transactions on the exposed path (one store ≈ 292,000 a year; all five ≈ 1.46M) × card share × days undetected ÷ 365 × unique-card factor *(all analyst estimates)*.
3. **Forensic investigation (PFI)** under Mastercard §10.5. For a smaller merchant with fewer than 50,000 accounts at risk, no compromise in the prior 36 months, and a payment system not shared with or run by a service provider, the acquirer may investigate instead of a PFI. So a single-store incident under 50,000 accounts needs a PFI only 30–70% of the time *(analyst estimate)*; every other incident always needs one.
4. **Processor fines** and **legal counsel** *(analyst estimate)*, every time.
5. **Visa (GCAR)** counts only cards that were **not** chip-read. It charges only if at least 30,000 such accounts are affected **and** the recovery reaches $300,000.
6. **Mastercard (ADC), operational reimbursement only.** The current manual's Mastercard section has no separate fraud-recovery charge.
   - **Accounts counted (§10.6.4 step 1):** at-risk Mastercard chip-card accounts, **excluding mag-stripe-only cards** (1–8% of cards, *analyst estimate*).
   - **Threshold (§10.6.3):** 50,000 or more such accounts.
   - **US/Canada hybrid-terminal relief (§10.6.4 step 4):** the charge is **halved** if at least 75% of the merchant's annual *and* in-scope transactions went through chip-capable terminals, and **waived** at 95% or more. Both require no other compromise in the prior 12 months and no stored sensitive authentication data.
   - With EMV at every register, coverage is about 100%. So the charge is waived unless one of those conditions fails, which happens 5–20% of the time *(analyst estimate)*.
7. When a program triggers, it charges $3–$10 per account (reissuance-type costs, not added separately).

**Monte Carlo simulation** plays out **100,000 imaginary years**, drawing from every range each time.

**Controls** change specific inputs. We re-run the same 100,000 years with each control in place.

| Control | What it changes | How the effect is built |
|---|---|---|
| **MFA + callbacks** | How often email fraud succeeds | Cut = 99.22% (MFA vs. account compromise, Microsoft / Meyer et al. 2023) × share of our email fraud that starts with takeover of our own accounts, 30–60% *(analyst estimate)*. That gives a 30–60% cut, about 44% on average. **Callbacks get no credit**, so this ROSI is a floor. |
| **Cloud backups** | Cost per ransomware incident (not how often) | Cut = P(backups survive the attack) × 49% (ransom payment rate, Sophos 2025) × ransom share of incident cost (30–50%, center ≈ 40%, Sophos 2025). P(backups compromised) is 25–54%: the upper bound is 94% attempted × 57% success (Sophos 2024), the lower bound an *analyst estimate* for offline / immutable backups. That gives about a 12% cut on average. No credit for faster recovery. |
| **Square E2EE + tamper inspections** | (1) Share of breaches that are chain-wide; (2) share of card transactions not chip-read | (1) 0.20 → 0.05–0.15 *(analyst estimate)*. (2) Cut by 76–87% (Visa counterfeit-fraud reduction at chip-enabled merchants), **a proxy** (section 6). |

**Lost sales are valued at gross margin.** Net profit per transaction (−$0.07, NACS) is context only.

---

## 4. How to read the results

| Term | What it means | How to use it |
|---|---|---|
| **ALE: Annualized Loss Expectancy** | The average annual loss across all simulated years. | The number to budget against and to compare with what controls cost. |
| **90th / 95th / 99th percentile** | A loss exceeded in only 1 year in 10, 20 or 100. | "How bad could a bad year get?" Use it for reserves and for sizing insurance. |
| **Loss exceedance curve** | For any dollar amount, the chance that annual losses reach at least that much. | A control that moves the curve down and to the left makes losses smaller and rarer. |
| **ROSI** | (loss avoided per year − control cost per year) ÷ control cost per year. | Above 0% means the control pays for itself; −100% means it avoids nothing; below −100% means it adds losses. |
| **Break-even** | The share of a scenario's expected loss a control must remove to pay for itself. | Low = safe even if the control underperforms. |

**Why some percentiles show $0:** if a scenario's annual chance is below 10%, its 90th percentile is $0. Ransomware (8.7%) and card breach (5.9%) are examples. Read the curve in those cases.

---

## 5. Key findings

### What changed in this revision (before → after)

| | Before (placeholder effectiveness) | **After (sourced effectiveness, December 2026)** |
|---|---:|---:|
| Backups: share of ransomware loss removed | 35.0% | **11.8%** |
| MFA + callbacks: share of email-fraud loss removed | 73.2% | **44.2%** |
| Square: non-chip share after the upgrade (most likely) | 80% of today's | **18.5% of today's** |
| **ROSI: cloud backups** | 1,924% | **580%** |
| **ROSI: Square E2EE + tamper inspections** | −57% | **−57%** |
| **ROSI: MFA + callbacks** | 3,848% | **2,283%** |
| **ROSI: all three together** | 1,525% | **704%** |
| Expected loss / yr with all three controls | $31,800 | **$46,200** |
| Inputs still without a citation | 3 | **0** |

Only the control effects changed, so the current-state losses are the same. Backups and MFA are still clearly worth buying, but they avoid much less than the placeholders assumed. The Square ROSI doesn't move: the Visa proxy lowers the non-chip share sharply (Visa-eligible accounts per incident 1,633 → 382), but Visa never triggers at this size, so nothing is saved.

### Current state

| Scenario | Chance of ≥1 incident / yr | Avg cost when it happens | **Expected loss / yr (ALE)** | Share of total | 1-in-20 yr | 1-in-100 yr |
|---|---:|---:|---:|---:|---:|---:|
| Ransomware | 8.7% | ≈ $376,800 | **≈ $34,300** | 56.9% | $319,000 | $663,000 |
| In-store card breach | 5.9% | ≈ $65,000 | **≈ $4,000** | 6.6% | $36,200 | $81,500 |
| Email / invoice fraud | 24.4% | ≈ $77,300 | **≈ $21,900** | 36.4% | $134,000 | $214,000 |
| **All three combined** | **35.1%** | | **≈ $60,300** | 100% | **$352,000** | **$696,000** |

![Loss exceedance curve, current state](outputs/lec_baseline.png)

### Card-breach detail

| | Today | With Square E2EE + tamper inspections |
|---|---:|---:|
| Share of incidents on the chain-wide path | 20% | 10% |
| Cards exposed per incident (mean) | 71,600 | 55,200 |
| Chance a PFI is required, per incident | 69% | 65% |
| Mastercard 50,000-account threshold met, per incident | 17.2% | 8.5% |
| **Chance any card-brand charge triggers, per incident** | **1.6%** | **0.7%** |
| … for a single-store incident | 0.0% | 0.0% |
| … for a chain-wide incident | 8.0% | 7.2% |
| **Chance any card-brand charge triggers, per year** | **0.10%** | **0.04%** |
| Average card-brand charge when triggered | $453,000 | $451,000 |

- **Where the card-breach cost comes from:** PFI forensics 32%, processor fines 30%, legal counsel 27%, card-brand charges 11%.
- **Visa never triggers.**
- **Mastercard charges** arise only when a chain-wide incident clears 50,000 accounts **and** the hybrid-terminal relief is lost. When that happens, the charge averages about $453,000.

### Tail risks not in the model (Mastercard SRP Chapter 10)
- **§10.6.1:** Mastercard may assess up to **USD 100,000 per PCI violation**. A finding of several violations after a breach could exceed every card-breach figure above.
- **§10.8:** contesting an assessment carries a **USD 5,000 appeal fee**.
- **Repeat compromise:** Mastercard can require a new PFI and up to $25,000 more for a second compromise within 36 months (secondary source). A prior compromise also voids the hybrid-terminal relief (within 12 months) and the acquirer-investigation option (within 36 months).

### Control costs

| Control | Calculation | Cost per year |
|---|---|---:|
| Cloud backups (Backblaze Business Backup) | 6 computers × $99/yr; no upfront cost | **$594.00** |
| Square E2EE + tamper inspections | 10 terminals (2 per store) × $299 = $2,990 upfront ÷ 4 years; $0 software; processing fees excluded. **Inspection staff time not costed.** | **$747.50** |
| Hardware-key MFA + callbacks | Keys: Yubico Security Key NFC, 12 × $29 = $348 ÷ 4 years = $87.00. Callbacks: 5 min × 20/month × 12 = 20 hrs × $16/hr = $320.00 *(analyst estimate)* | **$407.00** |
| **Total** | | **$1,748.50** |

*Upgrade option:* YubiKey 5 NFC at $58 each (+$87/yr).

### Return on investment

| Control | Expected loss before → after | Loss avoided / yr | Cost / yr | **ROSI** | Break-even |
|---|---:|---:|---:|---:|---:|
| Cloud backups | $34,300 → $30,300 | $4,000 | $594 | **580%** | 1.7% |
| Square E2EE + tamper inspections | $4,010 → $3,680 | $320 | $748 | **−57%** | 18.7% |
| MFA + callbacks | $21,900 → $12,200 | $9,700 | $407 | **2,283%** | 1.9% |
| **All three together** | **$60,300 → $46,200** | **$14,100** | **$1,748** | **704%** | **2.9%** |

![How each control shifts the curve](outputs/lec_controls.png)

![Loss avoided vs. cost](outputs/control_value.png)

---

## 6. Where the conclusions are fragile

Reading Chapter 10 settled two earlier open questions:
- **(a) Which accounts count:** Mastercard counts at-risk chip-card accounts and excludes mag-stripe-only cards (§10.6.4 step 1).
- **(c) Whether the relief covers US merchants:** it does (§10.6.4 step 4).

The questions that remain open are shown below. Each row changes one thing.

| Case | Card-breach ALE | Combined ALE | Card-brand charge per incident | Loss avoided / yr | **Terminal ROSI** |
|---|---:|---:|---:|---:|---:|
| As modelled | $4,000 | $60,300 | 1.6% | $320 | **−57%** |
| **(b)** Every incident **single-store** | $3,400 | $59,700 | 0.0% | $0 | **−100%** |
| **(b)** Every incident **chain-wide** | $6,700 | $62,900 | 9.1% | $1,700 | **+125%** |
| **(d)** PFI always required (Criterion C never met) | $4,600 | $60,800 | 1.6% | $250 | **−67%** |
| **(d)** Criterion C met today, **lost after switching to Square** | $4,000 | $60,300 | 1.6% | −$320 | **−143%** |

**What would settle each:**
- **(b) Single-store or chain-wide:** whether any store POS or back-office PC ever handles unencrypted card data. The acquirer-confirmed PCI SAQ type or a card-data-flow diagram answers it. If card data never reaches a store computer, chain-wide compromise is close to impossible and the terminals avoid almost nothing.
- **(d) §10.5 Criterion C (system not shared or run by a service provider):** whether the acquirer would treat the current POS setup, and a Square-based one, as shared or service-provider-run. Ask the acquirer directly. **Square is a service provider, so switching to it could remove the acquirer-investigation option and make every incident need a full PFI.** In that case the terminals add about $320 a year in expected losses on top of their cost.

### Decision threshold: break-even share of chain-wide card breaches

**The Square upgrade breaks even (ROSI = 0) when ≈ 45% of card breaches are chain-wide** (44.6% in the model run, accurate to about ±1 point given simulation noise). The model assumes 20%.

- **Above ≈ 45%:** the upgrade pays for itself on card-brand liability alone. ROSI rises to +125% if every breach is chain-wide.
- **Below ≈ 45%:** it doesn't. ROSI falls to −100% if every breach is single-store.
- The threshold assumes everything else is as modelled, including the PFI rule. If switching to Square loses the §10.5 acquirer-investigation option (case d above), the threshold is higher.
- The PCI scoping question in (b) is what tells you which side of the threshold the chain is on.

`run_analysis.py` recomputes the threshold on every run by bisection on the chain-wide share, with and without the control (`outputs/break_even_chain_wide.csv`).

### The Visa figure is a proxy

The 76–87% range used for the terminal control's effect on non-chip share comes from Visa's data on **counterfeit-fraud reduction at chip-enabled merchants**. It measures fraud losses after chip adoption, **not breach probability**. The baseline already has EMV at every register, so here it stands in for how far the new terminals and tamper inspections cut the remaining non-chip transactions.

The control's protective mechanism is **encryption at the reader**, per PCI SSC guidance on point-to-point encryption: card data is encrypted inside the terminal, so POS malware or a compromised back-office PC captures nothing usable. Square is **not** a PCI-listed validated P2PE solution (reader listed only under PCI PTS), so its cut to the chain-wide share is an analyst estimate and no PCI-scope reduction is claimed (FAQs 1158 and 1162; see [Scenario assumptions](#scenario-assumptions)).

The proxy doesn't affect the decision. Non-chip share feeds only Visa's threshold, which is never reached at this size.

**Only one plausible case justifies the terminals on card-brand liability:** most compromises would hit every store at once (≈ 45% or more), and the PCI scoping above would show that. The other two controls are not fragile. Even at half the sourced effectiveness, backups avoid about 3.4× their cost and MFA about 12× (section 7).

---

## 7. Sensitivity: key analyst estimates and control effectiveness

### Analyst estimates, halved or doubled

| Input *(analyst estimates)* | Change | That scenario's ALE | Combined ALE | Combined 1-in-20 yr | ROSI of its control |
|---|---:|---:|---:|---:|---:|
| Ransomware frequency | ×½ | $34,300 → $16,900 | $60,300 → $42,800 | $207,000 | 234% |
| Ransomware frequency | ×2 | $34,300 → $69,300 | $60,300 → $95,200 | $534,000 | 1,273% |
| Card-breach frequency | ×½ | $4,000 → $2,000 | $60,300 → $58,300 | $348,000 | −75% |
| Card-breach frequency | ×2 | $4,000 → $8,200 | $60,300 → $64,400 | $362,000 | −5% |
| Email-fraud frequency | ×½ | $21,900 → $11,100 | $60,300 → $49,400 | $339,000 | 1,126% |
| Email-fraud frequency | ×2 | $21,900 → $43,900 | $60,300 → $82,200 | $385,000 | 4,720% |
| Non-chip share of card transactions | ×½ / ×2 | ≈ $4,000 (no change) | ≈ $60,300 | $352,000 | −57% / −56% |

![Key-input sensitivity](outputs/sensitivity_key_inputs.png)

- **Ransomware frequency still moves the total most** ($43K to $95K).
- **Even doubling the card-breach frequency leaves the terminal ROSI slightly negative** (−5%).
- **Non-chip share doesn't matter**, because it affects only Visa, which never triggers.

### Control effectiveness, 50% lower or higher

| Control | Effectiveness | Share of its scenario's loss removed | Loss avoided / yr | **ROSI** |
|---|---|---:|---:|---:|
| Cloud backups | 50% lower / as modelled / 50% higher | 5.9% / 11.8% / 17.7% | $2,000 / $4,000 / $6,100 | **240% / 580% / 920%** |
| Square E2EE + tamper inspections | 50% lower / as modelled / 50% higher (capped) | 3.6% / 8.1% / 11.1% | $150 / $320 / $450 | **−81% / −57% / −40%** |
| MFA + callbacks | 50% lower / as modelled / 50% higher | 22.6% / 44.2% / 66.6% | $4,900 / $9,700 / $14,600 | **1,116% / 2,283% / 3,488%** |

Backups is the more sensitive of the two good controls: its cut is a product of three uncertain terms. Even half as effective, it returns about 3.4× its cost.

---

## 8. Inconsistencies and open issues

1. **The Mastercard rules are resolved from the primary source** (SRP Merchant Edition, 4 August 2026, Chapter 10, verified against the primary source). An earlier reading based on search-engine summaries was **wrong** on two points: the hybrid-terminal relief **does** apply to US merchants (§10.6.4 step 4 is US/Canada-only), and 75% / 95% **are** tiers (halved / waived), not regional alternatives. The 30,000-account Mastercard threshold from the FIS guide is superseded by §10.6.3 (50,000).
2. **§10.5 Criterion C is uncertain.** Square is a service provider, so a Square-based payment system may not qualify for an acquirer investigation instead of a PFI. The model's 30–70% PFI probability for small single-store incidents spans this uncertainty, and section 6 shows both extremes.
3. **The terminal cost leaves out inspection labour.** Including it makes the ROSI more negative.
4. **Converted chain-wide incidents still cost money.** The model treats E2EE as turning chain-wide compromises into single-store ones, not preventing them. If E2EE prevents POS-malware incidents outright, the terminal ROSI would improve. That would be a frequency effect *(not modelled)*.
5. **Fixed costs (fines, legal, PFI cost when required) are the same on both paths.** A chain-wide investigation would likely cost more.
6. **Visa rules are from 2017 / 2015 secondary sources**, and GCAR's acquirer cap is not modelled. Visa never triggers at this size, so this doesn't affect the results.
7. **Control effectiveness, open items:**
   - **Backups compromised:** 25–54%. The upper bound is Sophos 2024 (94% attempted × 57% success; the retail attempt rate is 92%, which would give 52%). The lower bound is an *analyst estimate* for offline / immutable backups, and the most likely value (40%) is the midpoint.
   - **Ransom share of incident cost:** 30–50%, center ≈ 40% = $1M median ransom ÷ ($1M + $1.53M mean recovery cost), Sophos 2025. **This mixes a median and a mean**, as Sophos publishes them. Because ransoms and recovery costs are both right-skewed, a mean-to-mean ratio could differ. The Sophos sample is also larger organisations than this chain. The 49% payment rate is measured across all victims, including those with working backups, so it understates how often victims without backups pay. The backup cut is conservative.
   - **MFA:** the 99.22% figure comes from Microsoft's account data, mostly not hardware keys. Callbacks get no credit even though they target the 40–70% of email fraud that isn't account takeover. Both make the MFA ROSI a floor.
   - **Visa 76–87%** is a counterfeit-fraud proxy, not breach probability (section 6). 76% is Visa's May 2019 figure (merchants accepting chip). 87% is September 2019 (merchants that completed the chip upgrade, versus September 2015).
8. **Other checks (unchanged):**
   - The Square "not P2PE-validated" source is a forum post; confirm on the PCI SSC list.
   - Confirm terminal compatibility with lottery, EBT/SNAP, age-restricted sales, the pricebook and any fuel controller.
   - Backblaze: confirm full-system restore and that backups can't be deleted with stolen admin credentials.
   - Callbacks: 20 bank-detail changes a month is high for five stores; $16/hr excludes payroll taxes.

---

## 9. What changed in the model logic

### This revision (backup inputs sourced; scenario assumptions, December 2026)

| Change | Source |
|---|---|
| Backups compromised 0.25 / 0.40 / 0.54: upper bound = 0.94 × 0.57; lower bound *analyst estimate*. | Sophos, March 2024 |
| Ransom share of incident cost 0.30 / 0.40 / 0.50; center = $1M ÷ ($1M + $1.53M). | Sophos 2025 |
| URLs and years added for Sophos 2024 / 2025, Visa (May and Sept 2019), PCI SSC P2PE page, FAQs 1158 and 1162, and Meyer et al. 2023. | — |
| New [Scenario assumptions](#scenario-assumptions) section: hypothetical chain; status-quo vs. "current POS already encrypts" exposure; Square not PCI-listed P2PE. | PCI SSC FAQs 1158, 1162 |
| Square ROSI and break-even under both §10.5 Criterion C outcomes (`criterion_c_comparison.csv`). | Mastercard SRP §10.5 |
| 2 new tests (50 total). | — |

### Previous revision (sourced control effectiveness, December 2026)

| Change | Source |
|---|---|
| New `dist: effectiveness` multiplier: multiplier = 1 − (product of factors), each factor with its own citation; `complement: true` uses 1 − factor. | — |
| MFA: 0.9922 × `bec_ato_share` (30% / 45% / 60%, *analyst estimate*) on email-fraud frequency; callbacks not valued. | Meyer et al. 2023, arXiv:2305.00945 |
| Backups: P(backups intact) × 0.49 × ransom share of incident cost, on ransomware magnitude only. Two factors still to source. | Sophos 2025 (49%) |
| Square non-chip share multiplier 0.13 / 0.185 / 0.24 (effectiveness 76–87%), labelled a proxy. | Visa EMV counterfeit-fraud data |
| Break-even chain-wide share computed by bisection and reported as the decision threshold (`break_even_chain_wide.csv`). | — |
| 5 new tests (48 total). | — |

### Mastercard SRP revision (4 August 2026 manual, November 2026)

| Change | Source |
|---|---|
| Hybrid-terminal relief applies to US merchants: halved at ≥75%, waived at ≥95% of annual and in-scope transactions on hybrid terminals, conditional on no ADC event in the prior 12 months and no stored sensitive authentication data. | §10.6.4 step 4 |
| Mastercard operational-reimbursement threshold is **50,000** accounts; the 30K/50K coin flip is removed. | §10.6.3 |
| Account count excludes **mag-stripe-only** cards: new input, 1% / 3% / 8% *(analyst estimate)*. | §10.6.4 step 1 |
| Mastercard charge is **operational reimbursement only**. No separate fraud-recovery charge was ever modelled; labels and citations now say so explicitly. | Chapter 10 |
| **PFI cost now has a probability:** 30% / 50% / 70% *(analyst estimate)* for single-store incidents under 50,000 accounts; 100% otherwise. New `probability_rule` option lets one cost component depend on another component's per-incident result. | §10.5 |
| Fragility table updated: settled cases (a) and (c) removed; PFI Criterion C cases added. | — |
| 5 new tests (43 total). | — |

### Earlier revisions (November 2026)
- EMV baseline; two exposure paths; terminal control reframed.
- Card-brand thresholds; derived cards exposed; gross margin as a range.
- In-store scope; lost sales valued at gross margin.
- Ransomware and BEC as all-in claims-based ranges; frequency entered directly.
- Sensitivity, break-even, and citation and analyst-estimate tracking.

---

## 10. Limitations

1. **Customer notification costs after a card breach are not modelled.**
2. **Post-breach lost sales are not modelled.**
3. **Mastercard PCI-violation assessments (up to USD 100,000 each, §10.6.1) and the USD 5,000 appeal fee (§10.8) are not modelled.** See the tail risks in section 5.
4. **Fuel and pump skimming are excluded.**
5. **Frequencies are judgment-based** (analyst estimates).
6. **Most card-breach inputs are judgment-based**, and the terminal result depends on exposure path and Criterion C (section 6).
7. **Visa rules come from 2017 / 2015 sources.**
8. **Sophos and IBM sample much larger organisations.** Sophos is upper-bound context for ransomware only; IBM is not used.
9. **IC3 data is self-reported.**
10. **Claims data reflect insured businesses.**
11. **Not modelled:** Mastercard repeat-compromise penalties, GCAR acquirer caps, path-specific fixed costs, terminal inspection labour, and insurance recoveries.
12. **Control effectiveness is sourced but partly proxied or estimated:** the ATO share, the backups-compromised lower bound and Square's chain-wide effect are analyst estimates; the Visa figure is a proxy; the ransom share mixes a median and a mean (sections 6–8).
13. **Scenarios are treated as independent.**
14. **One-year view** in today's dollars. The ± figures in `outputs/results.md` measure simulation noise only.

### Future scenarios to add
- **Fuel-pump skimming:** pump volume, pump chip coverage, the same card-brand rules, and pump EMV upgrades or tamper seals as its control.
- **Mastercard repeat compromise within 36 months** and **§10.6.1 PCI-violation assessments.**
- **Card-breach notification and lost sales** as cost components.
- Insider theft or refund fraud, a POS-vendor outage, and lottery/EBT terminal fraud.

---

## 11. How to change the assumptions

**All inputs live in [`assumptions.yaml`](assumptions.yaml).** No code changes are needed.

1. **Edit a range** (`min` / `most_likely` / `max`) and record its source in `citations`. Start the text with `Analyst estimate` for judgment calls, or `PLACEHOLDER` / `TO SOURCE` for unsourced values.
2. **Card-breach settings** live under `pos_breach`:
   - `card_brand_charges.factors.chain_wide_probability`: exposure path split.
   - `factors.mag_stripe_only_share`, `factors.hybrid_terminal_share` and `factors.relief_disqualified_probability`.
   - `brand_rules.mastercard`: `min_accounts`, `exclude_share`, `relief_basis`, `chip_halve_at` / `chip_waive_at`, `relief_disqualifier`.
   - `pfi_forensics.probability_rule`: when the acquirer-investigation option applies (`when`) and how often a PFI is still required (`probability`). Set `probability` to `{dist: constant, value: 1.0}` if the acquirer confirms Criterion C isn't met.
3. **Control effects** live under `controls.<name>.effects`. A multiplier is either a plain range or `dist: effectiveness` with `factors:` (multiplier = 1 − product of factors).
4. **Re-run** (a few seconds): `python run_analysis.py`. The fragility table and `outputs/report.html` regenerate automatically. Sections 1 and 5–7 of this README are a hand-copied snapshot, so update them from `outputs/results.md`.

---

## 12. Sources

Accessed November 2026 unless noted. *(secondary — verify against original)* marks third-party summaries.

**Control effectiveness (December 2026)**
- Microsoft, Meyer et al., *How Effective Is Multifactor Authentication at Deterring Cyberattacks?*, 2023, arXiv:2305.00945: MFA reduced account-compromise risk by 99.22%. <https://arxiv.org/abs/2305.00945>
- Sophos, *The State of Ransomware 2025*, June 2025: 49% of organisations whose data was encrypted paid the ransom. <https://www.sophos.com/en-us/blog/the-state-of-ransomware-2025>
- Sophos, press release on *The State of Ransomware 2025*, June 2025: median ransom payment $1M; mean recovery cost excluding ransom $1.53M. <https://www.sophos.com/en-us/press/press-releases/2025/06/nearly-half-companies-opt-pay-ransom-sophos-report-finds>
- Sophos, *The Impact of Compromised Backups on Ransomware Outcomes*, March 2024: attackers tried to compromise backups in 94% of attacks; 57% of attempts succeeded; retail attempt rate 92%. <https://www.sophos.com/en-us/blog/the-impact-of-compromised-backups-on-ransomware-outcomes>
- Visa, *Chip technology helps reduce counterfeit fraud by 76 percent*, May 2019. <https://usa.visa.com/visa-everywhere/blog/bdp/2019/05/28/chip-technology-helps-1559068467332.html> **Proxy: counterfeit fraud, not breach probability.**
- Visa, *Visa EMV chip cards help reduce counterfeit fraud by 87 percent*, September 2019. <https://usa.visa.com/visa-everywhere/blog/bdp/2019/09/03/visa-emv-chip-1567530138363.html> **Proxy.**
- PCI SSC, Point-to-Point Encryption (P2PE) program page: encryption from the payment device to the provider's decryption environment. <https://www.pcisecuritystandards.org/standards/point-to-point-encryption-p2pe/>
- PCI SSC, FAQ 1158, February 2024: a PCI-listed P2PE solution can significantly reduce applicable PCI DSS requirements but doesn't remove PCI DSS from the merchant environment. <https://www.pcisecuritystandards.org/faqs/1158/>
- PCI SSC, FAQ 1162, April 2020: non-listed encryption can reduce validation effort, but merchants should consult their acquirer or the card brands; PCI SSC recommends listed P2PE. <https://pcisecuritystandards.org/faq/articles/Frequently_Asked_Question/Can-merchants-use-encryption-solutions-not-listed-on-the-PCI-Council-s-website-to-reduce-their-PCI-DSS-validation-effort>
- *Analyst estimates:* share of email fraud from takeover of our own accounts (30–60%); backups-compromised lower bound (25%); Square's cut to the chain-wide share.

**Card-brand rules**
- **Mastercard, Security Rules and Procedures — Merchant Edition, 4 August 2026, §10.3–10.8** (§10.5 Alternative Acquirer Investigation; §10.6.1 PCI-violation assessments; §10.6.3 OR threshold; §10.6.4 account counting and US/Canada hybrid-terminal relief; §10.8 appeal fee). <https://www.mastercard.com/content/dam/mccom/shared/business/support/rules-pdfs/SPME-Manual.pdf> **(primary source; verified against the primary source, November 2026)**
- Visa, Global Compromised Account Recovery (GCAR) Guide, 2017. <https://www.icba.org/documents/45248/963903/Global+Compromise+Account+Recovery+Guide+(GCAR)-Jul+2017.pdf/5f3b3824-5989-1bf1-a94d-aff81ce634f4?version=1.0&t=1754038067970&download=true> (Visa document hosted by ICBA)
- Alston & Bird, Visa Updates GCAR, 2015: 30,000 accounts / $300,000. <https://www.alstonprivacy.com/visa-updates-global-compromised-account-recovery-program/> *(secondary — verify against original)*
- PulseCRM, Merchant Data Breach: Visa & Mastercard Acquirer Obligations: 36-month repeat-compromise rule (repeat penalty only; other Mastercard figures are superseded by the manual). <https://pulsecrm.com/blog/merchant-data-breach-visa-mastercard-acquirer-obligations/> *(secondary — verify against original)*
- *Superseded:* FIS, Account Data Compromise: Guide to Customers (30,000-account threshold), replaced by §10.6.3.

**Card-breach costs**
- SecurityMetrics, What Does a Cyber Forensic Investigation Do and How Much Does It Cost?: PFI $8K–$30K (Level 4); processor fines $5K–$50K. <https://www.securitymetrics.com/blog/what-does-cyber-forensic-investigation-do-and-how-much-does-it-cost> (vendor blog; PFI firm)
- Bloc Cyber, PCI DSS Cyber Insurance Requirements: PFI $20K–$120K+. <https://www.bloccyber.com/pci-dss-cyber-insurance-requirements> *(secondary — verify against original)*
- Ciphers Security, PCI DSS 4.0.1 Compliance Cost 2026: reissuance $3–$10 per card. <https://cipherssecurity.com/pci-dss-4-0-1-compliance-cost-2026-mid-market/> *(secondary — verify against original)*
- IBM, Cost of a Data Breach Report 2026: retail ~$3.8M (context only, not an input). <https://databreachcost.com/report/2026> *(secondary — verify against original)*
- *Analyst estimates:* exposure-path split, PFI probability, mag-stripe-only share, hybrid coverage, relief-disqualification probability, brand volume split, legal counsel, days undetected, unique-card factor, non-chip share.

**Business profile and card share**
- NACS, State of the Industry Report (2025 data), 2026: in-store sales $341.2B across 151,975 stores; average basket $7.69. <https://www.convenience.org/stay-current/news/2026/april/15/u-s-convenience-in-store-sales-top-$340-billion> (publisher press release)
- NACS, NACS Magazine — In-Store Sales Drive Growth (June 2026), 2026: merchandise + foodservice = 35.0% of sales, 57.4% of gross profit. <https://www.nacsmagazine.com/issues/june-2026/in-store-sales-drive-growth>
- Paytronix, How Much Do Convenience Stores Make?, 2026: 42.2% inside gross margin at a top public operator. <https://www.paytronix.com/blog/how-much-do-convenience-stores-make> *(secondary — verify against original)*
- NACS (via Petrosoft), 2025 data: in-store profit per transaction ≈ −$0.07 (context only). <https://petrosoftinc.com/blog/every-inside-transaction-lost-7-cents-2025> *(secondary — verify against original)*
- NACS, NACS Magazine — The Cost of Swipe Fees (September 2024), 2024: 78.3% of 2023 sales dollars paid by card. <https://www.nacsmagazine.com/Issues/September-2024/The-Cost-of-Swipe-Fees>
- CDL ATM (citing NACS), 2026: cash 17.5% of 2025 sales dollars. <https://news.cdlatm.com/news-and-updates/you-added-financial-services.-do-customers-know> *(secondary — verify against original)*
- *Analyst estimates:* gross margin 30% / 35% / 42% (the exact NACS figure is in the paid report); card share 65% / 75% / 82%.

**Ransomware**
- At-Bay, 2026 InsurSec Report: $422,000 average ransomware claim, businesses under $25M revenue. <https://manageditservices.ai/blog/small-business-ransomware-statistics> *(secondary — verify against original)*
- NetDiligence, Cyber Claims Study 2025 — Manufacturing Insights: SME ransomware $409K; SME BEC $70K. <https://netdiligence.com/wp-content/uploads/2025/12/NetDiligence-Cyber-Claims-Study-2025-Manufacturing-Insights-Report.pdf>
- NetDiligence, later edition (year to confirm): ransomware $660K; BEC $100K. <https://cyberinsurancenews.org/cyber-insurance-claims-2026-netdiligence/> *(secondary — verify against original)*
- Sophos, The State of Ransomware in Retail 2026: $1.76M average recovery cost, larger organisations (context only). <https://www.sophos.com/en-us/blog/the-state-of-ransomware-in-retail-2026>
- Verizon, 2026 DBIR: 96% of ransomware victims SMBs; ransomware in 83% of SMB breaches. <https://www.stingrai.io/blog/small-business-cybersecurity-statistics-2026> *(secondary — verify against original)*

**Business email compromise**
- FBI IC3, 2025 Internet Crime Report: 24,768 BEC complaints; $3,046,598,558 losses. <https://safepayee.org/record/fbi-ic3-2025-internet-crime-report/> *(secondary — verify against original)*

**Control costs and capabilities**
- Square Terminal $299 (price checked October 2026). <https://lonestarpayment.com/square-hardware.html> *(secondary — verify against original; reseller)*
- Square Seller Community (Square staff reply): Square has not gone through P2PE validation; it offers E2EE. <https://www.sellercommunity.com/t5/Using-Square/Validated-P2PE-solution/m-p/728348> *(secondary — verify against original; forum)*
- Backblaze Business Backup $99/computer/yr. <https://checkthat.ai/brands/backblaze/pricing> *(secondary — verify against original)*
- Yubico Store: Security Key NFC $29; YubiKey 5 NFC $58. <https://www.yubico.com/store/>

---

## Technical appendix

**Setup:** `python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`

**Run:** `python run_analysis.py` (add `--open` to open the HTML report when done, `--iterations 250000` for more precision, or `--assumptions alt.yaml --out outputs_alt` for a what-if). **Test:** `python -m pytest -q` (51 tests).

| File | Purpose |
|---|---|
| `assumptions.yaml` | Every input, its range, rationale and citations |
| `fair_model.py` | Simulation engine: card-brand logic (paths, thresholds, exclusions, relief tiers, disqualifier), cross-component probability rules, sensitivity scaling, citation checks |
| `run_analysis.py` | Runs everything; writes CSVs, charts, `results.md` and the fragility table |
| `outputs/report.html` | Interactive report: open in a browser (self-contained, no network requests) |
| `report_html.py` | Builds `report.html` from the run's results (inline HTML/CSS/JS, data embedded as JSON) |
| `outputs/results.md` | Full auto-generated results |
| `outputs/card_brand_stats.csv` | Path mix, cards exposed, PFI and card-brand trigger probabilities, today and with the terminal control |
| `outputs/fragility_terminal.csv` | Terminal ROSI under the remaining open questions |
| `outputs/break_even_chain_wide.csv` | Decision threshold: chain-wide share at which the terminal ROSI = 0 |
| `outputs/criterion_c_comparison.csv` | Terminal ROSI and break-even under both §10.5 Criterion C outcomes, status quo vs. current POS already encrypting |
| `outputs/control_roi.csv`, `scenario_summary.csv`, `loss_breakdown.csv` | Headline tables |
| `outputs/sensitivity_key_inputs.csv`, `sensitivity_effectiveness.csv` | Sensitivity tables |
| `outputs/*.png` | Charts |

**Model details for reviewers**
- The simulation runs in two passes per scenario. Pass 1 computes every component's amount and per-incident diagnostics (exposure path, cards exposed, brand triggers). Pass 2 decides occurrence, so a `probability_rule`, such as the §10.5 PFI rule, can depend on the card-brand component's path and account count.
- **Common random numbers:** each input has its own seeded random stream, so control, sensitivity and fragility runs differ from the baseline only because of the change being tested.
