# ResolveDesk HQ module specs

> **Reconciled 25 December 2026.** Compared with the code; owner answers and changes are in [Sprint 23](../sprints/sprint-23.md) and DECISIONS (2026-12-25). Where this spec conflicts with recorded decisions, the decisions win: two approvers for every campaign, the agenda list instead of a month grid, and no legal time limits in the UI. A mock connector shows "Available on request", not "Ready to set up".

Dec 25, 2026 · @Anurag Singh

Build the HQ home and the six modules on demo data now, for both Spice Route and BrewCo. Connect a real delivery app or POS only when a business gives access to its own.

## Build order

Work starts after v3 ships on 31 December. Each step uses what the one before it produces.

1. **HQ home and Channels page.** They give every other module a place to report to.
2. **Insights and Brand signals.** They fill the home page with what changed and why.
3. **Segments and Growth.** They act on a problem that has been found and fixed.
4. **Campaign calendar and Privacy requests.** They keep those actions from clashing or breaking consent.

The specs were written from the Blueprint and sprint notes, without seeing the code. Check each “build” item against what already exists, and extend that instead of rebuilding it. The number limits below are proposed starting values that HQ can change.

### Rules for every module

- Code does the counting. The AI only explains, drafts and suggests.
- Every number opens the orders behind it, and fewer than 30 cases shows “too few to judge”.
- HQ sees all outlets, a franchisee sees their own, and a manager sees one.
- It works for Spice Route (3 brands, 1 kitchen) and BrewCo (1 brand, 5 outlets) through settings, with no code for a named business.
- Demo data is always labelled as demo data.

## Step 1: HQ home and Channels

### HQ home

**The owner asks:** what needs me today?

**On the screen, top to bottom:**

1. **Needs you now:** approvals waiting, open signals nobody has picked up, and privacy requests close to their due date. The most urgent comes first.
2. **Yesterday:** orders, late orders, complaints and refunds, each beside that outlet’s usual level. One row per outlet, with a channel filter.
3. **Money lost:** refunds, vouchers and delivery-app deductions, in rupees.
4. **Fix this week:** one suggestion from the highest-ranked signal, with its evidence.

**Done when:**

- [ ] Clicking any item opens the exact case, signal or request
- [ ] A quiet day says “nothing needs you” and does not invent work
- [ ] A franchisee sees only their own outlets, including inside totals
- [ ] If a module is switched off, its items disappear from the page
- [ ] It fits a 390-pixel phone without sideways scrolling

### Channels

**The owner asks:** will this work with the systems I already have?

**On the screen:** one card for each system: Zomato, Swiggy, ONDC, own app, POS, payments, riders, WhatsApp and Google reviews. Each card shows what ResolveDesk would read, what it could do there, what it cannot do, and what the business must provide.

**Every card has one honest status:**

| Status | Meaning |
| --- | --- |
| Demo data | Sample orders, no real connection |
| Ready to set up | Can be started once the business gives access |
| Needs approval | The platform must also agree, as with Zomato and Swiggy live orders |
| Connected | Real data is arriving, with the time of the last update |

**Done when:**

- [ ] No card says “Connected” unless real data has arrived
- [ ] Zomato and Swiggy cards say refunds and complaints stay in their partner apps
- [ ] HQ can send a “we use this” request, which is saved with the system’s name and a contact
- [ ] The page never asks for a platform password

## Step 2: Insights and Brand signals

### Brand signals

**The owner asks:** what changed, and is anyone handling it?

**Build:**

- A daily check, in plain code, that compares each outlet with its own last 28 days.
- Five signals to start: late orders, wrong or missing items, refund spend, repeat customers, and one item failing at several outlets or brands.
- Each signal has an owner, a status (new, being fixed, fixed, ignored with a reason) and a rupee estimate.
- At most five open signals per business, ranked by rupees at risk. The rest wait in a list.
- A signal marked fixed is checked again after 14 days and reopens if the number has not recovered.

**The AI’s part:** one sentence naming the likely cause, only from the orders attached to the signal.

**Done when:**

- [ ] The BrewCo Baner wrong-order case appears as one signal, not one per order
- [ ] Spice Route gets signals by brand, because it has only one kitchen
- [ ] Running the check twice creates no duplicates
- [ ] Fewer than 30 orders raises no signal

### Insights

**The owner asks:** why did it happen, and what did it cost?

**Build these fixed views, each filtered by channel, outlet or brand, and date:**

1. Problems by hour and day of the week
2. Problems by menu item
3. Problems by channel
4. Money spent putting things right, against sales
5. Payout check: delivery-app deductions beside the matching complaint, with unmatched ones on top

The payout check needs sample deduction rows added to the demo data. Label them as samples, because no real payout file has been seen yet.

**The AI’s part:** a two-sentence summary above each view, linking the orders it used. If the data shows no clear cause, it says so.

**Done when:**

- [ ] Totals match the orders and refunds in the database exactly
- [ ] Every figure in the AI summary also appears in the view under it
- [ ] A signal opens the Insights view that explains it, already filtered
- [ ] An unmatched deduction can be exported with its order details for a dispute

## Step 3: Segments and Growth

### Segments

**The owner asks:** which customers does this affect, and may I contact them?

**Build four ready-made groups:**

| Group | Starting rule |
| --- | --- |
| Regulars who stopped | 3 or more orders before, none in the last 21 days |
| Had a bad order | A confirmed problem in the last 14 days |
| Best customers | Top 10% by spend in the last 90 days |
| First-time buyers | First order in the last 30 days |

Each group shows three numbers: everyone in it, those who gave permission, and those who can be contacted now. Delivery-app customers count in the first number only, unless they gave the brand permission directly.

**Done when:**

- [ ] HQ can change the days and order counts, and the size updates
- [ ] A customer who opts out leaves the contactable number at once
- [ ] Names and numbers are hidden from roles that do not need them

### Growth

**The owner asks:** what should I do to win them back, and did it work?

**Build:**

- One campaign type first: win back people who had a bad order, after the cause is fixed.
- If the outlet still has an open signal, Growth shows “fix this first” and links to it.
- Each proposal shows the group, message, offer, highest possible cost, held-back group and how success is measured.
- A person approves the exact proposal. Any change needs a new approval.
- The result compares both groups and may say “too few to judge”.
- Finished campaigns are saved, and the next proposal quotes what happened last time.

**The AI’s part:** the message draft in English, Hindi or Hinglish, and the reason for the campaign. Code sets the cost and the audience.

**Done when:**

- [ ] An open signal at an outlet blocks a campaign for that outlet
- [ ] Going over the monthly budget is refused, not just warned about
- [ ] Retrying a send never messages the same person twice
- [ ] Demo messages go to the test messaging service only

## Step 4: Campaign calendar and Privacy requests

### Campaign calendar

**The owner asks:** what is running, and will anything clash?

**Build:**

- A month view of campaigns by outlet or brand, with status and budget used.
- Festival and match dates as suggestions, from a list HQ can edit. Dates that move each year must be entered from an official source, never guessed by the AI.
- Offers running inside Zomato or Swiggy, typed in by hand and marked “managed in the partner app”.
- Three warnings: the same customers in two campaigns, an open signal at that outlet, and the month’s budget nearly used.

**Done when:**

- [ ] Two overlapping audiences show how many people are in both
- [ ] Moving an approved campaign to another date asks for approval again
- [ ] A franchisee cannot see another franchisee’s campaigns

### Privacy requests

**The owner asks:** are we handling people’s data properly, and can we prove it?

**Build:**

- Four request types: see my data, correct it, delete it, and stop messaging me.
- A due date on each request. The default is 30 days, inside the [90-day limit in India’s rules](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc20251117695301.pdf).
- A permission record per customer: what for, when given, how, and when withdrawn.
- A closing record of what was deleted, what was kept and why. Refund and audit records may need to be kept, so the brand’s lawyer should confirm how long.

**The AI’s part:** none in the decision. It may draft the reply for a person to send.

**Done when:**

- [ ] “Stop messaging me” takes effect at once, without waiting for staff
- [ ] A deleted customer disappears from Segments, Growth and search
- [ ] Past totals in Insights stay correct after a deletion
- [ ] Staff must confirm who is asking before any data is shown or deleted
- [ ] Overdue requests appear on the HQ home

## Prompt for the desktop session

Paste this after v3 is released. It asks for a comparison with the real code first, so nothing is rebuilt by mistake.

```text
Read the attached file resolvedesk-hq-module-specs.md. It was written
without seeing the code.

First, change nothing. For the HQ home, Channels, Brand signals, Insights,
Segments, Growth, Campaign calendar and Privacy requests, compare the spec
with what exists. Give me one table: already done, partly done, missing,
and anything in the spec that conflicts with our rules or decisions.

Then propose stories for step 1 only (HQ home and Channels), with story
points, tests for both Spice Route and BrewCo, and any database change.
Wait for my approval before you build.

Keep our rules: code decides and executes, a person approves risky actions,
and no code that names a specific business. No real integrations yet, and
no channel may show "Connected" on demo data.
```
