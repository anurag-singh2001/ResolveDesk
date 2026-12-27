# Location manager guide

You look after one outlet (or a few). In ResolveDesk you review the remedies the system proposes
for customer problems at your outlets, approve or reject them, and follow every case through to
the end. You only see orders, cases and proposals for **your** outlets.

## Signing in

1. On the **Sign in** page, choose your **Business**, enter your work **email** and **password**,
   and click **Sign in**.
2. You land on **Approvals**.

"Wrong email or password" means one of them is wrong. After five wrong tries you are locked out
for a few minutes. If you see **"Your session has ended"**, sign in again. Click **Sign out** (top
right) when you leave a shared device.

The top bar shows your business, your name, your role badge (**Location manager**), **Help** and
**Sign out**. The left menu (a row of tabs on a phone) has **Approvals**, **Cases to handle**, **Cases**, **Dashboard**, **Segments**, **Policies** and **Help**; where Growth is switched on for your business it also has **Growth** and **Campaign calendar**.

## Approvals

**Approvals** is your queue: remedies waiting for a person's decision, oldest first. Each row
shows:

- **Category**: what the customer reported (for example *Missing items*). A red **Checks failed**
  badge means it can't be approved as it stands;
- **Order**: the order number;
- **Outlet**: where the order was made;
- **Action** and **Amount**: what the system proposes, for example *Refund ₹180.00*;
- **Risk**: *Low*, *Medium* or *High*, set by the kind of action (refunds are higher risk than
  vouchers);
- **Age**: how long it has been waiting.

Click **Review** (or the card, on a phone) to open it.

Use the **Outlet**, **Action** and **Sort** menus above the list to narrow it (sort: *Oldest first*, *Newest first*, *Highest amount*). The Outlet menu only lists your own outlets. Your choices stay in the page address, so a reload keeps them. If nothing matches, the page says so.

## Reviewing a proposal

The review page shows everything you need to decide:

1. **Customer's message**: what the customer wrote, in their own words. Treat it as a claim, not a
   fact.
2. **Why this was proposed**: the reason, in plain words, based on the order's records.
3. **Policy cited**: links to the exact policy section (document title and section number, with the version in force at the decision). Under "Why this was proposed", plain lines say which rule set the amount. Policy text never sets the amount; your configured rules do. If a section has changed since, the link opens the document and says so.
4. **What the customer has been told**: the status text the customer sees on their case right
   now, in their language, so you know what has already been said before you decide.
5. **Checks**: a list with ✓ (passed) or ✗ (failed), in plain words, for example "Customer within
   the repeat-claim limit". Amounts and counts (for example "Still refundable on this order" or
   "Needs HQ approval: No") are listed as values under the checks, and any problems below them.
6. **Proposal**: the action, the amount, the order total, when it was proposed, the **Order
   channel** (for example *Delivery app* or *In-store (POS)*), and **Approval expiry**. A waiting
   proposal has no expiry yet: the page says how long an approval stays valid once given (4 hours
   by default). After you approve, it shows the exact time the approval is valid until; past that
   time it says **Expired, needs a fresh decision**. **Open the case** shows the customer's view
   and the audit trail.
   The case page also shows an **Order** card (items ordered vs received, total, times, outlet, brand, and the **Channel**; a delivery-app order such as Swiggy says the app handles refunds for it, so no refund can be proposed) and **Customer said** with the customer's exact words.

## Approving or rejecting

1. Optionally type a **Note**. It is saved with your decision.
2. Click **Approve** or **Reject**.
3. Read the confirmation (for example "Approve refund of ₹180.00 for order O0001234?") and click
   **Yes, approve** or **Yes, reject**. Click **Cancel** to go back.

What happens next:

- **Approved refund**: it is sent to the payment provider. The case shows *Processing* until the
  provider confirms, then *Confirmed*. The customer is never told the money is paid before that.
- **Approved voucher**: the case moves on and the customer is told when it is issued.
- **Rejected**: the customer's case shows *Declined*.

Messages you may see:

- **"Needs a senior approver"**: the amount is above your approval limit. Leave it in the queue
  for the owner or HQ.
- **"This proposal has already been decided or replaced"**: another manager got there first. Nothing more
  to do.
- **Approve is greyed out**: the checks failed. You can still reject it.

An approval is tied to exactly the proposal you saw. If the proposal changes, or the approval is
not used within a few hours, it expires and has to be approved again.

## Switching the remedy

If the proposed remedy is not the fair one (say a voucher where a partial refund fits, or the voucher is too small), click **Switch remedy** instead of rejecting. You get the remedies the rules allow for this case, each with its amount range. Choose one, enter the amount in rupees, and say **why** (it is saved in the audit trail). Optionally tick **Approve it now as well**. Then **Review switch** and confirm with **Yes, switch** (**Cancel** is selected first).

- The old proposal is replaced and can no longer be approved. A new proposal is created and checked by the same rules as any other (limits, voucher not above the order total, repeat-claim warning).
- **A voucher in place of a refund** is capped by that refund. It can be at most the refund being replaced (the refund proposal you switch from, or the refund offered to the customer) plus a small bonus (10% for a cloud kitchen and 15% for a coffee chain by default; your business may set less). The top is rounded down to a whole rupee, but never below the refund itself. For example, the range for a ₹34.50 refund at 10% is ₹10.00 to ₹37.00, and a ₹230.00 refund at 15% allows up to ₹264.00 even if the refund limit for the order is higher. The bonus is given only twice per customer in 90 days. After that the voucher can be worth no more than the refund. A voucher worth more than the refund always waits for a person. The form shows the refund it replaces under the range.
- **You are the author of the new proposal**, so you cannot approve it yourself, except as a **downgrade**: a smaller amount of the same remedy, or a voucher worth no more in place of a refund. Anything higher waits for a different approver, and above your limit for a senior approver (the case is handed to HQ); you are told so.
- The customer only ever sees the result of the new proposal, never the one you replaced.
- "This proposal has already been decided or replaced" means another approver got there first; reload the queue.

## Asking the customer first

**Working on a case without a mistake.** Picking a category changes nothing until you press **Save category**. Proposing a remedy, closing a case and **Run the AI again** each ask you to confirm: a run can suggest a small voucher that your rules approve automatically. If a message, proposal or close gets no answer, the page reads the case first and tells you what it found; **Check again** only looks, it never sends. A message sent again from the same box reaches the customer once.

When you want the customer's view before anything is decided, click **Ask the customer** (outline button, under your decision). Read the policy cited above first. Review the voucher and refund amounts allowed for this order. You can lower either amount. A refund may cover the whole order if the rules allow it. Click **Review question** and confirm with **Yes, ask the customer** (**Cancel** is selected first).

- The proposal stays as it is and shows **Waiting for the customer**. It can't be approved until the customer answers or the time runs out (3 days by default). You can still reject it. Nothing is paid.
- The customer sees the two options in their language, told plainly that it is a choice and that a team member reviews it.
- When they pick, open **Cases to handle** and clear **Owned by me** if a colleague owns the case. Find **Customer chose** with the remedy and amount. Select **Review choice**. The person who offered the options cannot approve the pick. Another authorized staff member must decide. From the case, use **View pending proposal** or **Review decision**. Repeat-claim warnings still need a person.
- In **Case history**, compare the earlier proposal, the options offered and the customer's selection by time. Even if the amounts match, the selection still needs review. Check the current proposal and order total before deciding. Use **View conversation** to read the messages on the case.
- If they do not answer, the case comes back as "The customer did not answer" and the original proposal is yours to decide.
- If you asked the customer and are the only person who can approve the pick (for example the only HQ owner), nobody else can approve it. Use the override route (S8.8) or reject it. If another approver exists, the case is handed to them when the customer picks.
- You can't ask for allergy, illness or foreign-object reports (the policy sends those straight to a manager), for privacy requests, or for a delivery-app order where only a voucher is possible. The screen tells you why.


## Cases to handle

**Cases to handle** lists the cases that need a person: ones the system escalated, and ones waiting for a staff decision. You see the cases of your own outlet only. The number next to the menu item is how many are waiting. The oldest wait comes first.

Each row shows the case (category, order and outlet), the **reason** it needs a person, how long it has been **waiting**, its **owner**, the customer's **language**, and the **amount** when a remedy has been proposed. Use **Reason**, **Category** and **Owned by me** to narrow the list. **Open** goes to the approval (when a decision is waiting) or to the case.

Every such case has one owner, chosen automatically when it needs a person: the location manager of the order's outlet; if the outlet has none, its franchisee owner; and HQ when the amount is above the limit an outlet may handle, when there is no outlet, or when nobody else is assigned. You cannot hand a case to someone else; ask your franchisee owner or HQ to change the owner. Being the owner means the case is yours to chase. It does not change who may approve: the approval rules are the same as before.

## Ask about this case

Open the case from **Cases** and check the linked order. If **Cases to handle** takes you to an approval, choose **View conversation** to ask about the report. In **Ask about this case**, choose English, Hindi or Hinglish, select a suggested question and choose **Ask**. The panel recognizes a limited set of questions about the current case.

- **What is my case status?** checks progress. Submitted and processing are distinct from a confirmed payment. Never promise a credit date.
- **Which policy applies?** links to the applicable guidance when available. Check the scope and current version before relying on it. Only share information approved for customers.
- **What are my options?** helps you check the proposal or available options, when shown, against the outlet's HQ approval threshold. Other limits still apply. Use the usual decision controls to approve or reject a proposal.

If evidence is unavailable or the outcome is uncertain, look for **HQ review requested**. Asking does not send a customer reply, run the case again or authorize a payment. Open a different case to check a different order.

## Cases

**Cases** lists every case at your outlets, newest first, with a coloured stage badge. Use the
**Stage** filter to see, for example, only cases *Awaiting approval* or *With our team*.

Click a case to open it. You see what the customer sees (the progress bar, the current message,
the remedy and the timeline) plus an **Audit trail** at the bottom. Click it to expand the raw
record of every step: who or what acted, when, and the details. Personal details are hidden.

### Replying to the customer and closing a case

On a case in your scope, **Reply to the customer** lets you send a ready-made message. Pick one from the list (for example "We're looking into it", "Please share a photo", "We've passed this to the outlet"). The preview shows the exact words the customer will read, in the language they wrote in (English, Hinglish or Hindi). "Your refund is processing" only appears while an approved refund really is being processed, and the amount is filled in by the system, so you cannot send it by mistake.

You can add a short **note** (up to 280 characters). The customer sees it on its own line labelled "From our team", exactly as you typed it, never inside the ready-made message. Notes are refused if they mention refunds, payments or amounts, or contain links: use a message for those so the figures come from the system. Pressing Send twice sends one message. Every reply is recorded in the audit trail with the message id and the note's length, not its words; **Sent to the customer** lists what went out.

To finish a case, choose a **Reason** (Resolved, No remedy due, Duplicate of another case, Customer unreachable) and press **Close case**. A box asks you to confirm; it starts on **Cancel**. The customer is told the case is closed. You cannot close a case while a remedy is waiting for a decision or approved but not yet carried out: decide it, or wait for it to finish. A closed case cannot be replied to or closed again.

### Stages

| Stage | Meaning |
| --- | --- |
| Received | The report has been logged. |
| Investigating | The assistant is checking the order's records. |
| Waiting for your reply | The customer has been asked a question. |
| Awaiting approval | A remedy is waiting in the Approvals queue. |
| Processing | Approved and being carried out (a refund sent to the provider). |
| Confirmed | Finished: the provider confirmed the refund, or the voucher was issued. |
| Declined | No remedy was approved. |
| With our team | Escalated to a person, for example when the facts are unclear. |
| Closed | Finished with no further action. |

## Growth

If **Growth** is in your menu, you can see outlets with falling repeat customers and propose or
approve a win-back campaign for your outlet. Sending needs two different approvers, one of them
an HQ owner. **Approve** and **Reject** ask you to confirm. The screen shows who has decided so far and any reason the system refuses.

**Who decided.** Once a proposal is decided, its case and its approval page show who approved or rejected it and when, or that your rules approved it automatically. Only staff who can see the case see this.

## Dashboard

**Dashboard** (menu) is a read-only page of charts for your outlets. It never changes anything.

- At the top, **Day** or **Week** sets the size of each bar or point, and **Period** sets how far back to look (last 7, 14, 30, 90, 180 or 366 days; 30 is the default, and periods over 90 days start weekly). Your choices stay in the page address.
- Charts: **Cases opened**, **Remedy spend** (refunds and vouchers, by when they succeeded), **Median decision time** (minutes from proposal to a person's decision, with a dashed line at the decision target of 240 minutes), **Decisions within SLA**, **Repeat rate**, **AI accuracy** (share of AI proposals staff did not override), **Orders** and **Average order value**. Under each chart, **Table view** shows the same numbers as a table. A gap in a line means there was no data for that period, not zero.
- If you look after more than one outlet, a **By location** table lists cases, remedy spend, orders and revenue for each. Click a name to drill in; **All in scope** takes you back.
- **Ops view** sits above the tables. It shows **Remedy spend as share of revenue** for the period (for example 2.3%, with the rupee amounts and order count under it), worked out by the server from whole-paise totals, and a table of complaint categories by location with each location's cases, remedy spend and share of revenue. A location with no orders in the period shows **No orders**, never 0%.
- Every rate shows how many cases it is based on, for example **90.5% (n = 42)**. With fewer than 30 cases the page says **Too few cases to judge (n = 12)** instead of a percentage, and those days or weeks are left out of the line. This is the same rule the platform's AI quality view uses.
- If the period has no orders the page says **No orders in this period** and suggests a longer range, rather than showing zeros that look like real figures.
- Times are in the business's own time zone, shown under the title.

## Segments

**Segments** (menu) shows who your customers are by how they order. It shows counts only, never names or phone numbers, and it is read-only.

- Hover a segment's name for its one-line meaning: **New**, **Active**, **Loyal**, **At risk**, **Lapsed**, **Lapsed regulars** and **One-and-done**. A customer can be in more than one, so the bars do not add up to the customer total.
- For each segment the table shows customers, share of the base, average order, total spend, and how many **can be messaged on WhatsApp** (the customer agreed to marketing and has one phone number). It also splits customers by **Own channel** and **Delivery app only**; delivery-app customers who are not contactable cannot be reached by us at all.
- Counts include customers who have not agreed to marketing; only the WhatsApp column reflects consent. That column can be higher than a real campaign audience, because the 30-day frequency cap is not applied here.
- **First-order cohorts** show the share of each month's new customers who ordered again 1, 2 and 3 months later. "Not yet" means that month is not over.
- Small groups are hidden to protect privacy: a group below the minimum shown on the page says "Hidden: fewer than ...". Some larger figures are hidden as well, so a hidden one cannot be worked out from the rest.
- Where your outlets serve more than one brand, a **Brand** menu switches between them.

## Brand signals

**Brand signals** is an HQ owner page. It is not in your menu and its address does not open for your role. Your outlets' repeat-customer rates are on **Growth** (where it is switched on) and, if you have it, **Insights**. Ask an HQ owner if you need the brand view.

## Campaign calendar

**Campaign calendar** (menu, only where Growth is switched on) lists the win-back campaigns in your scope with their measurement windows. It is read-only: approve or reject on **Growth**. Each row shows the outlet and brand, the status (*Pending approval*, *Approved*, *Sent*, *Measured*, *Rejected*, *Expired*), a bar for the window with its dates, the audience (treated and held out), the budget, the sends and the warnings. The **Sends** column keeps each state apart (pending, submitted, processing, succeeded, failed, unknown, skipped); a campaign is never described there as simply "sent". A yellow note counts customers who are in overlapping campaigns or inside the 30-day frequency cap. Nothing is blocked by the note; the cap itself is enforced when the audience is built and again at send time. The same warning shows on a campaign on **Growth** before you decide.

## Offer ROI and manual spend

- **Return on the offer** appears under a campaign on **Growth**. It compares the offered group with the held-out group (customers deliberately not contacted). When the window has closed and there are enough people, it shows a headline: revenue ROI (incremental revenue minus cost) or margin ROI (using an estimated gross margin, labelled as an estimate), as a rupee amount and a percentage of cost. With too few people it says so and how many would be needed; while the window is open it says there is no result yet. Cost is an upper bound and message cost is an estimate. Failed and unknown sends stay in the offered group. The panel also says what lift this holdout size can reliably see.
- **Add spend by hand** is for HQ owners only, so you will not see that form. Spend entered there is not part of a campaign's ROI.

## Scenario lab

**Scenario lab** is not part of this app. It is a tool for the platform operator, in a separate platform portal with its own sign-in, and no business role can open it. If you want a type of case checked against the AI, ask the person who runs the platform.

## Policies

Open **Policies** to read current policies for your business and assigned locations or brands. Each document shows its version and effective date. A section link works only for colleagues with access. Links to revoked PDFs stop working.

Your HQ owner manages business PDFs. You can read published PDFs within your scope. **Policy guidance** on a case identifies the matching document by title, version and key. If HQ approved a customer passage, the page number appears too. Customers can see only a passage approved for their own matching case. Keep internal document details private. If guidance is blocked, ask HQ to check the policy before relying on it. Use the verified case status for the outcome and the order and policy checks on the approval screen before deciding.

**Rules in plain words** at the top of the page lists, for each issue category, what a customer gets and who decides (instant or a team member). As staff you also see the pack version, the date the settings last changed, and a table of the settings behind the rules, showing whether each value is the pack default or a tenant override. Change a setting and this summary changes with it; it is generated from the same rules the system applies.

## What the AI does and doesn't do

- It **reads** the order's records and your policies, and **proposes** a remedy within your
  business's rules.
- It **cannot** pay or change anything. Only an approved proposal is carried out, by the system,
  once.
- People approve every refund. Only small vouchers under your business's limit may be approved
  automatically.
- It never tells a customer money is paid until the payment provider confirms it.
- When it is unsure, it asks the customer a question or hands the case to a person (*With our
  team*).

## When the page is not sure

- **"We're checking what happened"**: the server did not answer in time. The page reads the
  latest status by itself. It offers to send your decision again only if the proposal is still
  waiting.
- **"Approved and queued"**: your decision is saved. The refund is not confirmed until the
  payment provider confirms it, and the case shows when that happens.
- **The confirm step closed by itself**: the amount, the remedy or a check changed while you were
  deciding. Read what changed, then decide again.
- **Approve and Reject are switched off after a failed refresh**: the details may be out of date.
  Choose **Try again**. Your note is kept.
