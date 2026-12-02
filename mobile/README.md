# ICARUS for phone

Native iOS/Android observer for the canonical `reppiks490/Icarus` runtime, with an explicit rate-limited backtest request and no trade-state mutations. The desktop counterpart is [ICARUS Desktop](../desktop/README.md).

> **Status 2026-12-01:** the client code and bundle exports are complete.
> Installing on a phone is deferred by owner directive: it needs the owner's
> linked Expo project, signing credentials, and a reachable HTTPS/private
> gateway. A local Android debug build attempt was interrupted by a workspace
> resource limit and produced no artifact. Nothing here is a signed or installed
> build.

## What exists now

- Expo SDK 57 / React Native 0.86 client named **ICARUS**, with a dedicated app icon and Android adaptive icon.
- Device pairing through the dedicated ICARUS mobile observation gateway.
- Rotating per-device refresh credentials stored with Expo SecureStore.
- Short-lived signed sessions; the phone never receives the engine admin token.
- Long-poll live snapshots for engine status, system audit, and briefing.
- Native candlestick chart and recent closed-trade drilldown.
- Backtest Lab with selectable candle/session settings and a four-way Regular/Heikin Ashi × RTH/ETH comparison matrix.
- Authenticated Adaptive Brain, APEX Ω, Learning Health, Possibility Ψ, Engine Control, and Data Integrity readouts.
- Per-device revocation.
- EAS build profiles for development, internal preview, and production.
- A Research + Backtest Lab that can start rate-limited analysis jobs without exposing trading mutations.
- System-health push notifications with explicit device opt-in, Expo token registration, and server-side transition filtering.

Trade-state mutations remain intentionally absent from the mobile gateway.

## Development

Requires Node.js 22.13.x or later for Expo SDK 57.

```bash
cd mobile
npm install
npx expo install --check
npm run typecheck
npm run start
```

The repository CI also bundles the iOS and Android JavaScript exports.

## Get it onto a phone

For a quick development run, install **Expo Go** on the phone and run `npm start`, then scan the QR code while the computer and phone share a network.

For an installable internal build, first link the owner's Expo project once (below), then run:

```bash
npx eas-cli@24.8.0 build --platform all --profile preview
```

EAS produces the signed install link/artifact for the owner's devices. The app cannot pair until the phone can reach the HTTPS/private gateway on port 8792.

## Pairing

Start the engine normally on loopback, then set gateway secrets outside the repository:

```bash
export ICARUS_ADMIN_TOKEN='<engine admin token>'
export ICARUS_MOBILE_PAIRING_SECRET='<long random secret>'
icarus-mobile-gateway doctor
icarus-mobile-gateway serve
```

The gateway binds to `127.0.0.1:8792` by default. Put TLS in front of it with a local reverse proxy such as the sample Caddy configuration under `deploy/`. Do not expose engine port 8791.

In the app, open Settings, enter the HTTPS gateway URL, a device label, and the pairing secret. The secret is used for that pairing request and is not retained after success.

## Device operations

```bash
icarus-mobile-gateway devices
icarus-mobile-gateway revoke <device-id>
```

The app can also revoke its own current credential.

## Remaining release dependencies

A usable phone build and pairing require owner-side steps that are not completed by the desktop restart:

- Link `mobile/` to the owner's Expo project and add its project ID to `mobile/app.json` (currently absent; the app icon and identifiers are already configured).
- Authenticate with Expo and use `EXPO_TOKEN` only as a local or CI environment secret if running EAS automation; never commit it. Current repository CI exports the iOS and Android JavaScript bundles but does not run EAS builds.
- For a physical phone, provide a reachable HTTPS/private-network gateway hostname and pair through the read-only gateway. Keep engine port 8791 private.
- Store distribution also needs the owner's Apple/Google developer accounts and signing credentials.

The code and CI bundle exports are integrated; no claim is made that an EAS build was signed, installed, or paired.


## Compatibility

The app requires the ICARUS Mobile API v1 health contract and verifies that trade-state mutations are disabled before pairing. Windows launch instructions: [../docs/icarus/MOBILE_WINDOWS.md](../docs/icarus/MOBILE_WINDOWS.md).
