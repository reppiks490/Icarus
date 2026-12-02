# ICARUS Desktop build

`ICARUS-desktop-0.1.0-win-x64.zip` is a portable Windows x64 build generated from `desktop/` on 2026-12-01.

1. Unzip it.
2. Start the ICARUS engine on the same computer (port 8791).
3. Run `ICARUS.exe`.
4. Connect with the engine address and an owner or viewer token.

The executable is unsigned, so Windows SmartScreen will warn. Verify the download with:

```text
SHA-256: 21772b4299955bdb66c4b9fd1ba6cd2fc0a686e5588c7210c8f2ad26ed2f5b60
```

This is a local desktop shell around the existing dashboard. It does not include market data, the engine, a Python runtime, broker credentials, or a trading credential. Port 8791 must stay private. See `desktop/README.md` for the security model and rebuild commands.

The phone app is not in this artifact; it is built from `mobile/` with Expo/EAS after the owner links the Expo project and supplies signing. See `mobile/README.md`.
