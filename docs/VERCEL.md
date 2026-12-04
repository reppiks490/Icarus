# Deploy ICARUS's read-only edge surface on Vercel

## Why the first build failed

The Vercel build on `main` looked for a Python ASGI entrypoint and reported:

> No FastAPI entrypoint found. Set `tool.vercel.entrypoint` in `pyproject.toml`
> or define an entrypoint in `app.py`, `index.py`, `server.py`, …

The repository's engine server is a **standard-library `ThreadingHTTPServer`**
(`icarus_engine/server.py`), not a FastAPI app. Vercel therefore had no
loadable `app` object. This branch adds one:

- `app.py` exports a FastAPI instance named `app`, which Vercel recognizes at
  the repository root.
- `requirements.txt` supplies FastAPI to the Vercel Python runtime.
- `.vercelignore` keeps the upload to the standalone edge files instead of the
  full local engine, state, journals, tests, and history. It also excludes the
  root `pyproject.toml` so Vercel's current uv installer does not prefer the
  local package manifest over the edge `requirements.txt`.
- `.python-version` pins the Vercel build to Python 3.12; FastAPI is pinned in
  `requirements.txt`.
- `vercel.json` adds security headers, no-store caching for health/API routes,
  and a `/health` redirect.

The missing entrypoint was merged in PR #518 and verified on Vercel production. The deployed app is intentionally a **read-only
edge surface**, not the local dashboard or trading engine.

Vercel builds the project's **Production Branch** (currently `main`). Until
these files are committed, pushed, and merged into that branch, the production
build shown in the dashboard will keep using the old commit and cannot find
the new entrypoint. Deploy a preview from the feature branch first; only then
merge or promote it.

## What the deployment exposes

| Route | Purpose |
|---|---|
| `GET /` | Small service landing page with safe deployment metadata |
| `GET /healthz` | Liveness, engine-configured flag, both authority flags false |
| `GET /api/health` | Alias for `/healthz` |
| `GET /health` | Local alias; Vercel redirects it to `/healthz` |
| `GET /api/deployment` | Vercel environment/region/commit/URL metadata; no secrets |
| `GET /api/engine/status` | Bearer-protected, read-only relay to `ICARUS_ENGINE_URL/status/public` |
| `GET /robots.txt` | Disallows indexing |

`/api/engine/status` is opt-in and closed by default. Preview deployments always disable the relay, even if production-style environment variables are accidentally present:

- no `ICARUS_EDGE_TOKEN` → `503` with `status: "access_not_configured"`;
- missing or wrong bearer token → `401` with `WWW-Authenticate: Bearer`;
- authenticated but no engine URL → `503` with `status: "not_configured"`.

It only ever calls the engine's public status route; there is no generic proxy
and no mutation route. The response includes engine status but projects both authority flags and device write permissions to false. Non-finite or malformed JSON is rejected. Use
a dedicated edge token and rotate it if it is shared with a monitor. Redirects
are refused so the engine bearer token cannot be replayed to a different URL.

## Local development

```bash
py -3.11 -m venv .venv
# Windows Git Bash:
. .venv/Scripts/activate
# macOS/Linux:
# . .venv/bin/activate

python -m pip install -r requirements.txt uvicorn httpx pytest
python -m uvicorn app:app --reload --host 127.0.0.1 --port 3000
```

Then open <http://127.0.0.1:3000/healthz>.

Run the isolated tests:

```bash
py -3.11 -m pytest tests_engine/test_vercel_edge.py -q
```

## Vercel project setup

1. Install and authenticate the CLI (minimum CLI `48.1.8` for current FastAPI
   support):

   ```bash
   npm install -g vercel
   vercel login
   ```

2. Link the repository. In **Project Settings → General**:
   - **Root Directory:** `.`
   - **Framework Preset:** `FastAPI` (or leave auto-detection; `app.py` is the
     recognized root entrypoint)
   - **Build Command:** leave empty for zero-config detection
   - **Output Directory:** leave empty
   - **Install Command:** leave empty so Vercel uses `requirements.txt`

   ```bash
   vercel link
   ```

3. Set environment variables. `ICARUS_EDGE_TOKEN` is required to enable the
   status relay; the engine variables are optional.

   ```bash
   # Production only. Previews never enable the engine relay.
   vercel env add ICARUS_EDGE_TOKEN production
   vercel env add ICARUS_ENGINE_URL production
   vercel env add ICARUS_ENGINE_TOKEN production
   ```

   | Variable | Scope | Meaning |
   |---|---|---|
   | `ICARUS_EDGE_TOKEN` | Secret, required for relay | At least 32 characters of high-entropy random data; callers must present it as a bearer token. Without it the route stays closed. |
   | `ICARUS_ENGINE_URL` | Production only (local development permitted) | Origin of a separately hosted engine, e.g. `https://engine.example.com`; no credentials, path, query, fragment, or trailing slash |
   | `ICARUS_ENGINE_TOKEN` | Secret, optional | Bearer token sent to the fixed `/status/public` relay request when that engine requires auth |
   | `ICARUS_EDGE_ALLOW_HTTP` | Local development only | Set to `1` only for local loopback HTTP; non-loopback plaintext and cloud loopback/non-global literal IP addresses are rejected |
   | `ICARUS_ENGINE_TIMEOUT` | Optional | Relay timeout in seconds, clamped to 1–15; default 4 |

   Vercel encrypts environment values. Never put these values in
   `NEXT_PUBLIC_*`, client code, logs, or a committed `.env`.

   `ICARUS_ENGINE_URL` cannot point at `127.0.0.1` or `localhost` on Vercel:
   loopback means the Vercel function itself, not your computer. Use a
   separately hosted engine or a secured tunnel/private network that the
   function can reach; use a separately scoped read-only credential, never the engine's admin or brokerage credential.

   Generate an edge token locally without putting it in shell history:

   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

4. Deploy a preview first:

   ```bash
   vercel deploy
   ```

   Verify `/healthz` and `/api/deployment` on the preview URL. The preview relay must return `503` (closed), even with an edge token:

   ```bash
   curl -i https://YOUR-PREVIEW.vercel.app/healthz
   curl -i https://YOUR-PREVIEW.vercel.app/api/engine/status
   ```

   Only then promote:

   ```bash
   vercel deploy --prod
   ```

5. Keep Git integration enabled:
   - every pull request gets a preview deployment;
   - merges to `main` produce production;
   - protect production further with **Deployment Protection** or Vercel
     Authentication if even the edge landing page should not be public.

## Recommended Vercel controls

- **Environment separation:** keep production and preview variables separate;
  previews should not receive the production engine token.
- **Firewall / rate limiting:** enable Vercel Firewall for `/api/*`; the relay
  is read-only but still consumes your engine's capacity.
- **Edge token rotation:** rotate `ICARUS_EDGE_TOKEN` in production and update the monitor/client that calls the protected route; do not provision the engine token in previews.
- **Observability:** use Vercel Logs and the deployment's function metrics.
  `/healthz` is deliberately cheap and suitable for an external uptime check.
- **Domains:** attach a custom domain in **Project Settings → Domains**; use
  the generated `*.vercel.app` URL for previews only.
- **Caching:** health and API responses are `no-store`; do not put engine
  snapshots behind shared caching without a revision key.
- **No cron by default:** a cron that only pings `/healthz` adds cost and does
  not keep a serverless function warm. Use an external monitor instead.
- **Rollbacks:** Vercel keeps immutable deployments; roll back from the
  Deployments page rather than rebuilding an old commit.

## Hard boundaries

Vercel Functions are stateless and do not provide a durable local filesystem or
long-lived WebSocket gateway. This deployment therefore does **not** run:

- the local dashboard's stateful `ThreadingHTTPServer`;
- broker or execution adapters;
- the SQLite-backed intelligence gateway with durable delivery;
- the local paper journals, history, or private state.

It also never sets `execution_authorized` or
`production_decision_authorized` to true. Live broker arming remains disabled.
To expose the full dashboard, keep the engine on its local/private runtime and
use a separately secured tunnel or private network; do not put the admin token
in Vercel client code.

## Troubleshooting

- **“No FastAPI entrypoint found” persists:** confirm `app.py` is at the
  repository root and the project's Root Directory is `.`. Keep the root
  `pyproject.toml` excluded in `.vercelignore`; this deployment intentionally
  uses `requirements.txt` as its only dependency source. Clear the build cache
  and redeploy.
- **`ModuleNotFoundError: fastapi`:** ensure `requirements.txt` is committed
  and the Install Command is empty; Vercel must install from it.
- **`/api/engine/status` returns `access_not_configured`:** `ICARUS_EDGE_TOKEN`
  is not set for that Vercel environment; the route is intentionally closed.
- **`/api/engine/status` returns `access_misconfigured`:** the configured token
  is shorter than 32 characters; rotate it to a high-entropy value.
- **`/api/engine/status` returns `not_configured`:** `ICARUS_ENGINE_URL` is not
  set, or it is not a bare HTTP(S) origin.
- **`engine_auth_failed`:** the engine rejected the relay's request; set
  `ICARUS_ENGINE_TOKEN` or correct the engine's authorization configuration.
- **`engine_unreachable`:** the engine is offline, the URL is wrong, or its
  firewall blocks Vercel egress. The relay has a short timeout by design.
- **Build upload is huge:** `.vercelignore` is intentionally restrictive for
  this standalone surface. If you later deploy code that imports the engine
  package, widen it deliberately and audit the private-state exclusions.
