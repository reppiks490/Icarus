# ICARUS and My Funded Futures (MFFU)

## Supported connection path

MFFU's documented NinjaTrader Desktop setup uses the MFFU dashboard login in the NinjaTrader "My NinjaTrader" connection and selects **Simulation**. The AddOn reads the connected account's [`ConnectOptions.Mode`](https://docs.ninjatrader.com/ninjascript/connectoptions) and pairs or streams telemetry only when that value is `Mode.Simulation`; a live-mode connection is never labeled simulated. Current Signature 5K/10K/20K plans are Hyperprop-only; this NinjaTrader bridge cannot connect them. The panel disables pairing for Signature Hyperprop-only accounts rather than pretending they are connected. ICARUS does not accept the MFFU username/password or an invented MFFU API key. The user enters MFFU credentials in NinjaTrader itself; the account owner must use their own device and operate their own account. MFFU prohibits shared devices and coordinating or copying identical or opposite strategies across unconnected accounts, so a friend must use a separate device and independently operate their account rather than mirror another trader's signals.

The ICARUS panel collects only the selected plan/stage/size/risk variant and the account-owner attestation. It issues a one-use pairing code. The NinjaTrader companion exchanges the code over loopback and posts the selected account's connection state, cash/net liquidation, realized and unrealized P&L, account buying power and account margin metrics when supplied by the MFFU connection, positions and working orders. Provider values may be absent; NinjaTrader-reported realized P&L is not treated as MFFU daily P&L until session reset alignment is confirmed. Account-level margin is not a per-contract margin schedule and is not used to qualify an order. NinjaTrader documents the [AccountItem values](https://static.ninjatrader.com/support/helpGuides/nt8/accountitem.htm) separately from the MFFU account rules.

## Install and pair on the account owner's computer

1. The account owner buys and activates their MFFU account using their own details.
2. Install NinjaTrader Desktop and connect using MFFU's official instructions. Select the exact MFFU "My NinjaTrader" connection and set Account Type to Simulation.
3. Start the MFFU-enabled ICARUS engine locally on that same computer and open its local connections panel (default: `http://127.0.0.1:8791`). Hosted dashboards cannot create the matching loopback pair. Select MFFU, the exact program, stage, size, variant, and check the account-owner attestation. Create a one-use pair code.
4. Copy IcarusMffuBridge.cs into NinjaTrader 8's bin\Custom\AddOns source directory (or create the AddOn through the NinjaScript Editor), then compile it inside NinjaTrader.
5. Create Documents\NinjaTrader 8\bin\Custom\IcarusMffuBridge.txt with these three lines:
   
   server_url=http://127.0.0.1:8791
   pairing_code=PASTE_ONE_TIME_CODE
   account_name=EXACT_NINJATRADER_ACCOUNT_NAME

   The default `icarus-engine run` port is `8791`. If you start the local server with a custom `--port`, use that exact port here. The connections panel origin, ICARUS server, and AddOn `server_url` must match.

6. Restart/reload the AddOn. It posts a heartbeat every second. The pairing code expires in five minutes and can be used once; after ICARUS restarts or the bridge token expires, create a new code. Delete the pairing code from the config file after the AddOn consumes it.
7. Confirm the Connections panel shows CONNECTED_SIMULATED, then use a main dashboard's prop firm status control. It will show MFFU only while the local heartbeat is fresh. It labels identity as owner-attested, since NinjaTrader's platform session does not prove the firm affiliation to ICARUS.

The AddOn subscribes to `OrderUpdate` and `ExecutionUpdate` for the exact configured account. It serializes callbacks into an in-memory FIFO capped at 512 events and posts them after the fresh account heartbeat. The local server keeps at most 256 events and deduplicates retries by event ID. A fresh account snapshot also reports the count of `Account.Executions` entries for NinjaTrader's current session; NinjaTrader documents [`Account.Executions`](https://docs.ninjatrader.com/ninjascript/executions) as current-session-only and does not expose a supported local-database method for historical executions. This count is not fill reconciliation. Execution callbacks preserve NinjaTrader's Add, Update, or Remove operation so the panel does not label every callback as a new fill. These records are readback only; their UTC timestamp is when the AddOn observed the callback, not an exchange timestamp. Transient network errors retain and retry queued events. A queue overflow, invalid lifecycle record, or account-selection change stops the AddOn; its queue is lost on restart. This feed is not reconciled into ICARUS's strategy ledger.

## Current qualification state

- Account snapshot and order/execution lifecycle readback transport: implemented, not run against an MFFU account or compiled against its installed NinjaTrader SDK. The status now reports fresh position, working-order, and current-session execution counts, the Simulation-mode check, available account telemetry fields, and the missing data for complete usage verification. It remains partial readback and does not prove complete event history or reconcile fills into the strategy ledger.
- Account owner: the account holder must pair from their own device.
- Plan rules: the catalog identifies Rapid, Rapid EOD, Builder, Pro and legacy programs plus current Signature plans. Official current rules are not complete enough to qualify any plan; each profile remains UNVERIFIED; program, date, stage, add-ons, live transition and contractual variations still require verification.
- Builder daily-loss rule: current MFFU sources conflict. The plan-specific Builder guides list soft-pause daily loss limits, while the payout overview says Builder has no daily loss limit. ICARUS now leaves the Builder daily-loss threshold unset, shows both source claims, and adds `MFFU_BUILDER_DAILY_LOSS_RULE_CONFLICT`; neither claim is used for enforcement. The exact dated account agreement or written MFFU clarification must resolve this before qualification. Sources: [Builder 50K guide](https://help.myfundedfutures.com/en/articles/14290805-builder-plan-50k-a-comprehensive-guide), [standardized evaluation rules](https://help.myfundedfutures.com/en/articles/11802636-traders-evaluation-simplified), and [payout policy overview](https://help.myfundedfutures.com/en/articles/13745661-payout-policy-overview-best-and-fastest-prop-firm-payouts).
- Rapid EOD preview variants: `Default: no Daily Loss Limit` shows no DLL. `Daily Loss Limit add-on: exact agreement required` previews the public soft-pause DLL at $500 (25K) or $1,000 (50K) for Evaluation and Sim Funded. The exact variant must match the account agreement, and this preview remains display-only. See [MFFU Rapid EOD with DLL](https://help.myfundedfutures.com/en/articles/18337038-rapid-eod-with-dll-a-detailed-look).
- Orders / arming: not available. The companion has no order method and ICARUS returns no order commands. This is deliberate while policy, margin, instrument allowlists and account-specific state are unqualified.
- Proposal session gate: new-entry preflight blocks outside the published Sunday 18:00 through Friday 16:10 America/New_York window and accounts for daylight saving time. It does not model holiday-specific sessions or account-specific closures, and an open session does not qualify an order.
- News controls: no live MFFU release calendar or automated flatten route is integrated. The proposal preflight blocks until the required all-news flatten window and stage-specific Tier 1 restrictions can be enforced; the UI's public news preview is display-only.
- Leverage presets: not applicable to futures margin and not inferred. A source-reviewed preflight catalog mirrors the current published futures product list and blocks unlisted roots plus products the firm currently restricts. This is a public-rule check only; account-specific product eligibility and per-contract margin are not verified, and the proposal observer is not an order path.
- Firm identity: NinjaTrader connection/account names are not cryptographic proof that the user selected MFFU-issued credentials. ICARUS labels this as owner-attested, not firm-verified.
- Runtime/platform verification: this repo change cannot be validated against NinjaTrader's installed SDK or the friend's account until the owner installs the AddOn and pairs a real MFFU NinjaTrader session.

## Safety behavior

Pair codes are one-time and expire after five minutes. Session tokens are in-memory only, expire after one day and are lost on ICARUS restart. The backend accepts bridge calls only from a loopback client. Stale heartbeat, disconnection, bad schema or a changed account selection clears the visible connected status and lifecycle event window. A stale event window is cleared on expiry and on recovery after a telemetry gap. Every MFFU execution flag remains false until program rules and the actual order adapter receive separate source-backed qualification.


## MFFU strategy proposal handoff (current branch)

The local portfolio attaches a non-authorizing strategy observer to existing and future asset runners. It receives proposals only from live strategy-bar evaluation; warm-up and replay proposals remain excluded. The bridge accepts a proposal only while a fresh, paired NinjaTrader Simulation session exists, deduplicates proposal IDs, and keeps a bounded 64-item in-memory window. The account panel receives a sanitized latest-proposal summary; raw strategy arguments are not exposed in the status response.

This observer does not suppress or replace the paper emulator. It does not create an order command, send an order, or reconcile a NinjaTrader fill into ICARUS's strategy ledger. The command endpoint still returns no commands, `order_route` remains `NOT_IMPLEMENTED`, and `execution_authorized` remains false. If any broker orders were later sent without a broker-authoritative fill adapter and a non-paper execution mode, ICARUS's strategy state could diverge from the account. Treat this branch as connected readback plus blocked strategy proposals, not trade-ready execution.

The NinjaTrader AddOn now retains its in-memory bridge token through transient network errors and retries with the current session. An HTTP 401 stops the AddOn and requires a newly issued one-use pairing code. Pairing still expires after five minutes; the server token expires after one day.

## Chat-history and evidence reliability

Treat previous MFFU chat messages, summaries, and continuation claims as leads to verify, not proof that work was implemented or fully captured. A chat may have been continued with hallucinated or incomplete context, and context compaction may have omitted requirements, design decisions, and unfinished work. When the original project chat is available, read it directly and record which portions were actually reviewed; do not describe a partially reviewed transcript as complete.

For each MFFU requirement, distinguish what was requested in chat, what exists in the current branch, what passed automated checks, what was observed on the account owner's device, and what remains blocked. Verify code claims against the exact GitHub head, tests against their run, and account/platform claims against a fresh owner-operated NinjaTrader Simulation receipt. A coordination note or chat summary alone is not verification.

The full cross-chat forensic review of every ICARUS subsystem and the later phone/computer application synthesis are deferred until the MFFU work is complete. At that point, inventory all substantial ICARUS build chats, compare their source-backed plans and claimed work against current repositories and runtime evidence, recover plans lost to compaction, and track omissions before designing the wider application.
