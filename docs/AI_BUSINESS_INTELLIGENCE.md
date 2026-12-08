# BW AI Business Intelligence

BW AI Business Intelligence is the management analytics module of BW Familly Asset Manager. It is available in the admin web (**BW AI Business Intelligence** in the sidebar) and in the mobile app (**More → BW AI Business Intelligence**).

It has eight sections:

- **Overview**: executive summary, health score, KPIs, comparisons, business lines and targets.
- **Forecasts**
- **Risks & alerts**
- **Ethiopian market**
- **AI advisor**
- **Growth planner**
- **What-if simulator**
- **Reports**

## 1. Design rules

1. **The server computes every figure.** All figures come from `revenue_transactions` and `expense_transactions` (soft-deleted rows excluded) and from the asset, account and register tables. The browser and the mobile app only display results.
2. **Nothing is invented.**
   - When the records cannot support a figure, the API returns `insufficient_data` with a reason. It never returns an estimate in that case.
   - There is no health score below 50% data coverage.
   - There is no forecast with fewer than 6 complete months of history.
   - No initiative is quantified without the records it depends on.
3. **A language model is optional, and it never produces numbers.**
   - The deterministic engine writes every answer.
   - A configured model may only *reword* an answer. The wording is accepted only if every number in it matches a computed fact (`numbers_grounded`, within 0.5%). Otherwise the engine's text is shown.
4. **Simulations never touch the accounts.** The simulator is a pure function. A "saved" scenario is stored as a snapshot in `bi_reports` and is never written to the ledger.
5. **Market research is cited.**
   - Every item records its publisher, publication date, research date, URL, reliability and fact type (verified_fact, reported, projection or estimate).
   - Findings are paraphrased from the source.
   - The "implications" text is labelled as an AI interpretation, not a fact.
   - Items found by AI web search are stored as `pending_review` and stay hidden until a super admin approves them.
6. **Reproducibility.** Every stored report records the engine version (`bi-1.0.0`), its inputs, the data-as-of date, and the AI provider/model if one was used.

## 2. Data availability matrix (production, 2026-12-08)

The production database was profiled read-only and aggregates only (`scripts/data_profile.py`, workflow *Inspect production schema*, run 48095698567).

| Data | Production status | Analytics it enables | Behaviour today |
|---|---|---|---|
| Revenue transactions | **0 rows** | Revenue, profit, margins, growth, forecasts, health score | Shown as 0 / "insufficient data" |
| Expense transactions | **0 rows** | Cost analysis, cash flow, runway | Shown as 0 / "insufficient data" |
| Business units | 11 | Business-line structure | Used |
| Vehicles / machines | 7 (purchase price, value and mileage all empty) | Utilization, revenue-to-value ROI | Utilization "insufficient data"; data-quality alert raised |
| Rental houses | 2 (monthly rent = 0 on both) | Rent due and collection | "Set rent" alert and initiative |
| Tenants / rent payments | 0 | Collection rate | Not computed |
| Accounts | 2 (balance 0) | Cash position, runway | Cash shown as ETB 0 |
| Products | 1 (1 low stock) | Inventory value, low stock | Low-stock alert |
| Shop sales / purchases | 0 | Shop margin, demand | Not computed |
| Gold-project transactions | 0 | Project return | Not computed |
| Customers / suppliers balances | none outstanding | Receivables / payables | Shown as 0 |

**Consequence:** until transactions are recorded, the module still works on structure, register data and market research. The critical alert, executive summary and the top planner initiative all say that recording transactions is the first priority. As records accumulate, the following become available automatically:

| Minimum history | What it enables |
|---|---|
| 3 complete months | Simulator baseline, health score |
| 6 complete months | Forecasts |
| 12 complete months | Seasonal models, year-on-year comparison |
| 24 complete months | Holt-Winters seasonal model |

## 3. Metrics and formulas

All profit figures are on a cash basis, the same basis as the Reports module.

- **Gross profit** = revenue − direct costs. Direct costs are: inventory purchases, fuel, spare parts, maintenance, transport, project costs, equipment, materials and labour.
- **Net profit** = revenue − all expenses.
- **Net margin** = net profit ÷ revenue.
- **Comparisons**: month vs previous month, quarter vs previous quarter, and last 12 months vs the 12 before. Each is shown only when the earlier period has records.
- **Asset utilization** = active vehicles/machines with revenue in the last 30 days ÷ active vehicles/machines.
- **Cash position**:
  - account balances;
  - receivables (customers' outstanding balance);
  - payables;
  - inventory at cost;
  - outstanding rent;
  - runway = cash ÷ average monthly net outflow (only when 3+ months of expenses exist).
- **Health score (0–100)**: a weighted average of five components.

| Component | Weight | Scoring rule |
|---|---|---|
| Profitability | 30 | −10% margin = 0, +25% = 100 |
| Growth | 20 | 3 months vs previous 3: −20% = 0, +20% = 100 |
| Liquidity | 20 | Runway: 0 months = 0, 3 months or more = 100 |
| Stability | 15 | Variation (std ÷ mean) of monthly profit: 0.2 or less = 100, 1.5 or more = 0 (needs 6 months) |
| Diversification | 15 | Largest business line's revenue share: 40% or less = 100, 90% or more = 0 |

  Weights are re-normalised over the components that have data. No score is shown when less than 50% of the weight is available. Bands: strong ≥ 75, fair ≥ 55, weak ≥ 35, critical < 35.

## 4. Forecasting methodology

- **Series forecast** (each can be filtered by business line):
  - revenue, expenses, direct costs, operating costs;
  - maintenance & spare parts, fuel, inventory purchases (as a shop-demand proxy);
  - gross profit (revenue − direct costs) and net profit = net cash flow (revenue − expenses), each with combined ranges;
  - asset utilization % (vehicles and machines earning revenue each month; clamped to 0–100).
- **Not forecast (disclosed in the UI)**: working capital. Only current balances are stored, not month-end history.
- **Horizons**: 3, 6, 12 and 24 months. The horizon is capped at the length of the history, and a limitation note says so.
- **Eligible methods, by months of history**:

| Months of history | Methods allowed |
|---|---|
| Below 6 | No forecast |
| 6 or more | Moving average, simple exponential smoothing, damped-trend Holt, linear trend regression (least squares) |
| 12 or more | Seasonal naive added |
| 24 or more | Holt-Winters additive added |

- **Model selection**:
  - the last k months are held out (k = max(2, min(6, n/4)));
  - each eligible method is fitted on the rest;
  - the method with the lowest holdout MAE is chosen;
  - MAE, sMAPE and MASE for every method are returned and shown.
- **Ranges**: 80% and 95% ranges assume normal one-step errors that grow with √horizon. They are approximate, and the UI says so.
- **Tests**: on synthetic data the engine selects the right method for trend and for seasonal series. A noiseless 18-month trend forecasts the next 6 months within 5% (`tests/test_intelligence_engine.py`).

## 5. Early-warning alerts

Each alert gives:

- what happened, with evidence;
- why it matters;
- the estimated impact in ETB, with how it was estimated;
- the recommended action, urgency and a link.

Alerts have a unique key, so duplicates cannot appear. Rules:

- **Data quality**: no transactions (critical), stale data, short history, rent set to 0, vehicle values missing.
- **Financial**:
  - revenue decline;
  - expense increase;
  - margin deterioration;
  - category spike;
  - negative cash flow;
  - low runway;
  - unprofitable unit;
  - revenue concentration.
- **Operational**: idle asset, maintenance spike, unpaid rent, high receivables, low stock, unusual transaction (above Q3 + 3×IQR of past amounts, last 30 days).

**Background job**: critical and high alerts are sent as `bi_alert` notifications to active decision makers (super_admin and manager roles).

- Each alert is sent at most once per 7 days.
- The scan runs in the background at most every 6 hours, triggered by dashboard use. The free host sleeps when idle, so a timer would not fire reliably.
- It also runs on *Notify management* and via the existing `POST /notifications/generate`.
- When an AI provider is configured, the same background job researches one market topic per day (rotating through 7 topics). Results wait for approval. One attempt per day at most, logged in `bi_ai_usage`.

## 6. Ethiopian market research

There are 18 curated items, researched on 2026-12-08 and seeded by migration 0003. Topics:

- inflation (ESS / Trading Economics);
- NBE policy rate and MPC decisions;
- IMF ECF reviews;
- exchange rate;
- fuel prices and fuel imports;
- cement market (Addis Fortune; IMARC estimate, labelled as a commercial estimate);
- gold sales to NBE and private banks;
- Addis Ababa rent cap and Rent Control Proclamation 1320;
- Income Tax Proclamation 1395/2025 and VAT Proclamation 1341/2024;
- UNDP quarterly economic profile.

Each item has a `review_after` date and is flagged "review due" after it. No competitor names, market shares or prices were invented. Where a figure is a forecast or a vendor estimate, it is labelled as such.

**Live refresh**: a super admin can ask the configured provider (Anthropic web-search tool) for new sources on a topic.

- Output that is malformed, or that has no URL or publisher, is rejected.
- Valid results are saved as `pending_review` and shown to other users only after approval.

## 7. AI advisor

- **Intents** are detected by English and Amharic keywords: performance, growth/loss, forecast, risks, under-utilized assets, costs, returns, expansion, market, improve profit, priorities, what-if (for example "fuel +20%") and revenue target.
- **Each answer** contains text, facts (value, unit, source), an optional table, sources, actions, uncertainty and coverage.
- **Conversation memory**: conversations are stored per user in `bi_conversations` / `bi_messages`. Users can read only their own. A what-if follow-up ("and 30%?") reuses the previous variable.
- **Language**: without a provider, answers are in English even for Amharic questions. With a provider, the model is asked to reply in the language of the question, and the numeric grounding check still applies.
- **Failure modes**: provider not configured, timeout, HTTP 429/5xx, malformed response, budget reached, or ungrounded numbers. In every case the engine's answer is returned with an explanatory note, and the request never fails.

## 8. Growth planner and simulator

**Growth planner**

- Horizons: 30 days, 90 days, 6 months, 12 months and 3 years.
- Initiatives are ranked by: impact 30%, return 20%, feasibility 15%, low cost 15%, speed 10%, low risk 10% (ratings 1–5, scaled to 0–100).
- Ratings come from a documented catalogue and are labelled as management hypotheses.
- Each initiative lists evidence (records and/or research), KPIs and risks.
- It is either quantified from records (for example 5% of recorded fuel spend), or lists the inputs it needs.
- Scenarios (conservative / base / optimistic) scale only the quantified benefits.

**What-if simulator**

- Baseline: the average of up to 6 recent complete months (needs 3 or more), or a manual baseline labelled as assumptions.
- Levers:
  - price;
  - volume growth;
  - purchase/fuel, operating, employee and inventory costs;
  - birr depreciation × import share;
  - investment and its revenue and running cost;
  - expansion cost;
  - loan (annuity).
- Outputs: monthly path, totals vs baseline, break-even revenue, contribution margin, payback, loan payment, and warnings (negative cash, no break-even, no payback).

## 9. Governance and security

- **Permissions** (migration 0003 and `seed.py`):

| Role | intelligence:read | intelligence:generate | intelligence:manage |
|---|---|---|---|
| super_admin | yes | yes | yes |
| manager | yes | yes | — |
| accountant | yes | — | — |
| staff | — | — | — |
| viewer | — | — | — |

  - **generate**: save reports and scenarios, set targets, send notifications.
  - **manage**: research refresh and approval.
  - Confidential forecasts are therefore visible to management roles only. The API enforces this; the UIs only hide navigation.
- **AI keys** exist only as server environment variables: `AI_PROVIDER` (`none` | `anthropic` | `openai_compatible`), `AI_API_KEY`, `AI_MODEL`, `AI_BASE_URL`, `AI_TIMEOUT_SECONDS`.
  - Neither the web bundle nor the APK contains provider code or keys.
  - `/intelligence/status` reports only whether a provider is configured, never the key.
- **Cost control**:
  - every call is logged in `bi_ai_usage` (tokens, estimated cost from `AI_PRICE_INPUT/OUTPUT_PER_MTOK_USD`, outcome);
  - calls stop when the month's spend reaches `AI_MONTHLY_BUDGET_USD` (default 10).
- **Migration 0003** is additive. It creates 6 tables, adds permission rows for existing roles and inserts the curated research (idempotent: `ON CONFLICT DO NOTHING`).
  - Downgrade drops only those tables and the `intelligence` permission rows.
  - It was tested up → down → up on a scratch database.
  - No existing table or row is changed.

## 10. AI provider evaluation (prices checked 2026-12-08)

| Criterion | Anthropic (Claude Haiku 5.5) | Google Gemini API (Flash) | OpenAI (mini models) |
|---|---|---|---|
| Available to Ethiopian developers | Yes (supported-countries list) | Yes | Yes |
| List price, input / output per 1M tokens | $0.10 / $0.50 (prompts up to 100K tokens) | Gemini 3.8 Flash: $0.75 / $3.75 until 31 Dec 2026, then $1.50 / $7.50 | GPT-5.4 mini: $0.75 input |
| Free tier | No | Yes, but free-tier data may be used to improve Google's products | No |
| Web research | Web-search tool, $10 per 1,000 searches | Grounding with Google Search: 5,000 free requests per month, then $14 per 1,000 | Web-search tool |
| Fit with this code | Native (`AI_PROVIDER=anthropic`, enables research refresh) | Via an OpenAI-compatible endpoint (`openai_compatible` + `AI_BASE_URL`); no web research | Native (`openai_compatible`); no web research in this layer |

Sources: platform.claude.com pricing, ai.google.dev/gemini-api/docs/pricing, openai.com/api/pricing.

**Estimated cost with Claude Haiku 5.5** (assumptions, not measurements):

- One advisor answer ≈ 2,000 input + 400 output tokens ≈ **USD 0.0004**. 1,000 questions a month ≈ USD 0.40.
- One research refresh ≈ 5 searches + ~30,000 input + 2,500 output tokens ≈ **USD 0.05–0.06**. Daily refresh ≈ USD 1.80 a month.
- **Expected total: under USD 3 a month.** It is capped by `AI_MONTHLY_BUDGET_USD` (default 10), and the default cost-tracking prices match Haiku 5.5.

**Recommendation**: Anthropic Claude Haiku 5.5. It is the cheapest of the three at list price, it is the only one wired for live web research here, and Anthropic's commercial terms say API inputs are not used for model training by default. Gemini's free tier suits experiments but not confidential company figures.

**Without a key**, everything except AI rewording, Amharic replies and live web research works.

## 11. Limitations

- With no recorded transactions, performance, forecasts and the health score cannot be produced. This is by design.
- Ranges assume normally distributed errors. Short or intermittent series give wide or unreliable ranges, and this is flagged.
- Rent-cap details for 2026/27 come from media reports. The item says so, and the official directive should be checked.
- Amharic answers need a configured provider.
