#!/bin/sh
# Install the gate/discovery repair into a cash-flow- clone and push the branch.
#
# The gate lives in reppiks490/cash-flow-. This workspace has push credentials
# only for reppiks490/Icarus, so the branch travels as this directory and the
# owner (or a workspace with a cash-flow- credential) runs this script:
#
#   CASH_FLOW_TOKEN=... sh coordination/cash-flow-repair/apply.sh
#
# It never merges, closes or comments on a PR: it only creates a branch.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
WORK=${WORK:-/tmp/cash-flow-repair-apply}
BRANCH=${BRANCH:-codebuff/gate-discovery-repair-20261203}
REMOTE=${REMOTE:-https://github.com/reppiks490/cash-flow-.git}

if [ ! -d "$WORK/.git" ]; then
  git clone --filter=blob:none "$REMOTE" "$WORK"
fi
git -C "$WORK" fetch origin main
git -C "$WORK" checkout -q -B "$BRANCH" origin/main
cp "$HERE/integration_gate.py" "$WORK/products/revenue_recovery/integration_gate.py"
git -C "$WORK" add products/revenue_recovery/integration_gate.py
git -C "$WORK" -c user.name="Talos (Freebuff)" -c user.email="noreply@freebuff.dev" \
  commit -q -m "gate: recursive JS discovery, scoped unittest discovery, fail-closed symlinks"
echo "branch $BRANCH at $(git -C "$WORK" rev-parse HEAD)"
git -C "$WORK" push origin "$BRANCH"
