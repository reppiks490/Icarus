"""Offline demonstration command; never reaches external/runtime services."""
from __future__ import annotations

import argparse
import json
from .challenge import run_challenge, verify_receipt, verify_receipt_file, write_receipt


def main() -> None:
    parser = argparse.ArgumentParser(description="ICARUS Synthesis synthetic-only instrument demo")
    parser.add_argument("--source-ref", default="unverified-local")
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--cutoff", type=int, default=10)
    parser.add_argument("--output", help="Optional new JSON receipt path (write-once)")
    parser.add_argument("--verify", help="Revalidate an existing bounded synthetic receipt")
    args = parser.parse_args()
    if args.verify:
        if not verify_receipt_file(args.verify):
            parser.error("receipt verification failed")
        print(json.dumps({"status": "VERIFIED_SYNTHETIC_ONLY", "path": args.verify},
                         sort_keys=True))
        return
    receipt = run_challenge(seed=args.seed, cutoff=args.cutoff, source_ref=args.source_ref)
    if not verify_receipt(receipt):
        parser.error("internal receipt verification failed")
    if args.output:
        write_receipt(args.output, receipt)
    print(json.dumps({
        "receipt_id": receipt["receipt_id"],
        "selected_probes": receipt["selected"]["probes"],
        "remaining_registered_models": len(receipt["posterior"]["candidates"]),
        "synthetic_only": True,
        "output": args.output,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
