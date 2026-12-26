# Demo run sheet (14 minutes, both businesses)

Spice Route (cloud kitchen, 3 brands) 0:00 to 7:00, then BrewCo (coffee franchise, 5 outlets) 7:00 to 14:00. Written from the code on 2026-12-25 and **not yet run in a browser**. Rehearse once end to end before showing it. Background: [DEMO-SCRIPT.md](../DEMO-SCRIPT.md), [client-demo-readiness.md](../research/client-demo-readiness.md).

## Before the demo

Do steps 1 to 4 on demo morning, in this order.

1. `.env`: `APP_ENV=dev`, `DEMO_AUTH=true`, `ENGINE_MODE=agents`, working model keys, `MOCK_STATE_FILE=var/mock_state.json`. Never show this file.
2. `make migrate`, then `make demo-refresh`. Run it once, on the day. Never `make seed` on the shared demo database. Note the "signal fires / does NOT fire" lines it prints.
3. Start `make api`. For the web app use `make web-demo` (production build, port 5173). It loads the HQ home in about 2.7 s from sign-in against about 5 s in development mode (`make web`), which sends every page request twice. Open `http://localhost:5173`, not `127.0.0.1`.
4. `make demo-check ARGS=--probe`. Fix every FAIL.
5. Sign in as each HQ owner, open **Demo controls**, press **Reset** on each service and **Reset clock**.
6. Open two windows: one normal (customer), one private (staff). Sign in by clicking the account on the login page.
7. Write down the order numbers (on **My orders**, open an order and compare promised and delivered times):

| Need | Customer | Order | Note |
| --- | --- | --- | --- |
| A: late order | Kabir S. | ______ | 60+ minutes late if possible; not a delivery-app order; no case yet |
| B: delivery-app, wrong item | Riya M. | AGG-003 | rehearse with Kabir S. on AGG-006 |
| C: small quality complaint | Dev P. | ______ | not a delivery-app order; no case yet |
| D: wrong order | Ananya K. | ______ | not a delivery-app order; no case yet |
| Spare late order / spare D | any demo customer of that business | ______ | for fallbacks |

A rehearsal uses up orders and counts toward the 3-in-30-days repeat limit. Run `make demo-check` again after rehearsing.

## Minute by minute

### Part 1: Spice Route

| Time | Login | Screen | Click | Say | If it misbehaves |
| --- | --- | --- | --- | --- | --- |
| 0:00 | none | Login page | Point at the two businesses in **Demo accounts** | "One system runs two very different businesses, set up by configuration. All the data you will see is made up." | API down: play the video. |
| 0:45 | Customer, Kabir S. | **My orders**, order A, report page | Open order A, report a problem, **Late delivery**, type "Came very late and the food was cold", **Submit report** | "The customer writes normally and is promised nothing yet." | AI unavailable or a question back: answer the question once; otherwise show an already waiting case in the queue. |
| 2:00 | Location manager, Rohit Shinde | **Cases to handle**, approval page | **Open** the case; point at message, **What the customer has been told**, **Why this was proposed**, **Policy cited**, **Checks**, channel and **Approval expiry** | "Your manager sees why, under which policy, how much, and what the customer already heard." | "This amount requires HQ approval": sign in as HQ owner Asha Kulkarni and approve. |
| 3:30 | Rohit Shinde | Approval page | **Approve**, **Yes, approve** | "A person authorises the money. Code then pays it, once." | "Already decided": open the case under **Cases** and show its history. |
| 4:00 | Customer, Kabir S. | Case page, **My orders** | Refresh | "It says confirmed only after the payment provider confirms. Here the provider is simulated." | Still processing: say so honestly, move on, return later. |
| 4:45 | Customer, Riya M. | **My orders**, AGG-003 | Point at the delivery-app label; report, **Wrong item**, "I got a different item", **Submit report** | "Swiggy or Zomato holds this money, so we never offer a refund we cannot make. A voucher or a person instead." | Waits for a person or asks a question: that is still no refund; show it in the queue. |
| 6:00 | HQ owner, Asha Kulkarni | **Dashboard** | Show **Ops view**: complaints by location, remedy spend as share of revenue, rates with n | "What people complain about and what it costs. Under 30 cases it says too few instead of showing a percentage." | Empty: choose **Last 90 days**. |

### Part 2: BrewCo

| Time | Login | Screen | Click | Say | If it misbehaves |
| --- | --- | --- | --- | --- | --- |
| 7:00 | Customer, Dev P. | **My orders**, order C | Report, **Quality**, "My cappuccino was lukewarm and tasted burnt" | "A small voucher inside your cap needs no manager." | It waits for a person: say the repeat-claim or amount rule sent it to a person, and show the queue. |
| 8:00 | Customer, Ananya K. | **My orders**, order D | Report, **Wrong order**, choose the refund option, "I got the wrong drink", **Submit report** | "Where your policy allows it, the customer can ask for a refund or a voucher. A refund is only a request." | No choice shown: check it is not a delivery-app order; use the spare. |
| 8:45 | HQ owner, Meera Iyer | **Cases to handle**, approval page | **Open** (or **Review choice**), **Switch remedy**; point at the voucher range, then **Cancel** | "A voucher in place of this refund has a fixed ceiling, in whole rupees." | No alternative offered: skip to the next row. |
| 9:30 | Meera Iyer | **Demo controls** | Preset **Payment times out after accepting** | "Now the payment gateway takes the request and never replies." | No Demo controls in the menu: API is not in dev mode; skip to 11:30. |
| 10:00 | Meera Iyer | Approval page for order D | **Approve**, **Yes, approve**; show the customer's case | "The customer is told it is processing, not that it is paid." | Shows confirmed already: the preset did not apply; say so and continue. |
| 10:45 | Meera Iyer | **Demo controls** | **Reset** on payment, **Run sweeper**; refresh the customer's case | "It checks with the provider by reference before anything is retried. One refund, not two." | Not reconciled: run the sweeper once more, then move on. |
| 11:30 | Location manager, Neha Joshi | **Cases to handle** | Point at the outlet column | "A Baner manager sees Baner only." | Empty queue: show **Dashboard**, which is limited to Baner too. |
| 12:00 | HQ owner, Meera Iyer | **Dashboard**, then **Growth** | **By location**, click **Baner**; **Growth**, **Refresh signals** | "Baner is losing repeat customers in this made-up data. A win-back offer is tested against a held-out group, and two people must approve it." | No signal: show the Dashboard only and describe the approval rule. Do not present a result. |
| 13:00 | Meera Iyer | **Demo controls**, **Partner webhooks (simulated)** | Pick a source; **New order**, **View order** in the log; **Late delivery**; **Send the last event again**; **Bad signature**. Then **Channels** | "This is simulated, not a live connection. A delivery partner would push signed events like these. A correct signature is applied, a retry is ignored as a duplicate, a forged one is rejected and nothing is saved. The order appears in ResolveDesk, and its refunds stay in the partner app." Point at the **Simulated** badge on Channels: "We never say connected until a real connection exists." | Card missing: no test endpoint or API not in dev mode; run `uv run python -m scripts.simulate_partner --tenant <slug>` in a terminal instead, or skip. |
| 13:30 | Meera Iyer | **Cases**, order D case | Scroll to **Case history** | "Every step is recorded, so a disputed refund has an answer. A pilot would do this on one of your outlets." | Page slow: close on the leave-behind. |

Before the webhook step: add the test endpoints once with `uv run python -m scripts.seed_partner_endpoints` and send one rehearsal order. Terminal version of the same story (API running locally in dev mode): `uv run python -m scripts.simulate_partner --tenant <slug> --scenario all`. It prints one line per step and exits 1 if any step answers unexpectedly.

After the demo: **Reset** on each service, **Reset clock**, `make sweep`.

## Eight likely questions

1. **Does it connect to our POS, payment gateway and delivery apps?** Not today. All three are simulated. The webhook step shows the receiving side we would use (signed events, duplicates ignored, every event logged), but against a test endpoint, not a real partner. Connections are separate pieces of work that we would scope after seeing your systems and the partner's agreement.
2. **What happens to our data?** Complaint text goes to Google (Gemini) and Groq for classification and drafting; records are stored in Neon's hosted database. Email addresses and phone numbers typed into messages are masked before the model sees them. The legal position under India's data protection law has not been checked by counsel, and we would settle that before any real data.
3. **What does it cost?** Pilot terms to be agreed. We have not set a price.
4. **How accurate is it?** We have only tested on a small set of made-up scenarios, which says little about your customers. The pilot measures agreement with your team's past decisions before anyone relies on it.
5. **What if the AI is wrong?** Fixed rules cap what can be proposed, and a person approves every refund. A wrong voucher under the auto-approve cap is possible; you choose the cap, and can set it very low. Unclear cases go to a person.
6. **Does it handle Hindi?** Customer messages come back in English, Hinglish or Hindi, following what the customer writes. The wording has not had a native-speaker review, and staff screens are English only.
7. **Can it refund Swiggy or Zomato orders?** No. The app holds that money. We offer your own voucher or pass it to a person. Whether you can reach those customers depends on what the app shares with you, which we would check in the pilot.
8. **How long to a pilot?** The pilot itself is 2 to 4 weeks on one brand or outlet. Start date depends on getting your policies, a complaint export and agreement on data handling. Live integrations and hosting are not included in that estimate.
