# ICARUS MFFU / NinjaTrader connection

This companion provides account telemetry and order/execution event readback plus a source-derived public-rule preview for the exact selected MFFU program, stage, size and variant. The AddOn contains a NinjaTrader Simulation-only command executor for submit, cancel, and change. Instrument-wide flatten remains blocked because NinjaTrader exposes no operation-specific identifier or atomic broker baseline to verify its effect. A disabled producer translates strategy entries into exact contract candidates and preserves their original terms for restart reconciliation. The default local bridge returns no commands and keeps `execution_authorized=false`; a compile-time disabled gate also prevents dispatch. Account qualification and command issuance remain inactive.

## Build the two source files together

Keep `IcarusMffuBridge.cs`, `MffuLifecycleSpool.cs` and `IcarusMffuBridge.csproj` from the same reviewed revision in one folder. Open the project in Visual Studio with .NET Framework 4.8 targeting support, or use a Visual Studio developer shell on Windows:

```powershell
msbuild .\IcarusMffuBridge.csproj /t:Rebuild /p:Configuration=Release "/p:NinjaTraderBin=C:\Program Files\NinjaTrader 8\bin"
```

The project includes exactly the bridge and its spool helper. It references the local NinjaTrader Core and Gui assemblies and writes `bin\Release\IcarusMffuBridge.dll`. It has no deployment or launch step. Record the two source hashes, SDK version and hashes, build result, and output DLL hash separately. A successful build establishes compatibility with those references. It cannot identify which assembly the running platform loaded.

NinjaTrader documents the [Visual Studio AddOn workflow](https://ninjatrader.com/support/helpGuides/nt8/addon_development_overview.htm) and a separate NinjaScript import workflow. Use one deployment method per installation to avoid loading duplicate classes. This project and the source archive are for building and inspection. Only a NinjaTrader export is an import package. The source staging installer below targets the source workflow.

## Owner setup

1. The MFFU account owner signs into NinjaTrader Desktop with their MFFU credentials and selects the MFFU-provided **My NinjaTrader** connection with Account Type **Simulation**.
2. Start the MFFU-enabled ICARUS engine on the same Windows computer, then open its local panel at `http://127.0.0.1:8791` (the default port). The local bridge only accepts a loopback ICARUS URL; do not pair through a hosted dashboard.
3. In ICARUS, open Prop firm account connections, choose My Funded Futures, select the owner's exact program, stage, size and risk variant, enter the exact NinjaTrader account name, attest that the user owns the account and is using their own device, then create a one-time pairing code.
4. For a NinjaTrader-generated source export, use Control Center **Tools → Import → NinjaScript Add-On**. The installer can stage source files and pairing settings. Confirm both imported scripts are visible in NinjaScript Explorer before compiling.
5. Run the read-only preflight from the verified release folder, separate from the installed copy. Compare the two input hashes with the release manifest first. Supplying either hash requires both. Confirm `source_set_matches_expected` is true, no legacy source conflict exists, and the expected SDK assemblies are present.

   ```powershell
   $sourceHash = (Get-FileHash -LiteralPath '.\IcarusMffuBridge.cs' -Algorithm SHA256).Hash
   $spoolHash = (Get-FileHash -LiteralPath '.\MffuLifecycleSpool.cs' -Algorithm SHA256).Hash
   .\Test-IcarusMffuPrerequisites.ps1 -ExpectedSourceSha256 $sourceHash -ExpectedSpoolSha256 $spoolHash
   ```

   Without either hash this is an SDK inventory only. The source comparison is specific to source staging. A DLL deployment requires separate build and loaded-module evidence.
6. In NinjaTrader Desktop, open the NinjaScript Editor and compile the imported AddOn. An external .NET SDK compile is compatibility evidence only; it is separate from NinjaScript Editor compilation, AddOn import, loading, and account-session verification. Confirm ICARUS reports `CONNECTED_SIMULATED` and fresh account telemetry only after those separate checks succeed.

The current source qualification archive is not the complete offline buddy installer or a NinjaTrader-generated Add-On export. In the locally observed NinjaTrader project, the project file references a root-level `IcarusMffuBridge.cs` that is absent and omits the `AddOns` helper include; that local project mapping remains unresolved. Do not treat a source hash match, file copy, or standalone SDK compile as proof of NinjaScript Editor compilation or AddOn loading.

In the owner-machine read-only snapshot at 2026-12-12 05:24 UTC, `NinjaTrader.Custom.csproj` had SHA-256 `9DF4F67E7F0C87D47E6AB86CE9E75701D403FFFE5307147A3282E4998402AF0D` and included the absent root-level `IcarusMffuBridge.cs` at line 394. The installed `AddOns\IcarusMffuBridge.cs` was the older SHA-256 `4703A8E74FD21B537CDBA387EF30AFDAF2AFB702E04DA2D2AAAA32599A8D5C91`; `AddOns\MffuLifecycleSpool.cs` was absent. This snapshot is time-bound and does not establish what NinjaTrader currently has loaded.

The AddOn reads NinjaTrader's connection mode and accepts only `Mode.Simulation`. A Live or unknown mode is reported as unqualified and rejected by the bridge. This confirms the platform mode; it does not prove that the selected connection or account was issued by MFFU, which remains owner-attested.

The source uses NinjaTrader's documented [`Account.CreateOrder`](https://static.ninjatrader.com/support/helpGuides/nt8/createorder.htm), [`Submit`](https://static.ninjatrader.com/support/helpGuides/nt8/submit.htm), [`Cancel`](https://static.ninjatrader.com/support/helpGuides/nt8/cancel.htm), and [`Change`](https://static.ninjatrader.com/support/helpGuides/nt8/change.htm) methods. NinjaTrader's [`Order` reference](https://static.ninjatrader.com/support/helpGuides/nt8/order.htm) documents `QuantityChanged`, `LimitPriceChanged`, and `StopPriceChanged`. Instrument-wide flatten is rejected before invocation; the exposed account state cannot bind the result to that call. Source-level API alignment does not establish compilation against the owner's installed SDK or account qualification.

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
- The AddOn subscribes to `OrderUpdate` and `ExecutionUpdate` on the configured account and durably appends exact event JSON to a local FIFO capped at 512 events and 8 MiB. Only one AddOn instance may own the local spool at a time. It acquires an exclusive owner lease before sending the pairing exchange, so a duplicate instance stops before it can supersede the active bridge token. If the worker is still completing a request during termination, the lease stays held until the worker exits. The spool is under the current Windows user's LocalAppData, protected by a current-user-only ACL, and bound to the loopback endpoint plus an opaque server-issued account/profile digest. It does not persist the bridge bearer token or pairing code. Callback handlers synchronously append and call `Flush(true)` before returning, which closes the in-memory crash window but adds filesystem latency on NinjaTrader callback threads; latency has not been measured on the owner's machine. Each new event reserves bounded space for its durable acknowledgment. A pre-upgrade pending spool that lacks enough acknowledgment space is preserved and blocks replay before any lifecycle-event HTTP send; owner recovery is required, and the AddOn never truncates or silently resets its unacknowledged facts. On full storage, ACL/write failure, checksum corruption, or binding mismatch, the AddOn stops readback and preserves pending facts without eviction. Only an incomplete final record can be truncated; a complete corrupt record blocks recovery. The worker retries FIFO events with their original IDs and acknowledges only a durable server accepted/duplicate response with the exact event ID and `execution_authorized=false`. If the server accepted an event but the local acknowledgment was not persisted, the identical event is retried and deduplicated. A new pair for another endpoint or account/profile does not replay the old spool; it remains preserved and blocks that spool path until owner review. Execution callbacks preserve NinjaTrader's Add, Update, Correction, or Remove operation. The server stores minimized proposal records and normalized order/execution facts durably in an account-session-scoped journal, in addition to hash-only payload receipts. Its display window keeps at most 256 readback records; after restart, status exposes at most the latest 64 normalized journal facts as historical observations. The UTC timestamp is AddOn observation time, not broker/exchange time. ICARUS does not establish complete broker history, current exposure from those facts, or reconciliation to its strategy ledger.
- This candidate AddOn has not been compiled in the owner's Native NinjaScript Editor and has not been loaded against an owner-operated Simulation account. The standalone helper test harness exercises spool persistence only; it does not compile or qualify the complete AddOn. The server keeps command issuance blocked because actual MFFU account rules, news controls, current margin/capacity, and authoritative strategy-ledger reconciliation remain unverified.
- The producer persists normalized original intents and deterministic command IDs, and the strategy observer can translate entries only through an explicit matching futures-root/expiry map. Production defaults supply no admission provider, so candidates remain blocked. Submit readback can recover original intents after restart; this does not commit fills to the strategy ledger. Other strategy methods require their broker-target adapters. The server never bulk-claims unrelated commands; selected-ID journal claims cross the durable no-replay boundary before returning a command.
- The AddOn emits separate `icarus.mffu-command-result/1` receipts for submit/cancel/change, with operation IDs, available pre-call targets and timestamps. `CALL_RETURNED` means only that the local API returned. A separate `icarus.mffu-operation-observation/1` may record later exact-target cancel/change state; it is historical state readback, not causal proof or command completion. Original order tags remain intact. Instrument-wide flatten is rejected before the native API because there is no operation-specific identifier or atomic account baseline to prove its result. Durable receipt or observation storage does not prove a fill or flat account; those require authoritative broker observations and a reconciled account baseline.
- Both durable stores provide audit/readback evidence; candidate persistence does not establish a qualified order route or authoritative strategy reconciliation.
- The exact MFFU account agreement, account stage, selected add-ons and current rules must be checked against the connected account.
- Account identity is owner-attested; ICARUS does not receive firm-side proof of identity.
- Per-contract margin and asset eligibility are not verified from the account snapshot.
- ICARUS does not yet apply the MFFU news window and conduct rules to every new order. MFFU requires no open orders or positions from two minutes before through two minutes after releases; Tier 1 restrictions also depend on plan and stage.
- The account owner has not purchased an MFFU account for this qualification run, so MFFU connection and order-lifecycle proof remain outstanding.

## MFFU account-owner requirements

MFFU requires the account owner alone to trade the account and prohibits using a device shared with another trader. Each account holder must use their own device and independently operate ICARUS; do not share the account login or copy another trader. MFFU also prohibits collaboration to execute identical or opposite strategies across unconnected accounts. Automated strategies must be tailored to the owner's settings and must not exploit simulated fills; high-frequency trading and hedging are prohibited.

Sources: [MFFU account-owner and shared-device rule](https://help.myfundedfutures.com/en/articles/8230018-can-someone-else-trade-my-account), [automated trading and conduct rules](https://help.myfundedfutures.com/en/articles/8444599-fair-play-and-prohibited-trading-practices), [news trading policy](https://help.myfundedfutures.com/en/articles/8230009-news-trading-policy).

Do not infer that telemetry connectivity means trading is authorized. New MFFU intents and broker arming remain blocked until those items are qualified.

## Synthetic spool tests

Run the NinjaTrader-independent Windows spool tests with PowerShell:

```powershell
.\tests\MffuLifecycleSpool.Tests\Invoke-MffuLifecycleSpoolTests.ps1
```

These tests compile and exercise the spool helper through PowerShell `Add-Type`. They cover restart replay, structurally parsed exact-ID acknowledgment, duplicate-after-server-accept recovery, acknowledged-prefix compaction, torn-tail recovery, corruption, binding mismatch, ACK capacity reservation and legacy-spool fail-closed recovery, file ACL verification, capacity and write failure. Passing them does not compile `IcarusMffuBridge.cs` against NinjaTrader or qualify the account route.


## SDK and account-owner qualification evidence (read-only)

Before any account connection, obtain NinjaTrader Desktop through the official
provider on the account owner's authorized Windows device. The actual editor
compiles the whole NinjaScript library; generic C# parsing and mocked assemblies
are not qualification. Official reference: https://static.ninjatrader.com/support/helpGuides/nt8/compiling.htm .
Use a separate authorized Simulation environment and preserve existing installed
NinjaScripts. No live account is needed for compilation.

From the reviewed source checkout, compare both source hashes with the
installed copies without reading credentials or changing files.

```powershell
$sourceHash = (Get-FileHash -LiteralPath '.\IcarusMffuBridge.cs' -Algorithm SHA256).Hash
$spoolHash = (Get-FileHash -LiteralPath '.\MffuLifecycleSpool.cs' -Algorithm SHA256).Hash
.\Test-IcarusMffuPrerequisites.ps1 -ExpectedSourceSha256 $sourceHash -ExpectedSpoolSha256 $spoolHash
```

Run from this integration directory. The JSON contains candidate assembly
presence, file/managed versions, hashes, and the result for each source file.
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
