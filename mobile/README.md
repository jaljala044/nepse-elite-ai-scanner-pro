# NEPSE Elite AI — mobile research preview

This Expo/React Native app is the Android/iOS companion to the responsive web research terminal.

## Included in this build

- Home: read-only API status, candidate-universe count, canonical reviewed-row count, market-health status, missing-evidence list, and search over the API's returned loaded-symbol list.
- Scan: displays backend module readiness labels only; it does not create rankings, probabilities or BUY/SELL signals.
- Portfolio: explicitly unavailable until owner-scoped authentication and privacy acceptance are implemented. The preview does not request or store holdings.
- More: API-origin and privacy/safety disclosure.
- Native system light/dark appearance, accessible bottom tabs, and read-only research refresh.

## Build and validate

Use Node.js 22 from this directory:

```bash
npm ci
npx expo install --check
npm run typecheck
npm test
npx expo export --platform android --output-dir dist
npx expo export --platform ios --output-dir dist-ios
```

The repository workflow additionally generates a native Android debug APK and an iOS simulator .app, installs and launches the simulator build, and retains the artifacts for review. These are engineering artifacts, not store-ready signed releases or physical-device acceptance.

## Connection

Copy `.env.example` to `.env` and set `EXPO_PUBLIC_API_ORIGIN` to a dedicated HTTPS API origin that is owner-authorized for testing. Never place credentials, access tokens or private user details in Expo public environment variables. The app calls only:

- `GET /v1/research/readiness`
- `GET /v1/market-health`
- `GET /v1/symbols`

Requests use `credentials: omit`, `redirect: error` and `cache: no-store`. No private portfolio, history or trade route is called. No market-response persistence, offline market-data cache, background refresh or orders are implemented.

## Release gates

This preview remains research-only. Physical Android/iOS device acceptance, accessibility/security review, authenticated private-portfolio design, and an owner-authorized HTTPS staging origin are separate release gates. Missing or stale market data remains UNKNOWN.
