"""Deterministic gates between pipeline stages."""
from __future__ import annotations

GATES = [
    ("mw", lambda p: p["mw"] <= 500, "MW <= 500"),
    ("logp", lambda p: p["logp"] <= 5, "logP <= 5"),
    ("tpsa", lambda p: p["tpsa"] <= 140, "TPSA <= 140"),
    ("hbd", lambda p: p["hbd"] <= 5, "HBD <= 5"),
    ("hba", lambda p: p["hba"] <= 10, "HBA <= 10"),
    ("rotb", lambda p: p["rotb"] <= 10, "rotatable bonds <= 10"),
    ("pains", lambda p: p["pains"] is None, "no PAINS alert"),
    ("sa", lambda p: p["sa"] <= 4.0, "SA score <= 4"),
]


def check_gates(props: dict) -> tuple[bool, list[str]]:
    failed = [rule for _name, predicate, rule in GATES if not predicate(props)]
    return not failed, failed
