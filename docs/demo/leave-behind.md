# ResolveDesk: complaint handling you can check

For owners and operations heads of cloud kitchens and multi-outlet coffee chains. Proof of concept; the demo uses synthetic data only.

## The problem

- **Refund leakage.** Money goes out on a judgement call, with no common limit.
- **Delivery-app complaints.** The app holds the customer's money, yet the customer still wants an answer from you.
- **Slow, uneven remedies.** The same complaint gets a different answer at each outlet or shift.
- **No audit.** Weeks later it is hard to say who approved what, and why.

## How it works

1. **AI proposes.** It reads the complaint, the order and your policy, and drafts a remedy.
2. **Code checks.** Your limits, order ownership and repeat claims are checked by fixed rules.
3. **A person approves anything risky.** Every refund waits for a manager. Small vouchers can be auto-approved, inside a cap you set.
4. **The customer hears only verified facts.** "Processing" stays processing until the payment provider confirms.

## Safety

- Each business's data is separated in the database itself; outlet managers see their own outlets.
- Cases keep a recorded history of proposals, decisions and outcomes.
- The AI only reads. It never moves money; code does, after approval.
- A payment timeout is checked with the provider before any retry, to avoid paying twice.

## What works today, and what does not

Working in the demo: customer web page, approval queue, dashboards, English, Hinglish and Hindi customer messages.

Not built: live payment, POS, Swiggy/Zomato or WhatsApp connections, and hosted deployment. Payments and messages are simulated.

## A pilot

2 to 4 weeks, one brand or one outlet.

1. Set up your menu, policies and limits; try it on synthetic orders.
2. Replay an export of your past complaints, with contact details removed, and compare proposals with what your team did.
3. Run alongside your team: they decide, and pay through your current process.

Before real customer data: agree data handling and get legal review. Connections to your systems are scoped separately.

We agree success measures up front, such as agreement with your team's decisions and time per complaint.

**Terms:** pilot terms to be agreed.

**Contact:** `<owner contact>`
