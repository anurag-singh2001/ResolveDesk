# Voucher policy: PDF, settings or both (2026-12-24)

Summary: A voucher's amount is money, so it must be set by code-enforced tenant settings. Policy PDF text is untrusted (hard rule 9) and can only explain the rule to customers. Today a voucher is capped by the order total and a fixed rupee cap. It is not tied to the refund it replaces, so a manager can switch a Rs 34.50 refund to a Rs 69 voucher. Recommended: a hybrid with a small "voucher bonus" setting (default 10%, ceiling 25%) measured against the refund. Fair-use counting also needs checking.

## 1. Current behaviour (file:line)

- The voucher validator checks only two bounds: `voucher_max_paise` (`app/actions/free_item_voucher.py:38-39`) and the order total (`:46-47`). It also allows one voucher per order (`:48`). The refund amount is not a bound.
- The switch range is `min(voucher_max_paise, order total)` in whole rupees, from Rs 10 (`free_item_voucher.py:55-62`). The switch UI reads this range through `app/engine/switch.py:134-149`. For a Rs 69 order the range is Rs 10 to Rs 69, while the refund cap is 50% (`refund_max_percent`, `verticals/cloud_kitchen.yaml:57`).
- `is_downgrade` (`switch.py:87-105`) treats a refund switched to a voucher of no more than the refund as a downgrade, which the switcher may self-approve. A larger voucher is only an "upgrade" and needs a second person. It is not blocked. This is the gap you saw.
- Auto-approval: `can_auto_approve` is `value <= voucher_auto_approve_max_paise` (`free_item_voucher.py:52-53`). The pack default is Rs 150 (`verticals/cloud_kitchen.yaml:63`, `coffee_chain.yaml:62`). `tenants/brewco/tenant.yaml:25` and `tenants/spice_route/tenant.yaml:39` (brand `bowl_theory`) override it to Rs 100. The auto-approved voucher size comes from `app/engine/resolver.py:208-239`, which uses the lower of the two caps and `voucher_percent` of the order total.
- Fair use (`fair_use_max_grants_30d` = 3) counts approved refunds and vouchers, because `counts_as_grant = True` (`free_item_voucher.py:35`, `app/engine/eligibility.py:86-99`). `app/engine/approvals.py:358-371` skips auto-approval when the count is at the limit. By code reading, vouchers should therefore have been held too. Your browser observation does not match this, so it needs a reproduction before we trust either side. Possible causes are the count window, a held refund that was never approved, or the voucher being proposed on a different customer record. This is unverified.
- Settings are only lowered by tenants (`kind: limit`). Settings are code-enforced, so `voucher_*` settings need no PDF.

## 2. Options

| Option | Pros | Cons |
|---|---|---|
| A. Read the amount from the policy PDF | Matches the policy exactly | PDF text is untrusted and could be injected; it cannot authorize money (rule 9); wording is ambiguous |
| B. Settings only | Safe, testable, tenant-neutral | Needs the PDF and settings kept in sync by a person |
| C. Hybrid (recommended) | Settings enforce the amount; the PDF text and the rules summary (`rules_summary.py`) are generated from the same settings, so they cannot drift | Slightly more work |

Recommendation: C. The PDF is retrieved for the explanation only. The amount, the cap and the fair-use limit come from settings and code.

## 3. External evidence (all weak or US-based; treat as estimates)

- Swiggy and Zomato's own refund-versus-credit rules could not be verified. Only consumer-advocacy and complaint pages were found. One advocate says a refund for deficient service should go to the original payment mode and credit counts only if the customer accepts it. This is an advocate's reading, not law: https://righttoinformation.wiki/food-delivery-refund-rights-india (accessed 2026-12-24). Complaint threads describe a Rs 178 coupon given for a missing item with a bank refund refused: https://www.consumercomplaints.in/swiggy-missing-product-refund-issue-c3537544 (accessed 2026-12-24).
- Implication: never force a voucher on a customer, and always offer the cash refund where it is allowed (this matches `remedy_choice.py`).
- Bonus credit: a Narvar survey of 3,461 US shoppers says 54% would take store credit if given a bonus (for example Rs 105 credit for a Rs 100 return). It is a stated preference: https://www.emarketer.com/content/small-bonus-all-takes-keep-refund-dollars-your-store (accessed 2026-12-24). A ReturnLogic test of 10% extra for credit found a 0.36% uptake, not significant: https://returnlogic.com/blog/incentivizing-store-credit-over-refunds-does-it-work (accessed 2026-12-24). The evidence is mixed, so keep the bonus small and optional.
- Not found: any public data for Starbucks India, Third Wave or Domino's voucher-versus-refund norms. The 10 to 25% range is an assumption, not a sourced norm.

## 4. Proposed settings (all `kind: limit`, tenants may lower only)

| Setting | Cloud kitchen | Coffee chain | Meaning |
|---|---|---|---|
| `voucher_uplift_max_pct` | 10 | 15 | A switched or chosen voucher is at most refund x (1 + pct/100), rounded down to the rupee |
| `voucher_uplift_max_per_90d` | 2 | 2 | The uplift applies only the first N times per customer; after that the voucher is capped at the refund value |
| `voucher_max_paise` | 30000 | 30000 | Existing hard cap, unchanged |
| `voucher_auto_approve_max_paise` | 15000 | 15000 | Existing, unchanged. Only a rule-sized voucher (no uplift) is auto-approved; an uplifted one always waits for a person |

Rules:
- The baseline refund is the refund proposal being switched, or the cap `refund_max_percent` x order total when the customer chooses between remedies. A voucher with no refund to compare against (for example a wrong-item remedy where the rule gives only a voucher) keeps today's rule sizing.
- The uplift applies only when the customer chose the voucher, not when staff pick it, and it is recorded in the proposal checks.
- Vouchers count towards fair use, as now. A grant with an uplift counts once.

## 5. Story (one story, 5 SP)

New story: "Bound the voucher by the refund it replaces." Fits v1 scope; impact high. It touches the voucher validator, the switch range, the resolver and the customer remedy choice.

- Given a pending Rs 34.50 refund and uplift 10%, When a manager switches it to a voucher above Rs 37, Then the switch is rejected with a plain reason, and the UI range tops out at Rs 37.
- Given the same case, When the manager chooses a voucher up to Rs 37, Then it is a normal proposal and needs a second person unless it is a downgrade.
- Given a customer who has already had 2 uplifted vouchers in 90 days, When a voucher is chosen, Then the cap equals the refund value.
- Given 3 grants in 30 days, When a low-cost voucher is proposed, Then it is not auto-approved and the case waits for a person (a regression test; reproduce the browser finding first).
- Given a policy PDF saying "voucher worth double the refund", When a voucher is proposed, Then the amount still follows the settings (an injection test).
- Tests run for both tenants and never name one.

## 6. Owner decisions to confirm

1. Is a 10% (kitchen) and 15% (coffee chain) uplift acceptable, or no uplift at all (cap equal to the refund)?
2. Should the uplift apply only when the customer chooses the voucher?
3. Is 2 uplifts per customer per 90 days right?
4. Should an uplifted voucher always need a person, even under Rs 100?
5. Should the no-refund-to-compare case keep today's sizing?
6. Should the fair-use finding be reproduced first as a separate bug?
