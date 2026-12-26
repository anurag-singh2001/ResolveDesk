# Video shot list (about 6 minutes 15 seconds)

Synthetic data only. Written from the code on 2026-12-25; not yet run. Do the "Before the demo" steps in [demo-run-sheet.md](demo-run-sheet.md) first, and record each shot as a separate clip.

| # | Screen | Action | Narration | Seconds |
| --- | --- | --- | --- | --- |
| 1 | Title card | Still | "ResolveDesk: AI drafts the remedy, your rules check it, your people decide. All data here is made up." | 15 |
| 2 | Login page | Move the cursor over the two businesses | "A cloud kitchen with three brands and a coffee franchise with five outlets, on one system." | 20 |
| 3 | Customer: report page | Kabir S. reports a late order | "The customer describes the problem in their own words." | 30 |
| 4 | Customer: case page | Show the status steps | "Nothing has been paid, and the message says so." | 15 |
| 5 | Staff: approval page | Rohit Shinde scrolls message, told so far, reason, policy, checks | "The manager sees the reason, the policy and the checks on one screen." | 45 |
| 6 | Staff: approval page | Approve and confirm; show the expiry line | "Approval is deliberate, and it expires." | 20 |
| 7 | Customer: case page | Refresh to Confirmed | "Only after the provider confirms does the customer read that it is done. The provider here is simulated." | 20 |
| 8 | Customer: orders and report | Riya M., AGG-003, wrong item | "A delivery-app order: no refund is offered, because that app holds the money." | 35 |
| 9 | Customer: report and case | Dev P., quality complaint, voucher | "A small voucher inside the cap is issued without a manager." | 30 |
| 10 | Staff: approval page | Meera Iyer opens Ananya K.'s refund request, shows **Switch remedy** range, cancels | "Staff can offer a voucher instead, within a fixed ceiling." | 25 |
| 11 | Demo controls, approval, case | Timeout preset, approve, show processing | "When the gateway goes silent, the customer sees processing, not paid." | 30 |
| 12 | Demo controls, case | Reset, Run sweeper, refresh | "The system checks by reference and does not pay twice." | 20 |
| 13 | Dashboard | **Ops view**, then **By location** and Baner | "Complaints by outlet and remedy spend as a share of revenue. With too few cases, it says so." | 30 |
| 14 | Staff queue | Neha Joshi's view | "Each manager sees their own outlet." | 15 |
| 15 | End card | Still | "A two to four week pilot on one brand or outlet. Pilot terms to be agreed. `<owner contact>`." | 15 |

Total: 365 seconds of shots, plus short transitions.

## Recording tips

- 1920x1080, 30 fps, browser zoom 110 to 125 percent, one theme throughout.
- There is no "client mode" switch. To drop the **Developer docs** links, record from the built app (`make web-build`, then `npm --prefix web run preview`). The **Demo accounts** panel still carries a "Dev only" badge: crop it or cut after sign-in.
- On **Demo controls**, frame only the presets and the sweeper; keep the lower cards (terminal commands, platform portal) off screen.
- Never record a terminal, `.env`, database URL, API key, password or the platform portal sign-in.
- Full-screen the browser; hide bookmarks, other tabs, notifications and the taskbar.
- Record narration separately, after the clips. Cut waiting time, but never cut between "processing" and "confirmed" in a way that hides the sweeper step.
- Use a fresh order for each retake, and re-run `make demo-check` afterwards.
- Watch the final file once for anything that looks like real personal data.
