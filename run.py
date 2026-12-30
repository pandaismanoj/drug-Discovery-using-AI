#!/usr/bin/env python3
"""Drug-discovery agent CLI."""
from __future__ import annotations

import argparse
import json
import sys

from agent import LLMClient, LLMError, Orchestrator, Store, __version__


def print_report(report: dict) -> None:
    print(f"run {report['run_id']} | target {report['target'] or '-'}")
    info = report.get("target_info") or {}
    if info.get("status") == "ok":
        for target in info.get("targets", []):
            print(f"  target: {target['chembl_id']}  {target['name']}  ({target['type']}) "
                  f"uniprot={','.join(target['uniprot']) or '-'}")
    elif info:
        print(f"  target lookup: {info.get('status')} {info.get('error', '')}")
    for molecule in report["molecules"]:
        if molecule["status"] == "invalid":
            print(f"- INVALID  {molecule['smiles']!r}: {molecule.get('error')}")
            continue
        d = molecule["descriptors"]
        admet = molecule["admet"]
        print(
            f"- {molecule['status'].upper():9s} {molecule['smiles']}\n"
            f"    MW {d['mw']}  logP {d['logp']}  TPSA {d['tpsa']}  HBD {d['hbd']}  HBA {d['hba']}  rotB {d['rotb']}\n"
            f"    QED {d['qed']}  SA {d['sa']}  PAINS {d['pains'] or 'none'}\n"
            f"    logS(ESOL) {admet.get('logS_esol')}  hERG {admet.get('herg_risk')}"
            f"  Lipinski violations {admet.get('lipinski_violations')}"
        )
        if molecule["failed_gates"]:
            print(f"    failed gates: {'; '.join(molecule['failed_gates'])}")
    summary = report["summary"]
    print(f"summary: {summary['candidates']} candidates, {summary['rejected']} rejected, "
          f"{summary['invalid']} invalid of {summary['total']}")
    if report.get("critique", {}).get("requires_human_signoff"):
        print("critique: results require human sign-off")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI drug-discovery agent CLI")
    parser.add_argument("--version", action="version", version=f"drug-discovery-agent {__version__}")
    parser.add_argument("--state", default="runs/agent_state.sqlite")
    sub = parser.add_subparsers(dest="command", required=True)

    screen = sub.add_parser("screen")
    screen.add_argument("--smiles", action="append", default=[])
    screen.add_argument("--file")
    screen.add_argument("--target")
    screen.add_argument("--json", action="store_true")

    ask = sub.add_parser("ask")
    ask.add_argument("task")
    sub.add_parser("report")
    sub.add_parser("eval")

    args = parser.parse_args(argv)
    store = Store(args.state)
    if args.command == "screen":
        smiles = list(args.smiles)
        if args.file:
            with open(args.file) as fh:
                smiles += [line.strip() for line in fh if line.strip() and not line.startswith("#")]
        if not smiles:
            parser.error("give --smiles or --file")
        report = Orchestrator(store=store).screen(smiles, target=args.target)
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print_report(report)
        return 0
    if args.command == "ask":
        try:
            result = Orchestrator(store=store, llm=LLMClient()).run(args.task)
        except LLMError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        print(result.get("final") or json.dumps(result, indent=2))
        return 0
    if args.command == "report":
        rows = store.list_molecules()
        if not rows:
            print("no molecules in state yet")
        for row in rows:
            print(f"{row['id']:>4}  {row['status']:9s}  {row['smiles']}  "
                  f"(score {row['score']}, {row['created_at']})")
        return 0
    if args.command == "eval":
        from eval.run_eval import main as eval_main
        return eval_main(args.state)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
