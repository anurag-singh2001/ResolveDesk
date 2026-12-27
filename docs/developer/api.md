# HTTP endpoints

All 123 OpenAPI operations in the test configuration. Availability depends on environment, feature flags and permissions. Admin demo endpoints are development and test only. Platform routes require separate setup. Use the API server's `/docs` for parameters and response models.

## Service

| Method | Path | Operation |
|---|---|---|
| `GET` | `/health` | Health |

## admin (dev only)

| Method | Path | Operation |
|---|---|---|
| `GET` | `/admin/chaos` | Get Chaos |
| `POST` | `/admin/chaos` | Post Chaos |
| `GET` | `/admin/clock` | Get Sim Clock |
| `POST` | `/admin/clock` | Post Sim Clock |
| `GET` | `/admin/partner-endpoints` | List Partner Endpoints |
| `GET` | `/admin/partner-events` | List Partner Events |
| `POST` | `/admin/partner-sim/send` | Simulate Partner Send |
| `POST` | `/admin/sweep` | Post Sweep |

## approvals

| Method | Path | Operation |
|---|---|---|
| `GET` | `/approvals` | Pending Approvals |
| `GET` | `/approvals/{proposal_id}/alternatives` | Get Alternatives |
| `GET` | `/approvals/{proposal_id}/decision` | Get Decision |
| `POST` | `/approvals/{proposal_id}/decision` | Post Decision |
| `POST` | `/approvals/{proposal_id}/reconcile` | Reconcile |
| `POST` | `/approvals/{proposal_id}/release` | Release |
| `POST` | `/approvals/{proposal_id}/switch` | Post Switch |

## auth

| Method | Path | Operation |
|---|---|---|
| `GET` | `/auth/businesses` | Businesses |
| `GET` | `/auth/demo-accounts` | Demo Accounts |
| `POST` | `/auth/login` | Login |
| `GET` | `/me` | Me |
| `GET` | `/me/preferences` | Get Preferences |
| `PUT` | `/me/preferences` | Set Preferences |

## cases

| Method | Path | Operation |
|---|---|---|
| `GET` | `/case-question-reviews` | List Question Reviews |
| `GET` | `/cases` | List Cases |
| `POST` | `/cases` | Create Case |
| `GET` | `/cases/queue` | Cases To Handle |
| `GET` | `/cases/{case_id}` | Get Case |
| `POST` | `/cases/{case_id}/categorise` | Categorise Case |
| `POST` | `/cases/{case_id}/close` | Close |
| `GET` | `/cases/{case_id}/events` | Case Events |
| `POST` | `/cases/{case_id}/messages` | Add Case Message |
| `POST` | `/cases/{case_id}/owner` | Set Case Owner |
| `POST` | `/cases/{case_id}/propose` | Propose Remedy |
| `POST` | `/cases/{case_id}/question-review/ack` | Acknowledge Review |
| `POST` | `/cases/{case_id}/questions` | Ask Question |
| `PUT` | `/cases/{case_id}/remedy-choice` | Put Remedy Choice |
| `GET` | `/cases/{case_id}/remedy-options` | Case Remedy Options |
| `GET` | `/cases/{case_id}/reply-templates` | Reply Templates |
| `POST` | `/cases/{case_id}/rerun-ai` | Rerun Ai |
| `GET` | `/cases/{case_id}/staff-remedy-options` | Get Remedy Options |
| `POST` | `/cases/{case_id}/staff-reply` | Staff Reply |
| `GET` | `/cases/{case_id}/timeline` | Get Case Timeline |
| `GET` | `/customer/sent/{key}` | Customer Sent |
| `GET` | `/customer/updates` | Customer Updates |
| `GET` | `/orders/{order_id}/remedy-options` | Order Remedy Options |

## channels

| Method | Path | Operation |
|---|---|---|
| `GET` | `/channels` | List Channels |
| `POST` | `/channels/{key}/requests` | Request Channel |

## growth

| Method | Path | Operation |
|---|---|---|
| `GET` | `/growth/brand-signals` | Brand Signals |
| `GET` | `/growth/calendar` | Calendar |
| `GET` | `/growth/campaigns/{campaign_id}` | Get Campaign |
| `POST` | `/growth/campaigns/{campaign_id}/approve` | Approve Campaign |
| `GET` | `/growth/campaigns/{campaign_id}/roi` | Campaign Roi |
| `POST` | `/growth/campaigns/{campaign_id}/verdict` | Campaign Verdict |
| `GET` | `/growth/channel-mix` | Channel Mix |
| `GET` | `/growth/signals` | List Signals |
| `POST` | `/growth/signals/refresh` | Refresh Signals |
| `POST` | `/growth/signals/{signal_id}/campaign` | Propose Campaign |
| `POST` | `/growth/spend` | Enter Spend |

## home

| Method | Path | Operation |
|---|---|---|
| `GET` | `/home` | Home |

## insights

| Method | Path | Operation |
|---|---|---|
| `GET` | `/insights/cohorts` | Cohorts |
| `GET` | `/insights/metrics` | Metrics |
| `GET` | `/insights/outlets` | Outlet Insights |
| `GET` | `/insights/segments` | Segments |

## locations

| Method | Path | Operation |
|---|---|---|
| `GET` | `/locations` | List Locations |
| `GET` | `/locations/{location_id}` | Get Location |

## meta

| Method | Path | Operation |
|---|---|---|
| `GET` | `/meta/categories` | Issue Categories |
| `GET` | `/meta/privacy` | Privacy Contact |

## offers

| Method | Path | Operation |
|---|---|---|
| `GET` | `/approvals/{proposal_id}/ask-customer` | Get Suggestion |
| `POST` | `/approvals/{proposal_id}/ask-customer` | Post Ask Customer |
| `GET` | `/cases/{case_id}/offer` | Get Offer |
| `PUT` | `/cases/{case_id}/offer-choice` | Put Offer Choice |

## orders

| Method | Path | Operation |
|---|---|---|
| `GET` | `/orders` | List Orders |
| `GET` | `/orders/{order_id}` | Get Order |

## partner webhooks (simulated)

| Method | Path | Operation |
|---|---|---|
| `POST` | `/webhooks/partners/{source_key}` | Receive Partner Event |

## platform

| Method | Path | Operation |
|---|---|---|
| `GET` | `/platform/activity` | Activity |
| `GET` | `/platform/ai-provenance` | Ai Provenance |
| `GET` | `/platform/ai-usage` | Ai Usage |
| `GET` | `/platform/alerts` | Alerts |
| `GET` | `/platform/approvals` | Approval Counts |
| `POST` | `/platform/auth/login` | Platform Login |
| `GET` | `/platform/benchmark-comparisons/{comparison_id}` | Benchmark Comparison |
| `GET` | `/platform/benchmark-runs` | Benchmark Runs |
| `GET` | `/platform/cases` | Case Counts |
| `GET` | `/platform/channel-requests` | Channel Requests |
| `GET` | `/platform/eval-runs` | Eval Runs |
| `GET` | `/platform/eval-runs/{run_id}/quality` | Eval Run Quality |
| `GET` | `/platform/jobs` | Job Runs |
| `POST` | `/platform/lab/runs` | Lab Start |
| `GET` | `/platform/lab/runs/current` | Lab Current |
| `GET` | `/platform/lab/scenarios` | Lab Scenarios |
| `GET` | `/platform/lab/scenarios/{tenant}/{scenario_id}` | Lab Scenario |
| `PUT` | `/platform/lab/scenarios/{tenant}/{scenario_id}` | Lab Save |
| `POST` | `/platform/lab/validate/{tenant}` | Lab Validate |
| `GET` | `/platform/logs` | Logs |
| `GET` | `/platform/scheduler-runs` | Scheduler Runs |
| `GET` | `/platform/tenants` | Tenants |

## policies

| Method | Path | Operation |
|---|---|---|
| `GET` | `/policies` | List Policies |
| `GET` | `/policies/manage` | Manage Policies |
| `GET` | `/policies/retention` | Preview Retention |
| `PUT` | `/policies/retention` | Configure Retention |
| `GET` | `/policies/rules-summary` | Rules Summary |
| `GET` | `/policies/scopes` | Policy Scopes |
| `POST` | `/policies/uploads` | Upload Policy Pdf |
| `GET` | `/policies/uploads/{key}` | Sent Policy Upload |
| `PUT` | `/policies/{doc_key}/hold` | Change Pdf Hold |
| `POST` | `/policies/{doc_key}/publish` | Publish Policy |
| `GET` | `/policies/{doc_key}/review` | Review Policy |
| `POST` | `/policies/{doc_key}/revoke` | Revoke Policy |
| `GET` | `/policies/{doc_key}/{section}` | Get Policy Section |

## privacy

| Method | Path | Operation |
|---|---|---|
| `GET` | `/data-requests` | List Data Requests |
| `GET` | `/data-requests/queue` | Privacy Queue List |
| `POST` | `/data-requests/{request_id}/approve` | Approve Data Request |
| `GET` | `/data-requests/{request_id}/dry-run` | Privacy Dry Run |
| `POST` | `/data-requests/{request_id}/reject` | Reject Data Request |
| `GET` | `/me/consents` | My Consents |
| `POST` | `/me/consents/{purpose}` | Set My Consent |
| `GET` | `/me/data-export` | My Data Export |
| `GET` | `/me/data-export/readable` | My Readable Export |
| `GET` | `/me/data-held` | My Data Held |
| `GET` | `/me/erasure-info` | My Erasure Info |
| `GET` | `/me/erasure-request` | My Erasure Request |
| `POST` | `/me/erasure-request` | Request Erasure |
| `POST` | `/me/erasure-request/cancel` | Withdraw My Erasure Request |
