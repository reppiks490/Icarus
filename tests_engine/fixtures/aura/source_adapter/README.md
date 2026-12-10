# Invented Engine retained-source fixtures

All values and receipt/run/commit identities in this directory are invented. No vendor responses or market observations are included. Ticker strings identify six synthetic cross-sectional cases; they do not change that scope.

Each `positive`, `null`, and `degenerate` directory contains a separately frozen four-group plan, independent fixture admission binding, earlier Engine-shaped EOD feature snapshots, later Engine-shaped IEX outcome snapshots, and original gzip files at `cache/gNN/tiingo/iex/SYMBOL.json.gz`. A group owns its outcome snapshot, so its one-hour outcome is received before the next group decision. Groups are 3,900 seconds apart with a 300-second embargo; fractional source completion and persistence bounds are rounded upward only after exact rational parsing.

`expected.json` is the independent endpoint oracle. The copied feature is the one-based symbol position in the frozen universe. A selected first open is 64, and selected last close is 64+n, producing the exact binary64 target n/64. The positive profile uses n=1..6, the negative control reverses n=6..1, and the degenerate profile uses n=2 throughout. The unselected boundary bar has open 256 and close 512, making a wrong interval convention detectable.

`fixture_source_bundle` implements the reviewed finite protocol for 4–16 groups and either explicit interval convention. It returns source bytes and a reviewable admission proposal without writing or installing a registry. The checked fixtures use four groups and interval-start semantics. Gzip members use deterministic stored DEFLATE blocks so compressed identities do not depend on zlib compression heuristics or host OS.

Export consumes these original source bytes through the same strict parser as retained-source inspection. It emits a six-field native dataset plus separately consumed provenance. Dataset/provenance byte identities are calculated at export, so no circular or stale producer-code hash is embedded here. Historical December artifacts cannot be admitted by changing `data_kind`, a source ownership declaration, or a producer approval flag.
