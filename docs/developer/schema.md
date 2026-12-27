# Data dictionary

All 49 mapped tables from `app/core/models.py`. This describes the ORM. Read the migrations for triggers, views, grants, row policies and tables created outside the ORM. No live records are read.

## action_proposals

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `case_id` | `UUID` | Yes | `cases.id`, `workflow_runs.case_id` |
| `run_id` | `UUID` | No | `workflow_runs.id` |
| `action` | `VARCHAR(64)` | Yes | — |
| `params` | `JSONB` | Yes | — |
| `payload_hash` | `VARCHAR(64)` | Yes | — |
| `amount_paise` | `BIGINT` | No | — |
| `amount_param` | `VARCHAR(64)` | No | — |
| `risk` | `VARCHAR(8)` | Yes | — |
| `reason` | `TEXT` | Yes | — |
| `citations` | `JSONB` | Yes | — |
| `validation` | `JSONB` | Yes | — |
| `proposed_by` | `UUID` | No | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `cases.tenant_id`, `workflow_runs.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, case_id)` → `cases (tenant_id, id)`
- `(tenant_id, run_id, case_id)` → `workflow_runs (tenant_id, id, case_id)`

## approvals

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `proposal_id` | `UUID` | Yes | `action_proposals.id` |
| `payload_hash` | `VARCHAR(64)` | Yes | `action_proposals.payload_hash` |
| `decision` | `VARCHAR(16)` | Yes | — |
| `mode` | `VARCHAR(8)` | Yes | — |
| `decided_by` | `UUID` | No | `users.id` |
| `decided_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `expires_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `note` | `TEXT` | No | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `action_proposals.tenant_id`, `users.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, decided_by)` → `users (tenant_id, id)`
- `(tenant_id, proposal_id, payload_hash)` → `action_proposals (tenant_id, id, payload_hash)`

## audit_events

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | — |
| `occurred_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `actor_type` | `VARCHAR(16)` | Yes | — |
| `actor_id` | `VARCHAR(64)` | No | — |
| `event` | `VARCHAR(64)` | Yes | — |
| `entity_type` | `VARCHAR(32)` | Yes | — |
| `entity_id` | `UUID` | No | — |
| `payload` | `JSONB` | Yes | — |


## brands

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `tenant_id` | `UUID` | Yes | `organizations.id` |
| `slug` | `VARCHAR(64)` | Yes | — |
| `name` | `VARCHAR(200)` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |


## campaign_approvals

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `campaign_id` | `UUID` | Yes | `campaigns.id` |
| `payload_hash` | `VARCHAR(64)` | Yes | `campaigns.payload_hash` |
| `decision` | `VARCHAR(16)` | Yes | — |
| `decided_by` | `UUID` | Yes | `users.id` |
| `role` | `VARCHAR(24)` | Yes | — |
| `decided_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `expires_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `campaigns.tenant_id`, `users.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, campaign_id, payload_hash)` → `campaigns (tenant_id, id, payload_hash)`
- `(tenant_id, decided_by)` → `users (tenant_id, id)`

## campaign_members

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `campaign_id` | `UUID` | Yes | `campaigns.id` |
| `customer_id` | `UUID` | Yes | `customers.id` |
| `arm` | `VARCHAR(10)` | Yes | — |
| `send_status` | `VARCHAR(12)` | Yes | — |
| `idempotency_key` | `VARCHAR(120)` | Yes | — |
| `provider_reference` | `VARCHAR(120)` | No | — |
| `claimed_at` | `TIMESTAMP WITH TIME ZONE` | No | — |
| `skip_reason` | `VARCHAR(32)` | No | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `campaigns.tenant_id`, `customers.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, campaign_id)` → `campaigns (tenant_id, id)`
- `(tenant_id, customer_id)` → `customers (tenant_id, id)`

## campaigns

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `signal_id` | `UUID` | Yes | `signals.id` |
| `location_id` | `UUID` | Yes | `locations.id` |
| `created_by` | `UUID` | No | `users.id` |
| `params` | `JSONB` | Yes | — |
| `audience_sha` | `VARCHAR(64)` | Yes | — |
| `payload_hash` | `VARCHAR(64)` | Yes | — |
| `budget_paise` | `BIGINT` | Yes | — |
| `status` | `VARCHAR(24)` | Yes | — |
| `expires_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `sent_at` | `TIMESTAMP WITH TIME ZONE` | No | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `locations.tenant_id`, `signals.tenant_id`, `users.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, created_by)` → `users (tenant_id, id)`
- `(tenant_id, location_id)` → `locations (tenant_id, id)`
- `(tenant_id, signal_id)` → `signals (tenant_id, id)`

## cases

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `customer_id` | `UUID` | Yes | `customers.id` |
| `transaction_id` | `UUID` | No | `transactions.id` |
| `category` | `VARCHAR(64)` | No | — |
| `status` | `VARCHAR(24)` | Yes | — |
| `channel` | `VARCHAR(16)` | Yes | — |
| `opened_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `legal_hold` | `BOOLEAN` | Yes | — |
| `language` | `VARCHAR(10)` | No | — |
| `language_pending` | `VARCHAR(10)` | No | — |
| `owner_user_id` | `UUID` | No | `users.id` |
| `remedy_choice` | `VARCHAR(32)` | No | — |
| `owner_assigned_at` | `TIMESTAMP WITH TIME ZONE` | No | — |
| `close_reason` | `VARCHAR(16)` | No | — |
| `closed_at` | `TIMESTAMP WITH TIME ZONE` | No | — |
| `closed_by_user_id` | `UUID` | No | `users.id` |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `customers.tenant_id`, `transactions.tenant_id`, `users.tenant_id`, `users.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, customer_id)` → `customers (tenant_id, id)`
- `(tenant_id, transaction_id)` → `transactions (tenant_id, id)`
- `(tenant_id, closed_by_user_id)` → `users (tenant_id, id)`
- `(tenant_id, owner_user_id)` → `users (tenant_id, id)`

## catalogue_items

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `brand_id` | `UUID` | Yes | `brands.id` |
| `sku` | `VARCHAR(64)` | Yes | — |
| `name` | `VARCHAR(200)` | Yes | — |
| `category` | `VARCHAR(64)` | Yes | — |
| `price_paise` | `BIGINT` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `brands.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, brand_id)` → `brands (tenant_id, id)`

## channel_requests

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `channel_key` | `VARCHAR(32)` | Yes | — |
| `contact_name` | `VARCHAR(120)` | Yes | — |
| `contact_email` | `VARCHAR(254)` | No | — |
| `contact_phone` | `VARCHAR(20)` | No | — |
| `note` | `TEXT` | Yes | — |
| `request_day` | `DATE` | Yes | — |
| `created_by` | `UUID` | Yes | `users.id` |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `users.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, created_by)` → `users (tenant_id, id)`

## consent_events

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `customer_id` | `UUID` | Yes | `customers.id` |
| `channel` | `VARCHAR(16)` | Yes | — |
| `purpose` | `VARCHAR(16)` | Yes | — |
| `granted` | `BOOLEAN` | Yes | — |
| `source` | `VARCHAR(16)` | Yes | — |
| `notice_version` | `VARCHAR(16)` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `customers.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, customer_id)` → `customers (tenant_id, id)`

## consents

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `customer_id` | `UUID` | Yes | `customers.id` |
| `channel` | `VARCHAR(16)` | Yes | — |
| `purpose` | `VARCHAR(16)` | Yes | — |
| `granted` | `BOOLEAN` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `customers.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, customer_id)` → `customers (tenant_id, id)`

## customers

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `external_ref` | `VARCHAR(64)` | Yes | — |
| `name` | `VARCHAR(200)` | Yes | — |
| `phone` | `VARCHAR(20)` | No | — |
| `email` | `VARCHAR(320)` | No | — |
| `user_id` | `UUID` | No | `users.id` |
| `home_location_id` | `UUID` | No | `locations.id` |
| `preferred_language` | `VARCHAR(10)` | Yes | — |
| `attributes` | `JSONB` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `locations.tenant_id`, `users.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, home_location_id)` → `locations (tenant_id, id)`
- `(tenant_id, user_id)` → `users (tenant_id, id)`

## data_requests

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `customer_id` | `UUID` | Yes | `customers.id` |
| `kind` | `VARCHAR(16)` | Yes | — |
| `status` | `VARCHAR(24)` | Yes | — |
| `reason_code` | `VARCHAR(32)` | No | — |
| `deferred_until` | `TIMESTAMP WITH TIME ZONE` | No | — |
| `decided_by` | `UUID` | No | — |
| `completed_at` | `TIMESTAMP WITH TIME ZONE` | No | — |
| `completion_message` | `VARCHAR(16)` | No | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `customers.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, customer_id)` → `customers (tenant_id, id)`

## domain_events

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `event` | `VARCHAR(64)` | Yes | — |
| `entity_id` | `UUID` | No | — |
| `payload` | `JSONB` | Yes | — |
| `published_at` | `TIMESTAMP WITH TIME ZONE` | No | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |


## erasure_notices

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `request_id` | `UUID` | Yes | `data_requests.id` |
| `channel` | `VARCHAR(8)` | Yes | — |
| `destination` | `VARCHAR(320)` | Yes | — |
| `language` | `VARCHAR(8)` | Yes | — |
| `state` | `VARCHAR(8)` | Yes | — |
| `expires_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `data_requests.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, request_id)` → `data_requests (tenant_id, id)`

## executions

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `proposal_id` | `UUID` | Yes | `action_proposals.id`, `approvals.proposal_id` |
| `approval_id` | `UUID` | Yes | `approvals.id` |
| `approval_decision` | `VARCHAR(16)` | Yes | `approvals.decision` |
| `idempotency_key` | `VARCHAR(128)` | Yes | — |
| `status` | `VARCHAR(16)` | Yes | — |
| `provider_reference` | `VARCHAR(64)` | No | — |
| `error` | `TEXT` | No | — |
| `never_sent` | `BOOLEAN` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `action_proposals.tenant_id`, `approvals.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, proposal_id)` → `action_proposals (tenant_id, id)`
- `(tenant_id, approval_id, proposal_id, approval_decision)` → `approvals (tenant_id, id, proposal_id, decision)`

## feature_flags

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `key` | `VARCHAR(100)` | Yes | — |
| `enabled` | `BOOLEAN` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |


## fulfilments

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `transaction_id` | `UUID` | Yes | `transactions.id` |
| `kind` | `VARCHAR(16)` | Yes | — |
| `promised_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `completed_at` | `TIMESTAMP WITH TIME ZONE` | No | — |
| `status` | `VARCHAR(16)` | Yes | — |
| `attributes` | `JSONB` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `transactions.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, transaction_id)` → `transactions (tenant_id, id)`

## growth_manual_spend

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `channel` | `VARCHAR(32)` | Yes | — |
| `amount_paise` | `BIGINT` | Yes | — |
| `period_start` | `DATE` | Yes | — |
| `period_end` | `DATE` | Yes | — |
| `entered_by` | `UUID` | Yes | `users.id` |
| `idempotency_key` | `VARCHAR(64)` | No | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `users.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, entered_by)` → `users (tenant_id, id)`

## job_runs

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `job` | `VARCHAR(40)` | Yes | — |
| `status` | `VARCHAR(16)` | Yes | — |
| `started_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `finished_at` | `TIMESTAMP WITH TIME ZONE` | No | — |
| `counts` | `JSONB` | Yes | — |
| `error_class` | `VARCHAR(80)` | No | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |


## line_items

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `transaction_id` | `UUID` | Yes | `transactions.id` |
| `sku` | `VARCHAR(64)` | Yes | — |
| `name` | `VARCHAR(200)` | Yes | — |
| `quantity` | `INTEGER` | Yes | — |
| `quantity_fulfilled` | `INTEGER` | Yes | — |
| `unit_price_paise` | `BIGINT` | Yes | — |
| `total_paise` | `BIGINT` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `transactions.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, transaction_id)` → `transactions (tenant_id, id)`

## llm_usage

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `run_id` | `UUID` | No | — |
| `role` | `VARCHAR(16)` | Yes | — |
| `provider` | `VARCHAR(16)` | Yes | — |
| `model` | `VARCHAR(80)` | Yes | — |
| `calls` | `INTEGER` | Yes | — |
| `input_tokens` | `BIGINT` | Yes | — |
| `output_tokens` | `BIGINT` | Yes | — |
| `estimated_cost_micro_paise` | `BIGINT` | Yes | — |
| `failures` | `INTEGER` | Yes | — |
| `latency_ms` | `BIGINT` | Yes | — |
| `outcome` | `VARCHAR(16)` | Yes | — |
| `error_class` | `VARCHAR(80)` | No | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |


## location_brands

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `location_id` | `UUID` | Yes | `locations.id` |
| `brand_id` | `UUID` | Yes | `brands.id` |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `brands.tenant_id`, `locations.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, brand_id)` → `brands (tenant_id, id)`
- `(tenant_id, location_id)` → `locations (tenant_id, id)`

## locations

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `tenant_id` | `UUID` | Yes | `organizations.id` |
| `slug` | `VARCHAR(64)` | Yes | — |
| `name` | `VARCHAR(200)` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |


## login_failures

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `tenant_id` | `UUID` | Yes | `organizations.id` |
| `email_hash` | `VARCHAR(64)` | Yes | — |
| `failed_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |


## membership_brands

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `membership_id` | `UUID` | Yes | `memberships.id` |
| `brand_id` | `UUID` | Yes | `brands.id` |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `brands.tenant_id`, `memberships.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, brand_id)` → `brands (tenant_id, id)`
- `(tenant_id, membership_id)` → `memberships (tenant_id, id)`

## membership_locations

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `membership_id` | `UUID` | Yes | `memberships.id` |
| `location_id` | `UUID` | Yes | `locations.id` |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `locations.tenant_id`, `memberships.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, location_id)` → `locations (tenant_id, id)`
- `(tenant_id, membership_id)` → `memberships (tenant_id, id)`

## memberships

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `user_id` | `UUID` | Yes | `users.id` |
| `role` | `VARCHAR(32)` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `users.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, user_id)` → `users (tenant_id, id)`

## organizations

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `slug` | `VARCHAR(64)` | Yes | — |
| `name` | `VARCHAR(200)` | Yes | — |
| `vertical_pack` | `VARCHAR(64)` | Yes | — |
| `pdf_retention_days` | `INTEGER` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |


## partner_endpoints

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `source_key` | `VARCHAR(32)` | Yes | — |
| `location_id` | `UUID` | Yes | `locations.id` |
| `label` | `VARCHAR(80)` | Yes | — |
| `disabled_at` | `TIMESTAMP WITH TIME ZONE` | No | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `locations.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, location_id)` → `locations (tenant_id, id)`

## partner_events

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `endpoint_id` | `UUID` | Yes | `partner_endpoints.id` |
| `event_id` | `VARCHAR(80)` | No | — |
| `type` | `VARCHAR(32)` | No | — |
| `status` | `VARCHAR(16)` | Yes | — |
| `reason` | `VARCHAR(40)` | No | — |
| `order_ref` | `VARCHAR(64)` | No | — |
| `received_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `summary` | `JSONB` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `partner_endpoints.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, endpoint_id)` → `partner_endpoints (tenant_id, id)`

## payments

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `transaction_id` | `UUID` | Yes | `transactions.id` |
| `method` | `VARCHAR(16)` | Yes | — |
| `amount_paise` | `BIGINT` | Yes | — |
| `status` | `VARCHAR(24)` | Yes | — |
| `provider_reference` | `VARCHAR(64)` | Yes | — |
| `captured_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `transactions.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, transaction_id)` → `transactions (tenant_id, id)`

## platform_job_runs

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `id` | `UUID` | Primary key | — |
| `job` | `VARCHAR(40)` | Yes | — |
| `status` | `VARCHAR(16)` | Yes | — |
| `started_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `finished_at` | `TIMESTAMP WITH TIME ZONE` | No | — |
| `counts` | `JSONB` | Yes | — |
| `error_class` | `VARCHAR(80)` | No | — |


## playbook_entries

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `campaign_id` | `UUID` | Yes | `campaigns.id` |
| `location_id` | `UUID` | Yes | `locations.id` |
| `verdict` | `VARCHAR(16)` | Yes | — |
| `treatment_n` | `INTEGER` | Yes | — |
| `treatment_repeat` | `INTEGER` | Yes | — |
| `holdout_n` | `INTEGER` | Yes | — |
| `holdout_repeat` | `INTEGER` | Yes | — |
| `uplift_bp` | `INTEGER` | Yes | — |
| `confidence_note` | `TEXT` | Yes | — |
| `lesson` | `TEXT` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `campaigns.tenant_id`, `locations.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, campaign_id)` → `campaigns (tenant_id, id)`
- `(tenant_id, location_id)` → `locations (tenant_id, id)`

## policy_chunks

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `document_id` | `UUID` | Yes | `policy_documents.id` |
| `section_ref` | `VARCHAR(120)` | Yes | — |
| `heading` | `VARCHAR(300)` | Yes | — |
| `content` | `TEXT` | Yes | — |
| `embedding` | `VECTOR(384)` | Yes | — |
| `metadata` | `JSONB` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `policy_documents.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, document_id)` → `policy_documents (tenant_id, id)`

## policy_documents

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `doc_key` | `VARCHAR(100)` | Yes | — |
| `title` | `VARCHAR(200)` | Yes | — |
| `topic` | `VARCHAR(64)` | Yes | — |
| `version` | `INTEGER` | Yes | — |
| `brand_id` | `UUID` | No | `brands.id` |
| `location_id` | `UUID` | No | `locations.id` |
| `effective_from` | `DATE` | Yes | — |
| `effective_to` | `DATE` | No | — |
| `source_uri` | `VARCHAR(300)` | Yes | — |
| `content_hash` | `VARCHAR(64)` | Yes | — |
| `source_type` | `VARCHAR(16)` | Yes | — |
| `status` | `VARCHAR(16)` | Yes | — |
| `uploaded_by` | `UUID` | No | `users.id` |
| `page_count` | `INTEGER` | No | — |
| `review_manifest` | `VARCHAR(64)` | No | — |
| `reviewed_by` | `UUID` | No | `users.id` |
| `reviewed_at` | `TIMESTAMP WITH TIME ZONE` | No | — |
| `category` | `VARCHAR(16)` | No | — |
| `public_passage` | `JSONB` | No | — |
| `review_binding` | `VARCHAR(64)` | No | — |
| `retired_at` | `TIMESTAMP WITH TIME ZONE` | No | — |
| `retirement_reason` | `VARCHAR(16)` | No | — |
| `purge_due_at` | `TIMESTAMP WITH TIME ZONE` | No | — |
| `retention_hold` | `VARCHAR(16)` | No | — |
| `purged_at` | `TIMESTAMP WITH TIME ZONE` | No | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `brands.tenant_id`, `locations.tenant_id`, `users.tenant_id`, `users.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, brand_id)` → `brands (tenant_id, id)`
- `(tenant_id, location_id)` → `locations (tenant_id, id)`
- `(tenant_id, reviewed_by)` → `users (tenant_id, id)`
- `(tenant_id, uploaded_by)` → `users (tenant_id, id)`

## proposal_offers

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `proposal_id` | `UUID` | Yes | `action_proposals.id` |
| `case_id` | `UUID` | Yes | `cases.id` |
| `asked_by` | `UUID` | Yes | `users.id` |
| `asked_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `expires_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `options` | `JSONB` | Yes | — |
| `chosen_code` | `VARCHAR(32)` | No | — |
| `chosen_at` | `TIMESTAMP WITH TIME ZONE` | No | — |
| `new_proposal_id` | `UUID` | No | `action_proposals.id` |
| `closed_reason` | `VARCHAR(24)` | No | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `action_proposals.tenant_id`, `action_proposals.tenant_id`, `cases.tenant_id`, `users.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, asked_by)` → `users (tenant_id, id)`
- `(tenant_id, case_id)` → `cases (tenant_id, id)`
- `(tenant_id, new_proposal_id)` → `action_proposals (tenant_id, id)`
- `(tenant_id, proposal_id)` → `action_proposals (tenant_id, id)`

## proposal_supersessions

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `old_proposal_id` | `UUID` | Yes | `action_proposals.id` |
| `new_proposal_id` | `UUID` | Yes | `action_proposals.id` |
| `switched_by` | `UUID` | Yes | `users.id` |
| `reason` | `TEXT` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `action_proposals.tenant_id`, `action_proposals.tenant_id`, `users.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, new_proposal_id)` → `action_proposals (tenant_id, id)`
- `(tenant_id, old_proposal_id)` → `action_proposals (tenant_id, id)`
- `(tenant_id, switched_by)` → `users (tenant_id, id)`

## refund_operations

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `transaction_id` | `UUID` | Yes | `transactions.id` |
| `proposal_id` | `UUID` | Yes | `action_proposals.id` |
| `idempotency_key` | `VARCHAR(128)` | Yes | — |
| `amount_paise` | `BIGINT` | Yes | — |
| `status` | `VARCHAR(32)` | Yes | — |
| `provider_reference` | `VARCHAR(64)` | No | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `action_proposals.tenant_id`, `transactions.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, proposal_id)` → `action_proposals (tenant_id, id)`
- `(tenant_id, transaction_id)` → `transactions (tenant_id, id)`

## signals

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `location_id` | `UUID` | Yes | `locations.id` |
| `metric` | `VARCHAR(32)` | Yes | — |
| `baseline_start` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `recent_start` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `recent_end` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `baseline_bp` | `INTEGER` | Yes | — |
| `recent_bp` | `INTEGER` | Yes | — |
| `baseline_n` | `INTEGER` | Yes | — |
| `recent_n` | `INTEGER` | Yes | — |
| `drop_bp` | `INTEGER` | Yes | — |
| `status` | `VARCHAR(16)` | Yes | — |
| `diagnosis` | `JSONB` | Yes | — |
| `diagnosis_source` | `VARCHAR(16)` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `locations.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, location_id)` → `locations (tenant_id, id)`

## tenant_settings

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `brand_id` | `UUID` | No | `brands.id` |
| `location_id` | `UUID` | No | `locations.id` |
| `key` | `VARCHAR(100)` | Yes | — |
| `value` | `JSONB` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `brands.tenant_id`, `locations.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, brand_id)` → `brands (tenant_id, id)`
- `(tenant_id, location_id)` → `locations (tenant_id, id)`

## ticket_messages

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `ticket_id` | `UUID` | Yes | `tickets.id` |
| `author` | `VARCHAR(16)` | Yes | — |
| `body` | `TEXT` | Yes | — |
| `sent_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `kind` | `VARCHAR(16)` | No | — |
| `template_id` | `VARCHAR(48)` | No | — |
| `sender_user_id` | `UUID` | No | `users.id` |
| `idempotency_key` | `VARCHAR(160)` | No | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `tickets.tenant_id`, `users.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, ticket_id)` → `tickets (tenant_id, id)`
- `(tenant_id, sender_user_id)` → `users (tenant_id, id)`

## tickets

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `customer_id` | `UUID` | Yes | `customers.id` |
| `transaction_id` | `UUID` | No | `transactions.id` |
| `category` | `VARCHAR(64)` | Yes | — |
| `status` | `VARCHAR(16)` | Yes | — |
| `channel` | `VARCHAR(16)` | Yes | — |
| `opened_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `closed_at` | `TIMESTAMP WITH TIME ZONE` | No | — |
| `case_id` | `UUID` | No | `cases.id` |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `cases.tenant_id`, `customers.tenant_id`, `transactions.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, customer_id)` → `customers (tenant_id, id)`
- `(tenant_id, transaction_id)` → `transactions (tenant_id, id)`
- `(tenant_id, case_id)` → `cases (tenant_id, id)`

## transactions

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `customer_id` | `UUID` | Yes | `customers.id` |
| `brand_id` | `UUID` | Yes | `brands.id` |
| `location_id` | `UUID` | Yes | `locations.id` |
| `source` | `VARCHAR(32)` | Yes | — |
| `external_ref` | `VARCHAR(64)` | Yes | — |
| `placed_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `total_paise` | `BIGINT` | Yes | — |
| `status` | `VARCHAR(16)` | Yes | — |
| `attributes` | `JSONB` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `brands.tenant_id`, `customers.tenant_id`, `locations.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, brand_id)` → `brands (tenant_id, id)`
- `(tenant_id, customer_id)` → `customers (tenant_id, id)`
- `(tenant_id, location_id)` → `locations (tenant_id, id)`

## users

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `tenant_id` | `UUID` | Yes | `organizations.id` |
| `email` | `VARCHAR(320)` | Yes | — |
| `display_name` | `VARCHAR(200)` | Yes | — |
| `password_hash` | `TEXT` | No | — |
| `password_is_demo` | `BOOLEAN` | Yes | — |
| `erased_at` | `TIMESTAMP WITH TIME ZONE` | No | — |
| `id` | `UUID` | Primary key | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |


## verifications

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `execution_id` | `UUID` | Yes | `executions.id` |
| `status` | `VARCHAR(16)` | Yes | — |
| `detail` | `JSONB` | Yes | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `executions.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, execution_id)` → `executions (tenant_id, id)`

## vertical_packs

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `id` | `UUID` | Primary key | — |
| `slug` | `VARCHAR(64)` | Yes | — |
| `version` | `INTEGER` | Yes | — |
| `definition` | `JSONB` | Yes | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |


## workflow_runs

| Column | PostgreSQL type | Required | References |
|---|---|---|---|
| `case_id` | `UUID` | Yes | `cases.id` |
| `status` | `VARCHAR(16)` | Yes | — |
| `step_count` | `INTEGER` | Yes | — |
| `llm_calls` | `INTEGER` | Yes | — |
| `error` | `TEXT` | No | — |
| `id` | `UUID` | Primary key | — |
| `tenant_id` | `UUID` | Yes | `cases.tenant_id` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Yes | — |

- `(tenant_id, case_id)` → `cases (tenant_id, id)`
