#!/usr/bin/env python3
"""Run the deterministic evaluation set."""
from __future__ import annotations

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agent import Orchestrator, Store  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def main(state_path: str | None = None) -> int:
    with open(os.path.join(HERE, "eval_set.json")) as fh:
        cases = json.load(fh)
    tmp = tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False)
    tmp.close()
    store = Store(state_path or tmp.name)
    orch = Orchestrator(store=store)
    failures = 0
    for case in cases:
        row = orch.screen([case["smiles"]])["molecules"][0]
        checks = [("status", row["status"], case["expect_status"])]
        if "expect_mw" in case and row.get("descriptors"):
            checks.append(("mw", row["descriptors"]["mw"], case["expect_mw"]))
        if "expect_pains" in case and row.get("descriptors"):
            checks.append(("pains", bool(row["descriptors"]["pains"]), case["expect_pains"]))
        bad = [(key, got, want) for key, got, want in checks if got != want]
        if bad:
            failures += 1
            print(f"FAIL {case['name']}: " +
                  ", ".join(f"{key} got {got!r} want {want!r}" for key, got, want in bad))
        else:
            print(f"ok   {case['name']}: {row['status']}")
    print(f"\n{len(cases) - failures}/{len(cases)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else None))
