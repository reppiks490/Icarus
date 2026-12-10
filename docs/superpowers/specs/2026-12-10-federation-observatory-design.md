# Federation Observatory Design

## Objective

Add a read-only dashboard view that exposes four different kinds of federation evidence without combining them into a readiness score:

1. the running engine's /healthz response;
2. the authenticated Main subsystem snapshot;
3. the locally persisted repository and CI audit record;
4. the repository-source structural index boundary.

The view makes each source, observation time, and limitation explicit. It does not claim that a responding engine, a captured subsystem snapshot, a green audit record, or a structural index proves the whole federation is healthy.

## Current evidence sources

### Local runtime

GET /healthz returns the engine's ok, warm, and configured asset list. The card reports these fields as process evidence. Warm describes the configured local runners only.

### Main subsystem snapshot

GET /api/subsystem-connections returns an authenticated Main snapshot. Preserve the endpoint's state, observation timestamp, capture age, source revision, assets, and warnings. A reported capture age above five minutes is shown as stale. This plane is shown only in the Main workspace; command-center dashboards must not label their local workspace snapshot as Main federation evidence.

### Repository and CI audit

GET /api/system/audit returns the persisted local repository diagnostic. Display the audit status, repository, Main SHA, Linux and Windows fields, current-head failure count, check count, storage source, and recorded timestamp where supplied. The record is not live GitHub state. If its storage source is bundled-default, call that fallback out directly. A record timestamp older than five minutes is shown as stale.

### Structural index boundary

icarus_engine/federation_index.py compiles a structural projection from repository source. The current engine does not expose a live whole-mesh index endpoint, so the dashboard must show this plane as not observed and identify it as structural-only. Do not fetch an invented route or claim that the browser's bundled source matches the running server.

## Presentation and observation rules

- Use a dedicated Federation tab and a responsive observatory layout.
- Keep the four evidence planes separate. Do not compute a combined green or ready score.
- Preserve raw endpoint values where shown and escape endpoint-controlled text before rendering.
- Distinguish the time the browser received a response from the source's own reported timestamp.
- Mark a browser sample older than five minutes stale. Also mark Main capture age and audit recorded_at older than five minutes stale. This is a display threshold, not a provider service-level objective.
- Missing data remains unknown; request errors remain unavailable.
- Refresh automatically every 30 seconds and provide a manual refresh control.
- Dispose the timer and abort outstanding reads when leaving the view.
- Show the Federation tab only in Main. A direct hash selection from a CC workspace explains that the evidence view is available from Main.

## Constraints

- Read-only GET requests only.
- No server route, authentication, runtime, provider, broker, or execution-authority changes.
- No engine restart or deployment is part of this UI change.
- No whole-federation health claim is made.

## Acceptance

- A reader can identify the source and reported timestamp for every live evidence plane.
- A structural-only card explicitly says its runtime value is not observed.
- Stale, unavailable, and unknown states remain distinct.
- Endpoint data is escaped.
- UI checks confirm that only /healthz, /api/subsystem-connections, and /api/system/audit are read.
- CC workspaces cannot label their own subsystem snapshot as Main federation evidence.
