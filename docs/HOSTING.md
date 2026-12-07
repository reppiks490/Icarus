# ICARUS hosting — Render static release portal

Owner directive 2026-12-04: retire Vercel and replace its public access surface.

The canonical public access portal is https://icarus-access-portal.onrender.com.
Render service srv-dc9dn0jrjlhs73c1ptgg serves only portal/ from the isolated
branch chatgpt/provider-neutral-portal-20261204. Automatic deploy and pull
request previews are disabled. Release 2026-12-04.1 is live from commit
7bc18f1a153014044a9d5a5f756bba1476f67ba6; deployment
dep-dc9dn0rrjlhs73c1pu8g. The root, release.json and healthz.json returned
HTTP 200 from the owner PC. No server-side relay, credentials, runtime data,
or trade execution is hosted here.

## Release policy

Only manually deploy reviewed portal changes; do not attach main or other
high-frequency engineering branches to automatic deployment. Build command
checks that portal/index.html, portal/release.json and portal/healthz.json
exist; publish path is portal. Verify each public route and release identity.
Static hosting still has provider quotas; check current Render usage and
pricing before enabling anything billed. The migration provisions no paid
web service or continuous runtime. Do not use hosting as compute offload.

## Private runtime

Keep the engine loopback-only and access it through the existing authorized
mobile gateway/private network; follow docs/PHONE_ACCESS.md. At migration
the engine health was HTTP 200 warm=true and gateway private HTTPS health
was HTTP 200 upstream_ok=true, execution_mutations=false. The legacy browser
relay returned 502 and is not a working dashboard route. No restart, broker
arming, credential transfer, or new public tunnel was performed. The portal
does not claim live telemetry or a paired phone.

## Retired provider

Vercel auto previews and build steps disabled; project paused after Render
live HTTP verification. Vercel project deletion requires explicit dashboard
confirmation by its owner. Preserve historical Vercel source and tests for
audit only; vercel.json disables Git deployments. Do not reactivate Vercel
or merge old Vercel-only PRs. The public portal contains no private hostnames
or credentials.
