# NEPSE Elite AI — mobile foundation

Research-only Android/iOS Expo prototype. Use Node.js 22 and run the following from this directory:

```bash
npm ci
npx expo install --check
npm run typecheck
npx expo export --platform android --output-dir dist
```

The `mobile/package-lock.json` file is committed and `npm ci` installs the exact reviewed dependency graph. The `mobile-lockfile-sync` workflow regenerates and commits the lockfile when the pinned direct dependencies change on this preview branch. The `mobile-checks` workflow verifies dependency compatibility, TypeScript and Android/iOS JavaScript-bundle exports. These exports are not native Android APK/AAB or iOS archive builds and do not replace physical-device acceptance.

Home, Scan, Portfolio and More are navigable placeholders. Device appearance controls light/dark mode. No live data, account credentials, holdings, recommendations, network requests or orders are enabled. Missing values are explicitly unavailable. Do not ship until dependency pinning, native/device validation, accessibility, authentication, shared API contracts, privacy and security acceptance pass. App identifiers are provisional.

Next: obtain independent review, add native Android/iOS build and physical-device smoke testing, then connect only reviewed read-only API contracts after backend privacy acceptance.
