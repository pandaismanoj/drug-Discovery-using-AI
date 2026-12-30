"""Typed tool layer for all agent capabilities."""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Callable

from rdkit import Chem, rdBase
from rdkit.Chem import Crippen, Descriptors, Lipinski, RDConfig, rdMolDescriptors
from rdkit.Chem.FilterCatalog import FilterCatalog, FilterCatalogParams

sys.path.append(os.path.join(RDConfig.RDContribDir, "SA_Score"))
import sascorer  # noqa: E402


class ToolError(Exception):
    pass


@dataclass
class Tool:
    name: str
    description: str
    args: dict
    fn: Callable[..., dict]


TOOLS: dict[str, Tool] = {}


def tool(name: str, description: str, args: dict):
    def deco(fn):
        TOOLS[name] = Tool(name, description, args, fn)
        return fn
    return deco


params = FilterCatalogParams()
params.AddCatalog(FilterCatalogParams.FilterCatalogs.PAINS)
PAINS = FilterCatalog(params)
BASIC_AMINE = Chem.MolFromSmarts("[NX3;H2,H1;!$(NC=O)]")


def _mol(smiles: str) -> Chem.Mol:
    if not isinstance(smiles, str) or not smiles.strip():
        raise ToolError("empty SMILES")
    with rdBase.BlockLogs():
        mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        raise ToolError(f"invalid SMILES: {smiles!r}")
    return mol


@tool("chem_descriptors",
      "Physicochemical descriptors for one molecule: MW, logP, TPSA, HBD/HBA, rotatable bonds, QED, SA score, PAINS.",
      {"smiles": "str"})
def chem_descriptors(smiles: str) -> dict:
    mol = _mol(smiles)
    match = PAINS.GetFirstMatch(mol)
    return {
        "status": "ok",
        "smiles": Chem.MolToSmiles(mol),
        "mw": round(Descriptors.MolWt(mol), 2),
        "logp": round(Crippen.MolLogP(mol), 2),
        "tpsa": round(rdMolDescriptors.CalcTPSA(mol), 2),
        "hbd": Lipinski.NumHDonors(mol),
        "hba": Lipinski.NumHAcceptors(mol),
        "rotb": Lipinski.NumRotatableBonds(mol),
        "heavy_atoms": mol.GetNumHeavyAtoms(),
        "qed": round(Descriptors.qed(mol), 3),
        "sa": round(sascorer.calculateScore(mol), 2),
        "pains": match.GetDescription() if match else None,
    }


@tool("admet_surrogate",
      "Cheap ADMET surrogate: ESOL solubility, hERG risk proxy, Lipinski/Veber flags.",
      {"smiles": "str"})
def admet_surrogate(smiles: str) -> dict:
    mol = _mol(smiles)
    d = chem_descriptors(smiles)
    aromatic_fraction = sum(atom.GetIsAromatic() for atom in mol.GetAtoms()) / max(1, mol.GetNumHeavyAtoms())
    log_s = 0.16 - 0.63 * d["logp"] - 0.0062 * d["mw"] + 0.066 * d["rotb"] - 0.74 * aromatic_fraction
    basic = mol.HasSubstructMatch(BASIC_AMINE)
    herg = "elevated" if d["logp"] > 3.5 and d["mw"] > 400 and basic else "low"
    lipinski_fails = sum((d["mw"] > 500, d["logp"] > 5, d["hbd"] > 5, d["hba"] > 10))
    return {
        "status": "ok",
        "smiles": d["smiles"],
        "logS_esol": round(log_s, 2),
        "solubility_ok": log_s > -5.0,
        "herg_risk": herg,
        "lipinski_violations": lipinski_fails,
        "veber_ok": d["rotb"] <= 10 and d["tpsa"] <= 140,
        "confidence": "surrogate",
    }


def _run_external(tool_name: str, env_var: str, payload: dict, hint: str) -> dict:
    cmd = os.environ.get(env_var)
    if not cmd:
        return {"status": "not_configured", "tool": tool_name, "hint": hint}
    try:
        proc = subprocess.run(shlex.split(cmd), input=json.dumps(payload), text=True,
                              capture_output=True, timeout=900)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "error", "tool": tool_name, "error": str(exc)}
    if proc.returncode != 0:
        return {"status": "error", "tool": tool_name, "stderr": proc.stderr[-500:]}
    try:
        output = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {"status": "error", "tool": tool_name, "error": "command output was not JSON"}
    if not isinstance(output, dict):
        return {"status": "error", "tool": tool_name, "error": "command output was not a JSON object"}
    return output


@tool("structure_predict",
      "Predict a protein or protein-ligand complex structure via STRUCTURE_CMD.",
      {"sequence": "str", "ligand_smiles": "str, optional"})
def structure_predict(sequence: str, ligand_smiles: str = "") -> dict:
    return _run_external("structure_predict", "STRUCTURE_CMD",
                         {"sequence": sequence, "ligand_smiles": ligand_smiles},
                         "Set STRUCTURE_CMD to a command that reads JSON on stdin and writes JSON on stdout.")


@tool("dock",
      "Dock one ligand into a receptor via DOCK_CMD.",
      {"smiles": "str", "receptor": "str"})
def dock(smiles: str, receptor: str) -> dict:
    return _run_external("dock", "DOCK_CMD", {"smiles": smiles, "receptor": receptor},
                         "Set DOCK_CMD to a wrapper that reads JSON and writes JSON.")


@tool("retrosynthesis",
      "Find a synthesis route via RETRO_CMD.",
      {"smiles": "str"})
def retrosynthesis(smiles: str) -> dict:
    return _run_external("retrosynthesis", "RETRO_CMD", {"smiles": smiles},
                         "Set RETRO_CMD to a wrapper around AiZynthFinder or ASKCOS.")


@tool("target_lookup",
      "Look up a protein target in ChEMBL by name or gene symbol.",
      {"query": "str"})
def target_lookup(query: str) -> dict:
    url = "https://www.ebi.ac.uk/chembl/api/data/target/search.json?q=" + urllib.parse.quote(query) + "&limit=3"
    try:
        with urllib.request.urlopen(url, timeout=30) as resp:
            body = json.loads(resp.read())
    except Exception as exc:
        return {"status": "error", "tool": "target_lookup", "error": str(exc)}
    targets = [
        {
            "chembl_id": target.get("target_chembl_id"),
            "name": target.get("pref_name"),
            "type": target.get("target_type"),
            "uniprot": [c.get("accession") for c in (target.get("target_components") or [])][:2],
        }
        for target in body.get("targets", [])
    ]
    return {"status": "ok", "query": query, "targets": targets}
