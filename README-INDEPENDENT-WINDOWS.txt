ICARUS — INDEPENDENT WINDOWS FULL SOURCE EDITION
Authorized collaborator distribution, paper trading only.

This archive includes the ORIGINAL source and assets of the documented owner
paper release a21507b8b9bb46ec418a0a9b89fae448fb3eae96 plus these independent
installation files. No source clone is required. Internet is needed for Python
dependencies and market data. No private owner state, credentials, trading
journal, or new MFFU integration has been packaged.

1. Extract the entire ZIP to a permanent ordinary folder (not inside the ZIP).
2. Install 64-bit Python 3.11 with the Python launcher if not installed:
   winget install --id Python.Python.3.11 --exact --source winget
   Reopen your terminal; check py -3.11 --version.
3. Double-click Install-ICARUS.cmd. Wait for a successful installation.
4. Double-click Start-ICARUS.cmd. Keep its window open. Visit
   http://127.0.0.1:8791/ if the browser doesn't automatically open.
5. Enter YOUR locally generated owner token shown in the launcher when needed.
   It grants local configuration access, not just viewer access.
6. After market-data warmup, double-click Verify-ICARUS.cmd. It checks
   permission.can_write, NQ input schema, Main, CC1-CC4, Connections and health.
   This is a read-only check; it does not change your chosen strategy.
7. Use the dashboard's existing asset/input editor to change strategy inputs,
   per-asset overrides, available chart/timeframe/session settings, preset
   choices and paper configuration. Save/apply in the dashboard; changes remain
   on YOUR machine. Actual availability depends on the original engine's
   validation, cached bars and configuration rules. Some changes require rewarm.
8. Use the existing backtest and paper tools. Stop the launcher with Ctrl+C.
   To run all 35 registered symbols, stop first, then Start-All-35.cmd.

The first launch uses NQ,ES,YM,GC,SI,BTC with the shipped NQ-20m-ultracoded
preset. Your personal data directory is %LOCALAPPDATA%\ICARUS-Independent-Paper\state.
Your isolated dependencies are under the same installation root. Keep the
extracted source folder in place. Do not copy any other owner's state or API key.
The token and logs are private. Loopback only; no public tunnels. No broker
bridge, no live order permission, no NinjaTrader AddOn installation. This
source release may contain older broker-related code or interface references;
the independent launcher never configures or starts those integrations.

Plan for at least 8 GiB free disk and preferably 16 GB RAM (more for 35 assets).
Yahoo is the initial data source; provider freshness and coverage vary.
The application and its shipped UI are included; Python runtime and dependency
wheels are not included. Dependencies use the upstream launcher ranges, not a
fully locked offline environment. Owner-specific private input values, current
saved workspace selection, newer unmerged/local changes and separately hosted
tools are not transferred; exact current-state parity requires a separate
authorized sanitized configuration export and visual check.

The repository is proprietary; written permission from its copyright holder
is required. Retain LICENSE.md and all notices. Do not redistribute without
permission. Provider rights and broker rules are independent of software access.

If setup fails, preserve the error. If the engine isn't warm, inspect
state\logs\engine.log and don't launch another engine. Do not share the logs
or token publicly. Source was derived from the documented paper release;
this is not a verified funded-account or live trading product.
