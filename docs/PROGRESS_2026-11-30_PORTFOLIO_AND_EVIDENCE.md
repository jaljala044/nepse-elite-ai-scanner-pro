## November 30 portfolio web and evidence replay

Base reviewed: `e2e28960cddcd58c2ab759737a5739c46f16ee3f`.

- Issue #85: the private web view exposes create, rename and removal through the existing owner-scoped API. The browser uses same-origin credentials, suppresses duplicate in-flight actions and reloads from the ledger after each mutation. The account gateway and deployment approval are still required for live use.
- Issue #5: replayed the pinned archives and current project calendar. 196,784 candidate rows and two invalid-OHLC bounds findings reproduced. Ledger SHA-256 `c6700f20e20679a73bc5c64e2f1ef634dfa8531b69626553716237fa570f2d93`. All remain in review. The changed calendar join must not be compared by hash against the older artifact as though its inputs were identical.
- Lifecycle: the 281-row input structurally matches its pinned security-ID crosswalk. 237 trading starts remain unverified in this input. No first trade or valid-from date was promoted.
- P01: #518's independent Saturday recommendation is on main. Calendar application awaits authorization. April 5, March 6 and October 17 still require stronger exact-date evidence for unresolved claims. September 4's floorsheet shortfall remains separate.
- Deployment: #81 precedes #82, and #83 branches from #81. #84 is merged into the #82 branch. Local backend acceptance passed. Container persistence needs an environment with Docker.
