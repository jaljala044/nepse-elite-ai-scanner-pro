# Portfolio break-even scenario — Slice B

**Parent:** Issue #85  
**Scope:** User-configured sell-side cost scenario on top of the existing portfolio ledger.  
**Status:** Draft implementation; exact-head CI and independent review pending.

## Behavior

- Selects an open holding from the authenticated portfolio positions response.
- Uses the server-calculated remaining quantity and Decimal ledger cost basis as read-only inputs.
- Accepts user-entered sell-fee percentage, sell-tax percentage and fixed sell fee.
- Calculates the minimum gross sale price per share that recovers ledger cost after the assumed deductions.
- Uses integer paisa and BigInt arithmetic, rounding the required price upward to the next paisa so the scenario does not understate break-even.
- Rejects malformed/negative values, more than two decimal places, and combined percentage deductions of 100% or more.
- Clears the selected holding and output whenever private portfolio state is cleared.

## Formula

For quantity (Q), ledger cost basis (C) (paisa), fixed sell fee (F) (paisa), sell-fee rate (f) bps and tax assumption (t) bps:

`ceil_paisa((C + F) × 10,000 / (Q × (10,000 - f - t)))`

Both percentage assumptions are applied to gross sale proceeds. The fixed fee is deducted once.

## Explicit limits

- These are user-entered scenario assumptions only. They are not Nepal statutory tax rates, broker tariff advice, or current exchange/SEBON fee schedules.
- Inputs are page-memory only; they are not persisted or applied to the immutable transaction ledger.
- This is not a live valuation. No current price, market value, unrealized P&L, corporate-action adjustment, or investment recommendation is inferred.
- Existing transaction fees remain part of ledger accounting; the scenario does not rewrite historical transaction fees.
- A break-even price is not an exit signal and does not include liquidity/slippage or market impact.

## Tests

- Exact-paisa arithmetic, fee/tax assumptions, fixed fee, rounding and malformed input unit cases.
- Browser workflow checks the ledger-derived CFCL fixture, percentage assumptions, invalid combined rates and responsive layout.
- Existing portfolio owner-scope, accounting and authorization tests remain unchanged.
