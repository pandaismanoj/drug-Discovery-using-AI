"""Supervisor, sub-agent loops, and deterministic pipeline."""
from __future__ import annotations

import json
import uuid

from .gates import check_gates
from .llm import LLMClient, LLMError, parse_action
from .state import Store
from .tools import TOOLS, ToolError

SUBAGENTS = {
    "target": {"brief": "Identify and sanity-check the protein target.", "tools": ["target_lookup"]},
    "design": {"brief": "Screen molecules with descriptors, gates, and ADMET.", "tools": ["chem_descriptors", "admet_surrogate", "dock", "structure_predict"]},
    "synthesis": {"brief": "Find a synthesis route for a molecule.", "tools": ["retrosynthesis"]},
    "critic": {"brief": "Review evidence and identify the weakest claim.", "tools": ["target_lookup"]},
}

SUPERVISOR_PROMPT = (
    "You are the supervisor of a drug-discovery agent. Never compute chemistry or invent a number. "
    "Reply with one JSON object only: "
    '{"thought":"...","agent":"<name>","task":"..."} or {"thought":"...","final":"..."}. '
    "Sub-agents: "
)

SUBAGENT_PROMPT = (
    "You are the {name} sub-agent. Brief: {brief}. Call only the listed tools. "
    'Reply with one JSON object only: {{"thought":"...","tool":"<name>","args":{{...}}}} '
    'or {{"thought":"...","final":"..."}}. Never state a number absent from tool output. '
    "Tools:\n{tools}"
)


class Orchestrator:
    def __init__(self, store: Store | None = None, llm: LLMClient | None = None, max_steps: int = 8):
        self.store = store or Store()
        self.llm = llm or LLMClient()
        self.max_steps = max_steps

    def call_tool(self, run_id: str, agent: str, name: str, args: dict) -> dict:
        if name not in TOOLS:
            return {"status": "error", "error": f"unknown tool {name!r}"}
        try:
            result = TOOLS[name].fn(**args)
        except ToolError as exc:
            result = {"status": "error", "error": str(exc)}
        except (TypeError, ValueError) as exc:
            result = {"status": "error", "error": f"bad arguments for {name}: {exc}"}
        self.store.log_event(run_id, agent, name, args, result)
        return result

    def _catalog(self, names: list[str]) -> str:
        return json.dumps([
            {"name": TOOLS[name].name, "description": TOOLS[name].description, "args": TOOLS[name].args}
            for name in names
        ])

    def run(self, task: str) -> dict:
        if not self.llm.online:
            raise LLMError("No LLM_API_KEY set. Use Orchestrator.screen() for the offline path.")
        run_id = uuid.uuid4().hex[:8]
        supervisor = SUPERVISOR_PROMPT + json.dumps({name: spec["brief"] for name, spec in SUBAGENTS.items()})
        messages = [{"role": "user", "content": task}]
        for _ in range(self.max_steps):
            reply = self.llm.chat(supervisor, messages)
            try:
                action = parse_action(reply)
            except ValueError as exc:
                messages += [{"role": "assistant", "content": reply},
                             {"role": "user", "content": f"That was not JSON ({exc}). Reply with JSON only."}]
                continue
            if "final" in action:
                return {"run_id": run_id, "final": action["final"]}
            agent = action.get("agent")
            if agent not in SUBAGENTS:
                messages += [{"role": "assistant", "content": reply},
                             {"role": "user", "content": f"Unknown agent {agent!r}. Pick one of {list(SUBAGENTS)}."}]
                continue
            result = self._run_subagent(run_id, agent, action.get("task", ""))
            messages += [{"role": "assistant", "content": reply},
                         {"role": "user", "content": json.dumps({"agent": agent, "result": result})[:4000]}]
        return {"run_id": run_id, "final": None, "error": "supervisor step budget exhausted"}

    def _run_subagent(self, run_id: str, agent: str, task: str) -> str:
        spec = SUBAGENTS[agent]
        system = SUBAGENT_PROMPT.format(name=agent, brief=spec["brief"], tools=self._catalog(spec["tools"]))
        messages = [{"role": "user", "content": task}]
        for _ in range(self.max_steps):
            reply = self.llm.chat(system, messages)
            try:
                action = parse_action(reply)
            except ValueError as exc:
                messages += [{"role": "assistant", "content": reply},
                             {"role": "user", "content": f"Not JSON ({exc}). Reply with JSON only."}]
                continue
            if "final" in action:
                return str(action["final"])
            name = action.get("tool")
            if name not in spec["tools"]:
                messages += [{"role": "assistant", "content": reply},
                             {"role": "user", "content": f"Tool {name!r} not allowed. Allowed: {spec['tools']}"}]
                continue
            result = self.call_tool(run_id, agent, name, action.get("args") or {})
            messages += [{"role": "assistant", "content": reply},
                         {"role": "user", "content": json.dumps(result)[:4000]}]
        return f"{agent}: step budget exhausted without a final answer"

    def screen(self, smiles_list: list[str], target: str | None = None) -> dict:
        """Run the deterministic target, design, synthesis, and critique pipeline."""
        run_id = uuid.uuid4().hex[:8]
        report = {"run_id": run_id, "target": target, "target_info": None, "molecules": []}
        if target:
            report["target_info"] = self.call_tool(run_id, "target", "target_lookup", {"query": target})
        weak_claims = []
        for smiles in smiles_list:
            props = self.call_tool(run_id, "design", "chem_descriptors", {"smiles": smiles})
            if props.get("status") != "ok":
                report["molecules"].append({"smiles": smiles, "status": "invalid", "error": props.get("error")})
                self.store.add_molecule(smiles, "descriptors", "invalid", provenance="chem_descriptors")
                weak_claims.append(f"{smiles}: invalid SMILES")
                continue
            passed, failed = check_gates(props)
            admet = self.call_tool(run_id, "design", "admet_surrogate", {"smiles": smiles})
            status = ("candidate" if passed and admet.get("solubility_ok")
                       and admet.get("herg_risk") == "low" else "rejected")
            route = None
            structure = None
            if status == "candidate":
                route = self.call_tool(run_id, "synthesis", "retrosynthesis", {"smiles": smiles})
                receptor = (report["target_info"] or {}).get("targets", [{}])[0].get("chembl_id") if report["target_info"] else None
                if receptor:
                    structure = self.call_tool(run_id, "design", "dock",
                                               {"smiles": smiles, "receptor": receptor})
            if status == "rejected":
                weak_claims.append(f"{props['smiles']}: failed {'; '.join(failed) or 'ADMET proxy'}")
            row = {
                "smiles": props["smiles"],
                "status": status,
                "failed_gates": failed,
                "descriptors": props,
                "admet": admet,
                "route": route,
                "dock": structure,
            }
            report["molecules"].append(row)
            self.store.add_molecule(props["smiles"], "gates", status, score=props["qed"],
                                    provenance=f"run={run_id}; rdkit")
        report["summary"] = {
            "total": len(smiles_list),
            "candidates": sum(row.get("status") == "candidate" for row in report["molecules"]),
            "rejected": sum(row.get("status") == "rejected" for row in report["molecules"]),
            "invalid": sum(row.get("status") == "invalid" for row in report["molecules"]),
        }
        report["critique"] = {
            "weak_claims": weak_claims,
            "requires_human_signoff": True,
            "limitations": "Surrogate ADMET; external structures and routes require configured hooks.",
        }
        return report
