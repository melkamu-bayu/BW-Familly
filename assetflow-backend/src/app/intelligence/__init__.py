"""BW AI Business Intelligence.

Design rules (see docs/AI_BUSINESS_INTELLIGENCE.md):
- The revenue/expense ledger is the single source of internal truth; every
  figure is computed here, in Python, reproducibly, from those records.
- Each metric/forecast/alert carries the inputs, formula and record coverage
  that produced it ("evidence").
- When data is insufficient the engine says so; it never fills gaps with
  invented numbers. Language models (optional) only phrase results.
"""

ENGINE_VERSION = "bi-1.0.0"
