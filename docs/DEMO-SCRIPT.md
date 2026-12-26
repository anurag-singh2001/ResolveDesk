# Demo script

About 15 minutes for the whole walk, or stop after Part 1 for the 5-minute version. It covers both
tenants and each role. Setup and reset are in [RUNBOOK.md](RUNBOOK.md); what each case type does is
in [SCENARIOS.md](SCENARIOS.md).

Status of this script: written from the code and the earlier README demo. Steps marked
**(browser-checked)** were walked through in a browser in earlier sprints. The rest are written
from the screens and have not been followed end to end by the owner yet; follow it once before
showing it to anyone.

## Before you start

1. `.env` has `APP_ENV=dev`, `DEMO_AUTH=true`, `ENGINE_MODE=agents` and working LLM keys.
   `MOCK_STATE_FILE=var/mock_state.json` keeps mock refunds across an API restart.
2. `make migrate`, `make seed TENANT=all`, `make api` (terminal 1), `make web-demo` (terminal 2: production build on port 5173; `make web` is development mode and sends every page request twice, so pages load about twice as slowly).
   On the shared demo database never reseed: run `make demo-refresh` before a demo instead. It
   adds recent orders up to today (so Insights and the 30-day Dashboard have data) and six
   Swiggy/Zomato orders (`AGG-001`..`AGG-006`) for the demo customers. Their order cards show the
   channel; a report on one gets a voucher or a person, never a refund.
3. Open http://localhost:5173. The login page lists the demo accounts; pick one.
4. Optional, for the platform portal: set the four platform variables from the RUNBOOK and run
   `APP_ENV=dev uv run python -m scripts.seed_portal_demo` once. Those portal rows are labelled
   demo data; they are not real activity.
5. **Run `make demo-check` before a client demo.** It is read-only and prints PASS, WARN or FAIL
   per business with a one-line fix: order data freshness (whether the 30-day views will be
   empty), an unused late order and an unused missing-item order for the demo customers
   (delivery-app orders are listed apart: the app refunds them, so they never count), fair-use
   room, stuck cases and payments, whether the growth signal fires (businesses with Growth on),
   the database role, chaos and clock, and whether each
   LLM provider is configured. `make demo-check ARGS=--probe` also sends each provider one tiny
   synthetic prompt. Fix every FAIL before the demo. Chaos and the clock live in the API process,
   so press **Reset** on **Demo controls** (or restart the API) whatever the check says.
6. **Turn on client mode with `?client=1` before a client demo** (for example
   http://localhost:5173/login?client=1). It hides the demo accounts panel, the Developer docs
   link and the Demo controls menu item, and shows a small "Client view" marker in the footer.
   The browser remembers it; `?client=0` turns it off. With it on, sign in by typing the account
   (or pick the account before adding `?client=1`), and open **Demo controls** for step 4 at
   http://localhost:5173/demo directly. It hides UI only; the server still checks every request.

**Rehearsing changes live behaviour.** Fair use stops auto-approval once a customer has had
`fair_use_max_grants_30d` refunds or vouchers approved in 30 days (3 by default), counting both
rule and person approvals. Rehearse an auto-approved voucher more often than that with one
customer and, in the demo, the same voucher waits for a person instead. Orders that already have
a case stay used. Rehearse with the other demo customer, or check `make demo-check` afterwards.

Accounts used:

| Tenant | Role | Name |
| --- | --- | --- |
| Spice Route | Customer | Kabir S., Riya M. |
| Spice Route | Location manager | Rohit Shinde (Kharadi) |
| Spice Route | HQ owner | Asha Kulkarni |
| BrewCo | Customer | Dev P., Ananya K. |
| BrewCo | Location manager | Neha Joshi (Baner), Arjun Mehta, Omkar Patil |
| BrewCo | Franchisee owner | Vikram Rao (Baner, Viman Nagar), Sana Shaikh (Aundh, Kothrud) |
| BrewCo | HQ owner | Meera Iyer |

## Part 1: support, the five-minute version

1. **Refund, approved and confirmed (Spice Route, browser-checked).**
   Sign in as *Kabir S.* → open a late order → report "My order came over an hour late and cold".
   The AI files it as late delivery and proposes a refund within the tier in force on the order
   date (for example 50%, ₹244.50 on a ₹489 order). Sign out; sign in as *Asha Kulkarni* →
   **Cases to handle** → **Open**: the customer's words, the cited policy section, and the checks.
   **Approve**. Back as Kabir the case ends at **Confirmed**; while the provider has not confirmed
   it reads *Processing*, never paid.
2. **Voucher, auto-approved (BrewCo, browser-checked).**
   *Dev P.* → report, pick **Quality**, "My cappuccino was lukewarm and tasted burnt" → ₹100 voucher,
   within BrewCo's ₹100 auto-approve limit → **Confirmed**, "Your voucher worth ₹100.00 has been
   issued." The limit is the setting `voucher_auto_approve_max_paise`: ₹150 by default in both
   vertical packs, set to ₹100 for all of BrewCo and for Spice Route's Bowl Theory brand (Biryani
   Box and Midnight Pizza Co. keep ₹150). A larger voucher, up to `voucher_max_paise` (₹300 by
   default), waits for a person.
3. **Outlet scope (BrewCo).** *Neha Joshi* (Baner manager) sees only Baner's cases;
   *Meera Iyer* (HQ) sees all five outlets; *Vikram Rao* sees his two.
4. **Payment timeout, shown honestly.** As an HQ owner open **Demo controls** and pick the preset
   **Payment times out after accepting**, then approve a refund as above: the customer sees
   *Processing*. Press **Reset** and **Run sweeper**: it reconciles by key and the case moves to
   **Confirmed** with one refund, not two. Rehearse once first.
5. **The AI asks, the customer answers (BrewCo, browser-checked).** *Dev P.* → report "Not sure,
   just describe it". The case stops at **Waiting for your reply**. Reply "my cappuccino was
   served cold and tasted burnt" → timeline shows *You replied*, then a ₹100 voucher → **Confirmed**.

## Part 2: more for each role

**Customer (either tenant).**
- **Our policies**: *Rules in plain words* at the top, then the documents with a link per section.
- **Privacy & data**: what we hold, marketing consent switch, readable download
  (**Print or save as PDF**), erasure request. Write to the AI in Hinglish or Hindi and the
  reply comes back in that language; there is no language picker.
- Staff-only screens are not in the menu.

**Location manager (BrewCo: Neha Joshi; Spice Route: Rohit Shinde).**
- **Cases to handle**: only their outlet. Try **Switch remedy** and **Ask the
  customer** on a proposal.
- **Dashboard**: charts for their outlet; set **Period** to 90 days and **Week**; open **Table view**.
- **Segments**: counts by segment; hover a name for its meaning; small groups show *Hidden*.
- **Brand signals** is not in their menu (HQ only); say so if asked.

**Franchisee owner (BrewCo: Vikram Rao).**
- **Insights**: per-outlet table for the last 30 days.
- **Dashboard** with a **By location** table; click a name to drill in, **All in scope** to go back.

**HQ owner.** Both tenants have growth on; the BrewCo walk is the one the tests prove.
- **Dashboard**: **By brand** (Spice Route has three brands in one kitchen) and **By location**.
- **Segments**: use the **Brand** menu; read the WhatsApp column note (consent only).
- **Growth** (BrewCo, browser-checked): *Meera Iyer* → **Insights** (Baner stands out at about
  37% repeat rate) → **Growth** → **Refresh signals** → "Baner: repeat customers down" with the
  evidence and causes marked "not confirmed". Sign in as *Neha Joshi* → **Growth** → **Propose
  win-back campaign** (audience, holdout, budget). The proposer cannot approve their own campaign,
  and one approval must come from HQ, so a person other than the one HQ owner proposes it. Sign in
  as *Meera Iyer* and **Approve** (approving twice is refused), then as *Vikram Rao* and approve → **Sent**.
  **Demo controls** → clock +15 days → **Growth** → **Measure result**: with 154 offered and 17 held
  out the verdict is honestly **Inconclusive** ("too few people to tell"). Reset the clock afterwards.
- **Return on the offer** appears under that campaign, with the offered and held-out groups and
  each send state kept separate. It says plainly when the window is still open or the groups are
  too small.
- **Campaign calendar**: the campaign's bar and status; the yellow note counts overlap and
  frequency-cap customers and blocks nothing. The same warning shows on the campaign before approval.
- **Brand signals**: each brand against its earlier repeat rate; low-volume brands are labelled,
  not charted.
- **Add spend by hand** (bottom of **Growth**): enter a channel, an amount in rupees and a date
  range, **Save spend**. It is kept as typed, is not verified, and is not part of campaign ROI.
- **Spice Route**: after a reseed it has Asha (HQ) and two Kharadi managers, so Meena proposes and
  Asha and Rohit approve.
- **Privacy requests**: staff list of customer download and erasure requests (HQ only).
- **Help**: the manual for the signed-in role.

**Platform operator (separate sign-in at http://localhost:5173/platform).**
- **Health**, **Scheduled jobs** (run history only; it cannot start a job), **Logs and alerts**,
  **AI performance**. On the demo the rows are seeded demo rows from `seed_portal_demo`, so say so.
- **Scenario lab**: pick a business, open a scenario, **Check** it; held-out scenarios are
  read-only. Running scenarios needs a scratch database and real model keys; rehearse once first.

## Part 3: the v3 walkthrough (Sprints 19 to 21)

These steps follow the [browser scenarios](testing/browser-scenarios.md) B1 to B5 and B7, then the
platform AI page. Sign in by picking the account on the login page. This doc holds no passwords.
Use the web app at http://localhost:5173 (not 127.0.0.1, which CORS refuses). Do not reseed the
shared demo data. For B3 and B4, add synthetic missing-item orders first with
`APP_ENV=dev uv run python -m scripts.seed_missing_item_orders` (see the RUNBOOK). Never approve the
completed demo order `DEMO-BELL-01`.

1. **Sign-in landing.** Sign in as a customer (*Kabir S.*) while a staff page is still open in the
   tab. The customer lands on their own home, not on "Page not found". Sign in as a staff member
   while a customer page is open, and they land on their own staff home.
2. **B1, the customer reports.** As *Kabir S.*, open **My orders** and report a late or wrong order.
   The case opens on the customer's own order and shows a proposal awaiting approval. No message
   says money moved.
3. **B2, approve, then confirm.** As the location manager (*Rohit Shinde*), approve the proposal.
   Back as the customer, refresh the case, the bell and **My orders**. The customer sees
   confirmation only after verification, and every place shows the same rupee amount.
4. **B3, reject and switch.** On a `DMISS-` order, report a missing item. The refund waits for a
   person. As the manager, use **Switch remedy** to change it to a voucher. The form shows the
   range measured against the refund it replaces, for example "in place of a refund of ₹230.00, so
   it can be worth up to ₹264.00" (rounded down to the rupee). The switched remedy needs its own decision from another
   authorized person, because the earlier approval does not carry over. Reject one proposal and
   check that the customer's message is plain and honest.
5. **B4, payment timeout.** As an HQ owner (*Asha Kulkarni* or *Meera Iyer*), open **Demo
   controls**, choose **Payment times out after accepting**, then approve a refund. The customer
   sees *Processing* or unknown, never success. Press **Reset** and **Run sweeper**. Exactly one
   refund exists.
6. **B5, questions on the case.** As the customer, ask on the case about its status, about a policy
   and about something unrelated. The status answer comes from the case facts and the policy answer
   is cited. The unrelated question is declined politely.
7. **B7, other people's records.** Open another customer's case or order link, from the same business
   and from the other business. Each gives Not found and reveals nothing about the record.
8. **Platform AI page.** Set `EVAL_RESULTS_DIR` and `BENCHMARK_RESULTS_DIR` as in the RUNBOOK,
   run one offline replay and one stub benchmark, and restart the API. Sign in at
   http://localhost:5173/platform and open **AI performance**.
   - **Evaluation history**: runs with revision, date and pass and block counts. If no folder is
     set it says "not configured", and if no runs exist it says so. It never shows zeros.
   - **Quality**: per-business rows with the sample size on every ratio. Under 30 samples it shows
     "n=X, too few" and no percentage. Unmeasured items show Unknown. Results are labelled
     "Synthetic, advisory", and the page shows "No independent ratings" until reviewers score.
   - **Cost and latency**: cost is labelled "Estimated from the price table" and latency as
     measured, with its call count. A model with no price shows Unknown, not ₹0.
   - **Model benchmarks**: each run's model, sample size, safety gate result, cost label and time.
     A Low sample label means no winner is claimed. A refused comparison says why, for example
     partial or mismatched runs.
   No customer text, prompt or PDF text appears anywhere on the page. Say so out loud.

## After the demo

Reset the simulated clock; clear chaos (**Reset**); `make sweep`. To reload data, `make seed
TENANT=all` (destructive, dev only).
