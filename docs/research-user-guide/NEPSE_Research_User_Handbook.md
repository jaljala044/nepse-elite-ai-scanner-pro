# NEPSE Research User Handbook

NEPSE Elite AI Scanner Pro v3.1 · Documentation snapshot · December 5, 2026

**Research only.** Production release HOLD. Production AI DISABLED. Production BUY DISABLED. `admitted_records=0`. This guide describes code and evidence available on the audited branches. Actual visibility depends on the deployed commit, signed-in access and mounted data. Documentation leaves the independent qualification baseline unchanged. [S01, S16, S29, S36]

**Find your workflow.** Start with Markets and charts, then use Scoring and horizons for methodology, Evidence and timing for data interpretation, and Troubleshooting for unavailable results. Source IDs resolve to commit-permalink evidence in the companion Documentation Source Register.

## 1. Markets and charts

### Market overview and market health

On the Research dashboard, use Refresh data to update the headline counts and health panel. The Live market section shows provisional index and sector values, breadth, top lists and available floorsheet data from a public mirror. Inspect the last published session and freshness badge before comparing values. A feed refresh can change the retrieval time while the market session stays the same. The supply/demand display is aggregate quantity where available. Market depth tiers and full-session tape completeness are unqualified. [S01, S02]

The overview's Market health card can be UNKNOWN or insufficient. Its API depends on staged market evidence. Use the V3.1 Market health evidence form only with the appropriate producer JSON, verified session/calendar, index and eligible equity observations. That calculation is a separate research workflow from reading the live card. Pin the same session before comparing breadth, regime and sectors. [S03, S04]

### Sector rotation and stock discovery

Read sector indices in Live for observed market context. For sector rotation, use the V3.1 evidence form or the staged market-intelligence snapshot when connected. The research calculation requires dated benchmark data, effective sector membership and coverage of the expected constituents. Sector index moves alone cannot establish relative strength or rotation. [S02, S04, S05]

Use symbol search or Loaded equity universe to find a covered symbol. A company may be in the candidate universe with no loaded price history. In Institutional research scanner, enter symbols and a research date, pick Swing or Positional, and inspect evidence buckets and missing reasons. Blank symbols request the candidate universe. The dedicated four-horizon screen uses supplied evidence JSON and has its own scoring path. Its Top 10 watchlist is a generated shortlist. [S01, S06, S13]

### Daily and intraday charts

The standalone Historical chart reads daily observations in the primary chart scope beginning January 1, 2015. The stock-details Chart tab reads a separate authenticated candidate history and may plot only the last 120 observations. Its spacing follows observations and can skip real sessions. Check the symbol, date span, basis and withheld rows. The typed historical API takes an explicit decision cutoff and optional generation/release parameters. The stock-details candidate chart calls a different route. Do not assume a visible chart applies the typed reader's contract or supplies adjusted history. [S07, S08, S09]

For Intraday under stock details, choose a historical session, interval and source and load the evidence. The audited runtime supports 5, 15, 30 and 60 minutes and a Session bar where the qualified files exist. The 1-minute option is labeled unsupported. Buckets with ambiguous chronology can be excluded. Open and close describe first and last observed executions in the bucket. Empty buckets stay empty. Coverage depends on pinned transaction sources and identity. This view provides neither a live tick stream nor certified exchange open/close. [S08, S10]

## 2. Read broker, financial and portfolio views

### Broker intelligence

Use Broker context and pick the recovered-data mode and a window. The seven recovered P346 windows are **1D, 1W, 1M, 3M, 6M, 1Y and 2Y**. Default is 1M in the reviewed P346 API. Advanced ledger windows (weekly, monthly, yearly) are separate; their labels and session rules cannot substitute for P346 coverage. Read the window end and expected, observed and missing sessions together. Descriptive market-wide windows can be available while symbol-level broker aggregates are blocked for the generation. Missing and restricted observations contribute no inferred flow. [S01, S11, S12, S29]

**Gross turnover** adds buy and sell execution amounts for the channel. **Net turnover** is buy amount minus sell amount. A market-wide sum of broker gross includes both sides of each matched trade. **Participation** expresses activity relative to the reported window denominator. Use its supplied basis and avoid renormalizing displayed values to 100%. **Concentration** ranks channels by gross share of summed broker gross turnover. A high share describes activity through a small group of channels. [S11]

A positive or negative net-flow label is a description of the selected window. Persistent candidate classifications use repeated directional sessions and a separate evidence contract. The pattern detector also checks flow acceleration, price range/return, volume, turnover, and market/sector contradictions. If sessions or coverage are restricted, stop the interpretation at the measure that is supported. Broker IDs identify execution channels. They cannot establish beneficial ownership, coordination, manipulation or intent. [S11, S12, S28]

### Financial dashboard

Open Financial intelligence, choose a loaded symbol, and read the latest evidence-backed statement, valuation and quality notes. The normal browser request supplies the symbol. For a historical review, use the documented read contract with an explicit `as_of`. Check the reporting period and the available timestamp on each item, including restatements. Use Agent 2's existing glossary for exact formulas, metric units and field definitions. [S14, S15]

- **EPS and book value.** EPS is per share, and annualized EPS uses the reported annualization basis. Book value per share differs from total equity. Both can be affected by changes in share count.
- **Growth.** Compare matching periods, reporting entity, consolidation basis and quarterly versus cumulative basis. Earnings growth refers to earnings. Revenue growth requires explicit comparable revenue; a bank's operating income is a distinct metric. If evidence is missing, preserve the reason shown.
- **Valuation multiples.** Read P/E and P/B alongside the price date and the earnings or book-value basis. A multiple is a ratio in a particular dataset, with no implied price target. An unavailable denominator does not turn the multiple into zero.
- **Units and dates.** Read the unit on the row. NPR thousands and NPR per share are different scales. A displayed percentage and a decimal fraction need different formatting. Period end describes the measured interval, publication describes disclosure, and `available_at` determines whether it can enter the as-of view. Quarantined observations remain excluded from verified metric use. [S14, S15, S24]

### Portfolio, watchlists and risk

Private portfolio provides saved portfolios, positions, transactions, preferences and dashboard/alert views where sign-in and evidence are configured. Record only your intended research or tracking entries. Ledger actions affect the application records; the app does not submit an exchange order. A displayed valuation still depends on the availability and basis of its evidence. [S17]

Personal watchlists have owner-scoped GET/PUT API support. A dedicated personal watchlist editor was not found in the audited frontend. The Four-horizon Top 10 watchlist is an output of the screen, with no evidence that it is saved to the private watchlist. [S06, S13, S18]

For risk analysis use V3.1 Risk gates and Trade plan with the appropriate evidence payload. Inspect each hard block, structure, stop, targets and cost basis. Missing evidence can withhold eligibility. A scenario that clears a research gate remains a research result. [S13, S21]

## 3. Scanner methodology

| Component | Weight | Implementation and evidence boundary |
| --- | ---: | --- |
| Wyckoff | 25% | Event features exist for price/volume hypotheses. A valid, contiguous, scoped history is required for interpretation. |
| Minervini trend | 25% | The trend template evaluates moving-average and price structure from sufficient dated observations. |
| Relative strength | 15% | A universe ranking implementation exists. It needs aligned benchmark/peer prices, enough eligible observations and dated membership. |
| Broker footprint | 10% | Flow features exist. Qualified, dated floorsheet and broker/session evidence determine coverage. |
| Volume/VSA | 10% | Relative activity and price/volume behavior are computed from OHLCV; incomplete sessions can distort the baseline. |
| Liquidity | 5% | Tradability feature code exists. Order-book and execution evidence remain conditional; the public view exposes aggregate quantities. |
| Sector strength | 5% | Research scoring exists for verified sector and constituent evidence. A sector display alone cannot satisfy it. |
| SMC confirmation | 5% | Experimental structure features exist. The scoring adapter withholds experimental_only results; only observed evidence may contribute. |

Weights match the frozen specification. Feature code and research scoring are implemented. Real all-component qualification and the final common runtime are partial. SMC confirmation at production quality is blocked under the current evidence class. Calibrated confidence and production recommendations are unavailable. The initial methodology lists confidence and corporate-action normalization as planned work. For this snapshot, treat independently qualified adjusted-series scoring as blocked by evidence and treat confident production use as a roadmap item. [S19, S20, S30, S38]

The composite divides the weighted sum by the available weight and reports coverage separately. Below 80% coverage the rating is insufficient; 80% up to full coverage is provisional. A missing 5% SMC leaves at most 95% even when the other seven components are present. Bands begin at 95 Elite Opportunity, 90 Potential Market Leader, 85 Strong Buy Candidate, 80 Buy Watchlist, 70 Developing Setup, 60 Monitor and 0 Ignore. A band label is separate from eligibility. A score is not a probability; calibrated probability is null in this contract. [S19]

The core research action requires 100% coverage, composite at least 80, HIGH Stage-1 quality, confirmed structure, tradeable market, executable liquidity, reward/risk at least 2 and no hard blocks for internal BUY eligibility. This is a description of a code condition. User-facing production BUY remains disabled. The research orchestrator can use gross reward/risk when the cost-adjusted field is missing; treat gross-only outputs as incomplete when assessing executable risk. [S13, S19, S21]

## 4. Four research horizons

| Horizon | Entry evidence to look for | Invalidation and targets | Main constraints |
| --- | --- | --- | --- |
| T+2 | Confirm a defined short-window setup and the earliest plausible entry with qualified session evidence. | Predefine a nearby structural failure and first liquidity/price target. Account for gaps through the stop. | The horizon label and settlement clock are distinct. Check exit availability, volume, fees and price limits. |
| Swing | Seek a confirmed breakout, retest or range reversal with trend and volume context. | Use a pivot or failed retest for invalidation. Mark the next level and any secondary target. | Use verified sessions and compare expected size with tradable liquidity. Avoid late entries with weak net R. |
| Positional | Look for a base or sustained trend with meaningful benchmark and sector context. | Set invalidation at the larger structure. Review targets and position limits as evidence changes. | Require reliable corporate-action chronology across the longer holding window, plus concentration and execution controls. |
| Investment | Begin with effective issuer identity, comparable financials, valuation and reporting availability. | Invalidate the thesis on materially changed evidence or unsupported valuation assumptions. Use scenarios and structural levels only where supported. | Research review only. Monitor CA, reporting lag and liquidity. Fundamentals alone cannot generate a technical BUY. |

The engine's research ranges are 3–5, 5–20, 21–126 and 126–504 sessions. A separate replay uses fixed 5/20/60/120-session parameters. Record the specific engine and settings when comparing outcomes. A session-range convention is not an execution promise. [S13, S21, S22]

**Hypothetical example.** Entry NPR 500, structural invalidation NPR 475, first target NPR 550. Gross risk is NPR 25 and gross reward is NPR 50 per share, or 2.0R. If an illustrative NPR 5 per share friction applies to either outcome, net reward is NPR 45 and risk is NPR 30, or 1.5R. This assumed friction is arithmetic only. Actual schedules, size, fills and exit timing can change results. [S21, S22]

## 5. Evidence, timing and corporate actions

| Label | Meaning for a research user |
| --- | --- |
| Raw exchange record | A source observation published by the exchange in its native representation. Preserve source bytes, capture context and field semantics. It may need finality and reconciliation checks. |
| Third-party record | A provider's observation or reconstruction. Check independent lineage, units and adjustments. Two republished copies can share one underlying source. |
| Verified evidence | Evidence passed a named check such as bytes, row match or identity. Read the exact dimension before treating it as eligible. |
| Research-only observation | Available for the stated exploration. Further eligibility and approval gates remain. |
| Restricted record | A specific missing or conflicting dependency limits use, such as broker coverage, price basis or chronology. |
| Quarantined record | An exception is held outside the qualified input path while evidence conflicts or fails a check. Its audit trail is retained. |
| Eligible record | Meets the stated eligibility contract for a particular purpose and generation. |
| Authorized record | Has the required approval covering the exact record and scope. A file hash by itself establishes byte binding. |
| Admitted record | Has actually passed the controlled admission process. A stored or displayed observation can remain unadmitted. |

### Example · Agent 8 successor rel-2026-12-05a

Agent 8's committed membership report records 177,974 distinct research price keys and 636 restricted floorsheet rows. Of the restricted rows, 470 overlap the price keys and 166 are floorsheet-only. These are different populations. The successor certification artifact separately reports 211,311 blocked certification rows, zero eligible and zero admitted. The envelope records dataset SHA-256 `c0ba3fcc57d5d7765c20e8b0ed4f46da24931511c5df3b2dc3617ff205db85d9`. The package binds a research generation. Its report describes staging-tool readback. That report alone does not establish deployment, approval or application acceptance. [S23, S29, S30, S31]

The certification summary contains a legacy field `authenticated: true` with an explicit hash-binding-only authenticator. The standing independent control treats this as byte binding rather than signer authentication. Preserve the zero-admission policy and read the exact approval scope. [S30, S32, S36]

### Information available at the time

`trade_date` names the session represented by the observation. `available_at` names when the evidence could enter a decision. A date of trade, report period end, retrieval timestamp and public disclosure can all differ. A correction published on a later day cannot be assumed known earlier. Use a timezone-aware cutoff and the evidence availability timestamp; the successor's certification rule looks for an on-or-before-session-end availability in Nepal exchange time. [S09, S24, S30]

Use an effective-dated security ID and status. A current ticker can refer to a different earlier entity or omit a predecessor. Suspensions can prohibit fills across relevant sessions. Missing trading observations should stay missing. Price and identity series need explicit dating for mergers and symbol changes. [S09, S25]

- **Bonus shares and splits** change the number of shares and the per-share basis. Compare a raw series across the event only with the event context attached.
- **Rights** involve entitlement and subscription terms. A price change by itself cannot establish entitlement or subscription behavior.
- **Mergers** require verified predecessor/successor identity, exchange ratio and effective chronology. Approval, book closure and resumed trade can be different dates.
- **Raw prices** retain the recorded basis. **Adjusted prices** need a verified method tied to exact events, dates and amounts. If evidence is missing, keep the adjusted comparison or return unavailable. [S24, S25, S26, S30]

## 6. Readiness and troubleshooting

Research readiness reports universe and loaded-history coverage and flags for implemented research modules. Release status is a separate read-only view for available generation, certification and admission fields. It can show UNKNOWN when sources are disconnected. Compare the structured values against the loaded generation. The readiness explanation includes hardcoded 281/204 examples, and the rendered copy conflates missing loaded history with admission. Use structured, generation-specific counts when present. Loaded, eligible and admitted measure different states; refer to the release panel for admission. [S01, S16, S29]

| What you see | Safe user action | Developer or evidence-owner action |
| --- | --- | --- |
| UNKNOWN | Read the field description and check the symbol and session. Leave the value unresolved. | Connect or validate the appropriate evidence and status mapping. |
| UNAVAILABLE | Check date, interval and access. Keep the unavailable reason if a refresh returns the same result. | Trace the route, verified payload, identity and input contract. |
| RESEARCH_ONLY | Inspect the evidence and limits of the view. | Preserve the scope in downstream consumers. |
| BLOCKED | Record the gate and generation. Continue only in a permitted research view. | Resolve the authority, artifact or eligibility dependency through its existing owner. |
| STALE | Check the last verified session and exchange-calendar context. Avoid treating stale as current. | Diagnose feed freshness or session classification. |
| NO_TRADE | Record the blocker or insufficient coverage and leave the scenario unexecuted. | Check a gate only when source behavior contradicts its contract. |
| Production disabled | Use the available research features. | Production activation requires separate release qualification and owner authorization. |
| Missing generation | Save the message and the visible generation ID if any. View available research coverage without switching identities. | Verify mount, integrity, lifecycle and policy. |
| Missing historical observations | Keep gaps blank. Record date range, symbol and source. | Resolve effective listing, halt, calendar or source coverage. |
| Incomplete broker coverage | Treat statistics as bounded by the shown window and observed sessions. | Reconcile genuine missing sessions and source applicability. |

An issue report is actionable with module, symbol or window, decision cutoff, visible generation, and exact status text. Omit account secrets and tokens. This guide covers user workflow. Agent 9's deployment runbook and Agent 11's device checklist remain the references for operations and device acceptance. [S01, S02, S09, S11, S16, S33, S36]

## 7. Research limitations and disclosures

- **Survivorship bias.** Selecting current active companies alone can omit failures, suspensions and mergers. Use historically effective identity and session eligibility.
- **Selection bias.** A narrow set of recovered symbols, sectors or dates can make a method look stronger than it is. Record the universe and why records were omitted.
- **Data leakage.** Later disclosures, revised bars, fitted parameters or outcomes must remain unavailable to earlier simulated decisions. Set partitions and freeze parameters before evaluating outcomes.
- **Execution.** Fees, taxes, spread, slippage, session settlement and position size change outcomes. A historical candle does not demonstrate that a limit order filled. Gaps can make a stop price unreachable.
- **Coverage.** Missing sessions, incomplete floorsheets, unresolved identities and unverified adjustments can alter both signals and simulated returns.
- **Performance.** Synthetic tests verify behavior in controlled cases. A historical replay has assumptions, and live conditions can differ in liquidity, latency and fills. The reviewed evidence does not establish real-market profitability or independently accepted performance. [S22, S25, S27, S29, S36]

## 8. Documentation validation and existing work

**COMPLETED_PREVIOUSLY — SKIPPED.** Agent 2's financial glossary and dashboard contract, Agent 5's broker method and coverage reports, Agent 9's operational runbook, Agent 11's device checklist and the prior release audit. This guide links to them and supplies user interpretation. [S12, S14, S15, S33, S36]

**Documented differences.** Legacy Scan and the V3.1 evidence screen have separate entry points. Research horizon ranges and fixed replay lengths differ. The personal watchlist API exists while the visually named Top 10 watchlist is a research output. Agent 6's isolated client on the integration head reads an older missing-session list key; its #583 successor already handles the current key. The stock-details candidate chart uses its own endpoint. These differences limit what can be claimed from an on-screen result. The readiness copy finding was sent to the existing Agent 9 assignment. [S06, S08, S09, S13, S16, S18, S22, S34]

The visual glossary uses original, synthetic diagrams. Its technical terms describe interpretations of chart shapes or price/volume behavior, with no historical NEPSE prices, venue-confirmed participant intent or execution assurances. See Source Register for exact references and Feature Availability Reference for the audited branch scope. [S20, S35]
