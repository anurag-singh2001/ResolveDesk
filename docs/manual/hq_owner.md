# HQ owner guide

You run the whole business. In ResolveDesk you see **every outlet**: all orders, all cases and all
proposals. You are the senior approver: proposals above the managers' limit come to you.

## Signing in

1. On the **Sign in** page, choose your **Business**, enter your **email** and **password**, and
   click **Sign in**.
2. You land on **Home**.

Five wrong passwords lock the account for a few minutes ("Too many attempts"). "Your session has
ended" means sign in again. Use **Sign out** (top right) on shared devices.

The top bar shows the business, your name, your role badge (**HQ owner**), **Help** and **Sign
out**. The menu has **Home**, **Approvals**, **Cases to handle**, **Cases**, **Dashboard**, **Segments**, **Insights**, **Privacy requests**, **Policies** and **Help**; where Growth is switched on for your business it also has **Growth**, **Brand signals** and **Campaign calendar**.

## Home

**Home** is your landing page after sign-in. It answers "what needs me today?" in four parts:

1. **Needs you now**: proposals waiting for a decision, win-back campaigns waiting for your
   approval, signals nobody has picked up yet, and privacy requests within a few days of your own
   target date (or past it). The most urgent is on top: anything past its target first, then the
   nearest date. A proposal's target is the decision time the dashboard measures (4 hours). Each
   line opens the exact proposal, campaign, signal or privacy request. On a quiet day it says
   **Nothing needs you right now**.
2. **Yesterday**: orders, late orders, complaints and refunds, one row per brand or per outlet
   (your business's setting), with a total. Each count sits beside the usual level: the middle
   value of the same weekday over the previous four weeks. The counts are always shown; the
   comparison, and the late share, read **Too few to judge** when there were fewer than 30 orders
   on those days, or when some of those weeks are from before the outlet (or channel) had any
   orders. **Complaints** leaves out cases that are only status questions. **Late** means late enough to earn a remedy under your late-delivery rules. Use
   **Channel** to see one order source only.
3. **Money lost**: confirmed refunds and issued vouchers in rupees, for yesterday and the last 7
   days. Delivery-app deductions read **No payout data yet**: ResolveDesk has no payout data from
   the delivery apps, so it never shows ₹0 for them.
4. **Fix this week**: the biggest open signal raised in the last 7 days, with the evidence
   behind it and a link to it, or **Nothing to fix this week**. Older open signals stay under
   **Needs you now** and on **Growth**. This part is hidden where Growth is switched off.

A **Demo data** label shows while the app runs on made-up data. Your dashboard and Insights still
have the longer views.

## Approvals

**Approvals** lists every waiting proposal across all outlets, oldest first. The **Outlet**
column tells you where each order was made. Each row also shows **category**, **order**,
**action**, **amount**, **risk** (*Low*, *Medium*, *High*) and **age**; **Checks failed** means it
can't be approved as it stands.

Use the **Outlet**, **Action** and **Sort** menus above the list to narrow it (sort: *Oldest first*, *Newest first*, *Highest amount*). Your choices stay in the page address, so a reload or a shared link keeps them. If nothing matches, the page says so.

Proposals that a manager or franchisee couldn't approve ("needs a senior approver") wait here for
you, usually larger refunds.

### Reviewing

Click **Review**. The page shows:

1. **Customer's message**: the customer's own words. A claim, not a fact.
2. **Why this was proposed**: the reason, based on the order's records.
3. **Policy cited**: links to the exact policy section (document title and section number, with the version in force at the decision). Under "Why this was proposed", plain lines say which rule set the amount. Policy text never sets the amount; your configured rules do. If a section has changed since, the link opens the document and says so.
4. **What the customer has been told**: the status text on the customer's case right now.
5. **Checks**: ✓ passed, ✗ failed, in plain words, with amounts and counts as values and any problems.
6. **Proposal**: action, amount, order total, when proposed, **Order channel**, **Approval expiry** (how long an approval stays valid once given; after approving, the exact time, or **Expired, needs a fresh decision**), and **View conversation**.

### Deciding

1. Optionally add a **Note**.
2. Click **Approve** or **Reject**, then **Yes, approve** / **Yes, reject**.

- An **approved refund** is sent to the payment provider: the case shows *Processing*, then
  *Confirmed* when the provider confirms. Customers are never told money is paid before that.
- An **approved voucher** moves the case on.
- A **rejection** shows the customer *Declined*.

"This proposal has already been decided or replaced" means another approver decided first. **Who decided.** Once a proposal is decided, its case and its approval page show who approved or rejected it and when, or that your rules approved it automatically. Only staff who can see the case see this. An approval is
tied to exactly the proposal you saw and expires after a few hours if it isn't used.

## Switching the remedy

If the proposed remedy is not the fair one (say a voucher where a partial refund fits, or the voucher is too small), click **Switch remedy** instead of rejecting. You get the remedies the rules allow for this case, each with its amount range. Choose one, enter the amount in rupees, and say **why** (it is saved in the audit trail). Optionally tick **Approve it now as well**. Then **Review switch** and confirm with **Yes, switch** (**Cancel** is selected first).

- The old proposal is replaced and can no longer be approved. A new proposal is created and checked by the same rules as any other (limits, voucher not above the order total, repeat-claim warning).
- **A voucher in place of a refund** is capped by that refund. It can be at most the refund being replaced (the refund proposal you switch from, or the refund offered to the customer) plus a small bonus (10% for a cloud kitchen and 15% for a coffee chain by default; your business may set less). The top is rounded down to a whole rupee, but never below the refund itself. For example, the range for a ₹34.50 refund at 10% is ₹10.00 to ₹37.00, and a ₹230.00 refund at 15% allows up to ₹264.00 even if the refund limit for the order is higher. The bonus is given only twice per customer in 90 days. After that the voucher can be worth no more than the refund. A voucher worth more than the refund always waits for a person. The form shows the refund it replaces under the range.
- **You are the author of the new proposal**, so you cannot approve it the way you approve someone else's. **Approve it now** works in the same step only for a **downgrade**: a smaller amount of the same remedy, or a voucher worth no more in place of a refund. Anything higher waits for a different approver ("a different approver has to approve it"). Above the escalation limit it waits for an HQ owner and the case is handed to HQ.
- **No second person?** An HQ owner can tick **Approve it now as well** and fill **Reason for approving it yourself**, for amounts up to the tenant's small limit (₹500 by default). The approval is recorded as self-approved with your reason. Above the limit it simply waits until another person can approve; it never goes through silently.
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

**Cases to handle** lists the cases that need a person: ones the system escalated, and ones waiting for a staff decision. You see every case in the business. The number next to the menu item is how many are waiting. The oldest wait comes first.

Each row shows the case (category, order and outlet), the **reason** it needs a person, how long it has been **waiting**, its **owner**, the customer's **language**, and the **amount** when a remedy has been proposed. Use **Reason**, **Category** and **Owned by me** to narrow the list. **Open** goes to the approval (when a decision is waiting) or to the case.

Every such case has one owner, chosen automatically when it needs a person: the location manager of the order's outlet; if the outlet has none, its franchisee owner; and HQ when the amount is above the limit an outlet may handle, when there is no outlet, or when nobody else is assigned. You can hand any case to another staff member who can see its outlet (a case with no outlet can only be owned by HQ). The change is recorded in the case's events. Being the owner means the case is yours to chase. It does not change who may approve: the approval rules are the same as before.

## Ask about this case

Open the case from **Cases** and check the linked order. If **Cases to handle** takes you to an approval, choose **View conversation** to ask about the report. In **Ask about this case**, choose English, Hindi or Hinglish, select a suggested question and choose **Ask**. The panel recognizes a limited set of questions about the current case.

- **What is my case status?** checks progress. Submitted and processing are distinct from a confirmed payment. Never promise a credit date.
- **Which policy applies?** links to the applicable guidance when available. Check the scope and current version before relying on it. Only share information approved for customers.
- **What are my options?** helps you check the proposal or available options, when shown, against the outlet's HQ approval threshold. Other limits still apply. Use the usual decision controls to approve or reject a proposal.

If evidence is unavailable or the outcome is uncertain, look for **HQ review requested**. Asking does not send a customer reply, run the case again or authorize a payment. Open a different case to check a different order.


## Reviewing questions for HQ

1. Under **Cases to handle**, find **Case questions for HQ**. Choose **Refresh questions** for the current list. A pending request represents one case, even if several questions require review. The inbox shows a case reference and time. It omits the original question.
2. Follow **Review case** from that list. Check the customer's report, linked order, payment evidence and current policy. Use the normal case controls for any response or decision.
3. Choose **Acknowledge review** to clear that request. This leaves the case, remedy and customer conversation unchanged. If the request changed, return to the inbox and refresh before opening the current request. A later question may start a new review.

## Cases

**Cases** lists every case in the business, newest first, with a stage badge. Filter with
**Stage**, for example *With our team* to find cases that need a person, or *Awaiting approval*.

A case page shows what the customer sees (progress bar, current message, remedy, timeline) plus
the **Audit trail**: click to expand every recorded step with who or what acted and when. Personal
details are hidden.
It also has an **Order** card (items ordered vs received, total, times, outlet, brand) and **Customer said** with the customer's exact words.

| Stage | Meaning |
| --- | --- |
| Received | Logged. |
| Investigating | The assistant is checking the records. |
| Waiting for your reply | The customer was asked a question. |
| Awaiting approval | In the Approvals queue. |
| Processing | Approved and being carried out. |
| Confirmed | Finished and confirmed (refund confirmed by the provider). |
| Declined | Not approved. |
| With our team | Handed to a person. |
| Closed | Finished. |

## Insights

**Insights** (menu) is a read-only table with one row per outlet for the last 30 days: cases
opened, refunds confirmed (count and total), vouchers issued (count and total), median time to
decision, and the repeat-customer rate (with the number of orders it is based on; under 30 orders it reads **Too few cases to judge**). Money is shown in rupees; **-** means no data yet.

## Channels

**Channels** (menu) shows one card for each system a business like yours may already use:
delivery apps, your own ordering app, the till (POS), payments, riders, WhatsApp and Google
reviews. Each card says what ResolveDesk would read there, what it could do, what it cannot do
and what you would provide. Every card has one status:

| Status | Meaning |
| --- | --- |
| Demo data | Sample orders or messages only. No real connection. |
| Needs approval | The app's owner must also agree before live orders can be read. |
| Available on request | Not set up. Ask for it with **We use this**. |
| Simulated | A test endpoint sent made-up events in the last 24 hours (demo setups only). The card says "Receiving simulated events from a test endpoint. Not a live connection." No real app is involved. |
| Connected | Real data is arriving, with the time of the last update. Never shown on demo data. |

Delivery-app cards say that refunds and complaints for those orders stay in the partner app.
**We use this** opens a short form: a contact name, an email or a phone number, and an optional
note. It saves the request for the ResolveDesk team; nothing is sent to the app, and the page
never asks for a password. Afterwards the card shows **Requested on** and the date. Sending
again on the same day keeps the first request.

## Growth

Where the business has Growth switched on, a **Growth** menu item appears. It lists outlets whose
repeat-customer rate has dropped (**Refresh signals** re-runs the check; HQ only). For a signal
click **Propose win-back campaign**: you see the audience, the **holdout** (customers deliberately
not contacted, so the result can be judged fairly), the budget and who has approved so far.
Nothing is sent until **two different people** approve and **at least one is an HQ owner** (every campaign; the person who proposed it cannot be one of the two); you
can't approve twice. **Approve** and **Reject** each ask you to confirm, and the page names who has decided so far. If the system refuses, its reason is shown. If no answer comes back, the page checks what was saved and never sends your decision again by itself. **Refresh** on a campaign shows whether it has been sent. After the campaign has run,
**Measure result** shows the verdict (worked, did not work, or inconclusive) and the lesson
saved to the playbook. "Possible causes" are hints, not confirmed facts.

## Dashboard

**Dashboard** (menu) is a read-only page of charts for every outlet and brand in the business. It never changes anything.

- At the top, **Day** or **Week** sets the size of each bar or point, and **Period** sets how far back to look (last 7, 14, 30, 90, 180 or 366 days; 30 is the default, and periods over 90 days start weekly). Your choices stay in the page address.
- Charts: **Cases opened**, **Remedy spend** (refunds and vouchers, by when they succeeded), **Median decision time** (minutes from proposal to a person's decision, with a dashed line at the decision target of 240 minutes), **Decisions within SLA**, **Repeat rate**, **AI accuracy** (share of AI proposals staff did not override), **Orders** and **Average order value**. Under each chart, **Table view** shows the same numbers as a table. A gap in a line means there was no data for that period, not zero.
- **By brand** and **By location** tables list cases, remedy spend, orders and revenue for the period. Click a brand or location name to drill in; **All in scope** at the top takes you back.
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
- With more than one brand, a **Brand** menu switches between all brands and one.

## Brand signals

**Brand signals** (menu, only where Growth is switched on for your business) compares each brand's repeat-customer rate across all its locations: a **Before** window against a **Recent** one, and the drop between them. Each brand shows *Repeat rate dropped*, *Steady* or *Low volume*. Low volume means too few orders in a window to show a trend, so no percentages are shown and the brand is left out of the chart. When a brand has dropped, the card lists **What the data shows** and **Possible reasons (not confirmed)**; the reasons are hints, not facts. The page is read-only: campaigns are still proposed per location on **Growth**, and a link leads to **Segments** to see the customers behind a brand.

## Campaign calendar

**Campaign calendar** (menu, only where Growth is switched on) lists the win-back campaigns in your scope with their measurement windows. It is read-only: approve or reject on **Growth**. Each row shows the outlet and brand, the status (*Pending approval*, *Approved*, *Sent*, *Measured*, *Rejected*, *Expired*), a bar for the window with its dates, the audience (treated and held out), the budget, the sends and the warnings. The **Sends** column keeps each state apart (pending, submitted, processing, succeeded, failed, unknown, skipped); a campaign is never described there as simply "sent". A yellow note counts customers who are in overlapping campaigns or inside the 30-day frequency cap. Nothing is blocked by the note; the cap itself is enforced when the audience is built and again at send time. The same warning shows on a campaign on **Growth** before you decide.

## Offer ROI and manual spend

- **Return on the offer** appears under a campaign on **Growth**. It compares the offered group with the held-out group (customers deliberately not contacted). When the window has closed and there are enough people, it shows a headline: revenue ROI (incremental revenue minus cost) or margin ROI (using an estimated gross margin, labelled as an estimate), as a rupee amount and a percentage of cost. With too few people it says so and how many would be needed; while the window is open it says there is no result yet. Cost is an upper bound and message cost is an estimate. Failed and unknown sends stay in the offered group. The panel also says what lift this holdout size can reliably see.
- **Add spend by hand** (HQ owners only, at the bottom of **Growth**) is for spend outside the app, such as aggregator ads. Enter a short channel name, the amount in rupees (for example 1500 or 1500.50) and the first and last day it covers, then **Save spend**. It is kept as you typed it and is **not verified**. It counts in the channel totals and is not spread into any campaign's ROI. Recent entries are listed under the form.
- **One form is one entry.** If the server does not answer, the page looks for your entry in the list first. It says **Saved** only if it finds it. If it offers to save again, that still counts once. **"Already saved with other details"** means your first amount went through: check the list, and save again only if this is a separate entry. Entries cannot be edited or deleted.

## Scenario lab

**Scenario lab** is not in this app and your sign-in cannot open it. It lives in the separate platform portal (its own sign-in, for the platform operator), where scenario files are edited and run against a scratch database, never your business's data. The same portal has **Scheduled jobs**, a read-only record of background job runs. On a demo setup some rows there are labelled demo data.

## Privacy requests

**Privacy requests** (menu) lists open erasure requests, oldest first. **Review** shows, as counts only, what would be removed and kept. **Approve erasure** asks you to confirm; the listed data cannot be restored. If the customer's data changed since your review, the approval is refused: choose **Review again**, then approve. **Reject…** needs a reason, which the customer sees. If no answer comes back, the page checks the list and says what it knows.

## Demo controls (demo only)

In a demo or test setup, a **Demo controls** link (it was called Dev panel before) appears in the menu. It is not there in a real
(production) setup. It lets you break the pretend payment, voucher and messaging services on
purpose, to see how the system recovers. It only affects your own business.

1. Click **Demo controls**. Every control has a one-line note saying what it changes. None of them moves real money or sends real messages.
2. Pick a preset such as **Payment times out after accepting**, or set the rates for one service
   (0 means never, 1 means always) and click **Apply**. **Reset** puts that service back to normal.
3. Report a problem as a customer and approve the refund. It shows as processing, never as paid,
   until the provider confirms.
4. Back on Demo controls, click **Run sweeper**. It finishes or re-checks anything left
   unfinished and shows how many items it handled.

The **Partner webhooks (simulated)** card shows how a delivery app would send orders to
ResolveDesk. It is simulated, not a live connection: no real app is called. Pick a **Source** (a
test endpoint for one delivery app at one of your locations) and click a scenario: **New order**,
**Late delivery**, **On-time delivery**, **Cancel order**, **Complaint**, **Send the last event
again** or **Bad signature**. Each send gets one line in plain words:

- **Signature verified. Event applied.** The event was signed correctly and saved. A new order
  now exists in ResolveDesk; open it with **View order** in the log.
- **Duplicate event.** The same event arrived twice (partners retry). Nothing changed.
- **Event ignored**, with a reason, for example an order the system has never seen.
- **Rejected.** The signature check failed, so nothing was saved.

**Last 20 events** lists what the test endpoint received, newest first; **Refresh** reloads it.
Complaints from a partner are recorded only: refunds for delivery-app orders stay in the partner
app. After an applied event the matching card on **Channels** shows **Simulated** for 24 hours.

The page also has a **Simulated clock** card. If someone else moved the clock first, your step is refused and the current time is shown. **Reset demo** is shown but switched off ("not available yet"): wiping demo data would also erase payment records and could hide a real state. Ask whoever runs the demo to use
`make seed` (reload data) and `make sweep` (same as Run sweeper, for every business). A **Platform portal** line is a placeholder until Sprint 9.

## Policies

Open **Policies** to read current policies for your business and assigned locations or brands. Each document shows its version and effective date. A section link works only for colleagues with access. Links to revoked PDFs stop working.

Only HQ owners can manage **Business PDF policies**. Staff can read the full document within its scope. A signed-in customer can see one approved passage on their own matching case.

1. Choose a business policy, SOP or catalogue PDF with selectable text on every page. The limit is 10 MB and 100 pages. Keep your original file.
2. Enter the title, version and effective dates. To connect a policy to cases, select **Case rule (optional)**. The app fills the exact **Topic key**, such as `case_late_delivery` for late delivery. For a staff reference document, choose **Custom topic** and enter a key without the `case_` prefix. Select the whole business, one brand or one location. Choose **Upload PDF for review**.
3. Check the page and chunk counts. If a page has no extractable text, correct the file and upload it again. The app cannot read scanned pages or verify images and tables. Check them against your original.
4. In **Uploaded documents**, choose **Review draft**. Check the title, version, topic, business scope and effective dates. The content hash identifies the file. Use **Next**, **Previous** or the page selector to compare every page of extracted text with the original PDF.
5. Choose **Policy**, **SOP** or **Catalogue** under **Document category**. Leave passage approval unchecked for staff-only access. Confirm you compared the text and details with the original, then choose **Publish for staff**.

**Optional customer approval.** Choose **Approve one passage for customer use** only if the passage can safely explain the policy to a customer about their own case. Leave out private details and internal instructions. Only a **Policy** with a matching case rule can display the passage. Approval for other topics, SOPs or catalogues is recorded for future use only.

- Enter a public display title with 2–100 characters and at least one letter. Avoid links and filenames.
- On the relevant page, highlight the exact words and choose **Use selected text**, or paste them into the passage field. Include up to 1,200 characters that appear only once on that page. Changing pages clears the passage.
- Check the selected page, title and wording. Confirm your original-file check and choose **Publish and approve passage**.

**Policy guidance on a case.** Check the title, version and document key. When you approved a customer passage, the reference also shows its page. If a policy changes during drafting, a paused approval or dispatch, check your queue for escalations. Use the verified case status above the guidance for the decision and payment progress. The policy must apply both on the order date and today. A matching location takes priority over a brand, then the whole business. Keep one applicable policy per rule at each scope. If guidance is blocked, check for overlapping versions, withdrawn documents, changed approvals and incorrect dates. Ask the responsible HQ owner to resolve any conflict before relying on a passage.

**Corrections and withdrawal.** Choose **Cancel review** to leave a draft unchanged. If a review becomes invalid, choose **Refresh documents** and check the current draft again. If an older draft cannot be verified, revoke it and upload the original again. Choose **Revoke** to withdraw a draft or published PDF, then confirm with **Revoke document**; it cannot be undone. Staff lose access immediately. If an upload gets no clear answer, the page checks whether it was saved, and sending the same form again never makes a second draft. The record stays in **Uploaded documents** until cleanup.

**Replacing a version.** Review a higher version with the same scope, topic and category. Choose the exact older version under **Replace published PDF (optional)** and confirm the original again. Both versions must be in force today. Publishing retires the selected version immediately. Leaving **No replacement** keeps the older version in place. Overlapping case rules can block guidance.

### PDF retention

In **Policies → PDF retention**, enter 1–30 whole days and choose **Save retention**. The default is seven days. Changes apply to future retirements for this business. Existing retirement deadlines stay fixed. This setting leaves support messages and financial records unchanged.

- **Refresh preview** checks current counts without deleting anything. **Due** excludes holds. **Overdue** counts eligible PDFs at least 24 hours past their deadline. Ask an operator to check overdue cleanup and records marked **Needs review**. While cleanup is disabled, deadlines still appear.
- Under **Uploaded documents**, review the UTC dates for retirement and cleanup. A private draft retires 30 days after upload or at an earlier expiry. A policy expires at the start of its end date in the business timezone. The delay uses full 24-hour days, independent of the demo clock.
- Choose **Legal** or **Investigation** under **Deletion hold**, then **Save hold**. A hold pauses deletion only. It cannot restore access or extend publication. To release it, choose **No hold** and **Release hold**. A due document becomes eligible at the next enabled cleanup. Hold changes are audited.
- If another HQ session changes the document first, your hold change is rejected and the preview reloads. Check the latest hold and deadlines before deciding whether to try again.

**Rules in plain words** at the top of the page lists, for each issue category, what a customer gets and who decides (instant or a team member). As staff you also see the pack version, the date the settings last changed, and a table of the settings behind the rules, showing whether each value is the pack default or a tenant override. Change a setting and this summary changes with it; it is generated from the same rules the system applies.

## What the AI does and doesn't do

- It reads order records and policies and **proposes** a remedy, never above what your business
  rules allow.
- It **cannot** move money or change records. The system carries out an approved proposal once,
  and only after a person (or, for small vouchers, your auto-approve limit) approves it.
- Every refund is approved by a person.
- It never promises money before the payment provider confirms it.
- When the facts are unclear it asks the customer, or hands the case to your team.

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
