# ICARUS MFFU / NinjaTrader connection

This companion provides account telemetry and order/execution event readback plus a source-derived public-rule preview for the exact selected MFFU program, stage, size and variant. The AddOn contains a NinjaTrader Simulation-only command executor for submit, cancel, change, and single-instrument flatten. The local bridge currently returns no commands and keeps `execution_authorized=false`; a compile-time disabled gate also prevents dispatch. No qualification or command-issuance path is active. ICARUS broker arming remains disabled.

## Owner setup

1. The MFFU account owner signs into NinjaTrader Desktop with their MFFU credentials and selects the MFFU-provided **My NinjaTrader** connection with Account Type **Simulation**.
2. Start the MFFU-enabled ICARUS engine on the same Windows computer, then open its local panel at `http://127.0.0.1:8791` (the default port). The local bridge only accepts a loopback ICARUS URL; do not pair through a hosted dashboard.
3. In ICARUS, open Prop firm account connections, choose My Funded Futures, select the owner's exact program, stage, size and risk variant, enter the exact NinjaTrader account name, attest that the user owns the account and is using their own device, then create a one-time pairing code.
4. From a PowerShell prompt on the account owner's computer, run `Install-IcarusMffuBridge.ps1` with the ICARUS loopback URL, pairing code and exact NinjaTrader account name. It installs the AddOn under `Documents\NinjaTrader 8\bin\Custom\AddOns`, keeps pairing settings under `bin\Custom`, and verifies the installed source hash. If a root-level legacy AddOn exists, the installer moves it to a hash-verified `.bak` file outside the NinjaScript compile path. It never handles MFFU credentials.
5. Run the read-only preflight with the source hash: `$sourceHash = (Get-FileHash -LiteralPath '.\IcarusMffuBridge.cs' -Algorithm SHA256).Hash; .\Test-IcarusMffuPrerequisites.ps1 -ExpectedSourceSha256 $sourceHash`. Confirm the JSON reports an exact source match, no legacy source conflict, and the expected installed SDK assemblies. This preflight does not prove compilation.
6. In NinjaTrader Desktop, open the NinjaScript Editor and compile the AddOn. Restart NinjaTrader if needed. Confirm ICARUS reports `CONNECTED_SIMULATED` and fresh account telemetry.

The AddOn reads NinjaTrader's connection mode and accepts only `Mode.Simulation`. A Live or unknown mode is reported as unqualified and rejected by the bridge. This confirms the platform mode; it does not prove that the selected connection or account was issued by MFFU, which remains owner-attested.

The source uses NinjaTrader's documented [`Account.CreateOrder`](https://static.ninjatrader.com/support/helpGuides/nt8/createorder.htm), [`Submit`](https://static.ninjatrader.com/support/helpGuides/nt8/submit.htm), [`Cancel`](https://static.ninjatrader.com/support/helpGuides/nt8/cancel.htm), [`Change`](https://static.ninjatrader.com/support/helpGuides/nt8/change.htm), and [`Flatten`](https://static.ninjatrader.com/support/helpGuides/nt8/flatten.htm) methods. NinjaTrader's [`Order` reference](https://static.ninjatrader.com/support/helpGuides/nt8/order.htm) documents `QuantityChanged`, `LimitPriceChanged`, and `StopPriceChanged`. Source-level API alignment does not establish compilation against the owner's installed SDK or account qualification.

Example:

```powershell
.\Install-IcarusMffuBridge.ps1 `
  -ServerUrl 'http://127.0.0.1:8791' `
  -PairingCode '<one-time code from ICARUS>' `
  -AccountName 'Sim101'
```

The default ICARUS port is 8791. If you start the server with a custom `--port`, use that exact port in the panel, the AddOn configuration, and `-ServerUrl`. Pairing codes expire after five minutes and are consumed once. If one expires or ICARUS restarts, generate a new code in ICARUS and run the installer again.

## Current execution blockers

- The panel can display public source-based MLL, daily-loss, contract, Tier 1 news and temporary instrument restrictions for supported current plans. These are explicitly a preview; they are not applied to live intents because a qualified order route does not exist.
- No live MFFU release calendar or automated flatten route is integrated. New proposals remain blocked until the two-minute all-news flatten window and plan/stage-specific Tier 1 restrictions are enforced.
- The AddOn subscribes to `OrderUpdate` and `ExecutionUpdate` on the configured account and forwards events through an in-memory FIFO capped at 512 records. Execution callbacks preserve NinjaTrader's Add, Update, Correction, or Remove operation. The server stores minimized proposal records and normalized order/execution facts durably in an account-session-scoped journal, in addition to hash-only payload receipts. The server's display window keeps at most 256 readback records. The UTC timestamp is AddOn observation time, not broker/exchange time. Network errors retry with the same event ID; overflow or an account-selection change stops the AddOn. After restart, normalized journal facts remain readable, but ICARUS does not establish that they form complete broker history or a reconciled strategy ledger.
- The AddOn source compiles against locally installed NinjaTrader 8.1.9.2 assemblies, but it has not been loaded or exercised inside NinjaTrader on the account owner's device. Compiler success is not platform-load or account-Simulation evidence. The server keeps command issuance blocked because account-specific MFFU rules, the required news-release flatten window, current per-contract margin/capacity, and reconciliation of broker executions to the ICARUS strategy ledger are unverified.
- The journal durably records proposal and normalized broker facts, but there is no qualified command producer or authoritative link from NinjaTrader command/name tags to the ICARUS strategy-intent ledger. The current AddOn's 256-command-ID cache is memory-only, and NinjaTrader documents `OrderId` as broker-issued and changeable; neither provides restart-safe order-to-intent reconciliation. No command producer exists in this branch.
- The AddOn subscribes to `OrderUpdate` and `ExecutionUpdate` on the configured account and forwards events through an in-memory FIFO capped at 512 records. Execution callbacks preserve NinjaTrader's Add, Update, or Remove operation. The server displays at most 256 current readback records and commits bounded private SQLite receipts before acknowledgment. UTC timestamps are AddOn observation time, not exchange time. Network errors retry with the same event ID; overflow or account-selection change stops the AddOn. Durable receipts prevent duplicate acknowledgment after restart; the AddOn queue, connection freshness and current observation window are not restored. The incomplete window is never treated as complete fill reconciliation.
- Both durable stores are readback-only; no qualified order route or authoritative strategy reconciliation is established.
- The exact MFFU account agreement, account stage, selected add-ons and current rules must be checked against the connected account.
- Account identity is owner-attested; ICARUS does not receive firm-side proof of identity.
- Per-contract margin and asset eligibility are not verified from the account snapshot.
- ICARUS does not yet apply the MFFU news window and conduct rules to every new order. MFFU requires no open orders or positions from two minutes before through two minutes after releases; Tier 1 restrictions also depend on plan and stage.
- The AddOn has not been compiled against the account owner's installed NinjaTrader SDK or tested against an MFFU account.

## MFFU account-owner requirements

MFFU requires the account owner alone to trade the account and prohibits using a device shared with another trader. Each account holder must use their own device and independently operate ICARUS; do not share the account login or copy another trader. MFFU also prohibits collaboration to execute identical or opposite strategies across unconnected accounts. Automated strategies must be tailored to the owner's settings and must not exploit simulated fills; high-frequency trading and hedging are prohibited.

Sources: [MFFU account-owner and shared-device rule](https://help.myfundedfutures.com/en/articles/8230018-can-someone-else-trade-my-account), [automated trading and conduct rules](https://help.myfundedfutures.com/en/articles/8444599-fair-play-and-prohibited-trading-practices), [news trading policy](https://help.myfundedfutures.com/en/articles/8230009-news-trading-policy).

Do not infer that telemetry connectivity means trading is authorized. New MFFU intents and broker arming remain blocked until those items are qualified.


## SDK and account-owner qualification evidence (read-only)

Before any account connection, obtain NinjaTrader Desktop through the official
provider on the account owner's authorized Windows device. The actual editor
compiles the whole NinjaScript library; generic C# parsing and mocked assemblies
are not qualification. Official reference: https://static.ninjatrader.com/support/helpGuides/nt8/compiling.htm .
Use a separate authorized Simulation environment and preserve existing installed
NinjaScripts. No live account is needed for compilation.

From the extracted, exact reviewed source checkout, compare its AddOn hash to
the installed copy without reading credentials or changing files:

```powershell
$hash = (Get-FileHash -LiteralPath '.\IcarusMffuBridge.cs' -Algorithm SHA256).Hash
.\Test-IcarusMffuPrerequisites.ps1 -ExpectedSourceSha256 $hash
```

Run from this integration directory. The JSON contains candidate assembly
presence, file/managed versions, hashes, and the installed source hash match.
It excludes local absolute paths, account names, credentials, and pairing
codes. Matching metadata is not cryptographic provider provenance and cannot
establish successful compilation. Exit 2 identifies missing/invalid candidates
or mismatched expected source. The script always reports compilation,
owner Simulation and execution authority as unverified.

Record the exact Git commit, NinjaTrader version, preflight JSON and actual
editor compile outcome (redact account/device identity and any secrets).
Only after a genuine compile succeeds should the account owner perform a
separate Simulation readback check: verify fresh identity/position/order
observations, disconnect and stale clearing, re-pair, restart, callback
replay, receipt integrity, and unchanged empty commands. Use permitted
owner-controlled simulation activity, not a live-funded account. Do not
upload private receipts or account data to GitHub. Account agreement, margin,
news and product eligibility evidence remain independently required.
