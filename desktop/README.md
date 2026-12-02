# ICARUS Desktop

A native desktop window for the ICARUS paper engine. It wraps the existing canonical dashboard instead of forking strategy, portfolio, or execution logic.

## What it does

- Connects only to a loopback ICARUS engine (`127.0.0.1`, `localhost` or `::1`); remote hosts and URLs with paths or credentials are refused.
- Verifies both `/healthz` and the access token before opening the dashboard.
- Keeps the dashboard bearer token encrypted with the operating system secure store whenever one is available.
- Loads the dashboard in an ephemeral Electron partition, so the dashboard's localStorage copy of the token is not written to disk and disappears when the app closes.
- Denies permission requests, blocks `<webview>`, keeps navigation inside the configured engine origin, and sends external links to the default browser.
- Provides the dashboard's existing read/write roles unchanged. The shell itself adds no trading authority and does not start a second engine.

## Run it

Start the engine normally first (for example your existing Windows launcher, or `icarus-engine run`). Then:

```bash
cd desktop
npm install
npm start
```

Enter `http://127.0.0.1:8791` and the owner or viewer token from the dashboard's **Token** panel. The app keeps working through dashboard reloads without asking again.

For a development build with DevTools available:

```bash
npm run dev
```

## Build installers

Choose the target for the computer you are on:

```bash
npm run dist:win     # Windows NSIS installer + portable executable
npm run dist:mac     # macOS DMG
npm run dist:linux   # Linux AppImage
```

Output goes to `desktop/release/`. Cross-platform builds are not claimed: build macOS on macOS and preferably Windows on Windows. The generated applications are unsigned until you supply your own code-signing identity and notarization credentials. Windows SmartScreen and macOS Gatekeeper will warn about an unsigned build.

`npm run pack` creates an unpacked app directory for local inspection.

## Checks

```bash
npm run check
```

This syntax-checks the main, preload, URL policy and engine client, then runs the Node tests. The tests cover loopback URL validation, navigation policy, health/token verification, bad-token refusal, non-ICARUS responses and refused connections.

## Relationship to the phone app

The phone client lives in [`../mobile`](../mobile/README.md). It talks to the dedicated `icarus-mobile-gateway` on port 8792, never to the engine port, and has no trade-state mutations. The desktop shell talks only to the loopback engine, so the two clients keep separate security boundaries.

## Security limits

- This is an operator console on the same computer as the engine. It is not a remote-access product, and port 8791 must stay private.
- The token is only as protected as the OS account and secure store. A compromised desktop session can still read the dashboard it is authorized to use.
- The app does not verify engine source integrity, market-data freshness, or strategy evidence. Those remain the engine's responsibility and its existing dashboards/gates.
- Unsigned builds and store distribution still need the owner's signing credentials.
