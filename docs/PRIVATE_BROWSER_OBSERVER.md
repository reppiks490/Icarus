# Private browser observer

The mobile gateway provides a lightweight same-origin observation page at
`/observe` on its existing private HTTPS hostname. This is an optional
alternative to the native mobile client, not a public cloud relay, complete
desktop dashboard, or live-execution interface.

The HTML/CSS/JS routes contain no embedded private data or credentials.
Pair explicitly with the existing gateway pairing secret. The browser uses
the existing short-lived device session and refresh contract; credentials
stay in tab memory and are never stored in browser storage or URL parameters.
Disconnect & revoke removes the registration. Reload or tab close loses the
in-memory credentials; use the existing gateway device manager to revoke any
abandoned registration. The device store retains its existing 64-active-device
limit. Do not pair repeatedly as a substitute for a durable native session.

The browser requests only cached snapshots every ten seconds while visible,
clears unavailable/stale data, and displays observed asset warmup and audit
status. Browser-issued sessions are server-restricted to cached snapshots,
events, refresh and revocation; live upstream reads, backtests and notification
mutations are denied. Existing native devices retain their current scope.
The pairing secret is shared with native pairing and is not itself a scoped
credential; do not distribute it to parties who should have observer-only
permissions.

Deploy the reviewed gateway release only through its existing authorized
private startup mechanism, preserving signing key, device store, secret
configuration, loopback binding and engine credentials. Put the gateway
behind the existing private HTTPS transport. Never expose the engine directly,
put private gateway URLs in the public Render portal, or transfer credentials
to Render. Physical device reachability and pairing must be verified after
deployment. Do not claim this is live until the actual private route and
authorized snapshots have been tested.

The browser observer is independent of Vercel and Render.
