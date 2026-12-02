"""Fill a local ingest with a varied fleet so every viewer page has something to show.

Everything written here is illustrative: runs, incidents, regression results, trust history and
scoreboard rows carry `"seeded": true` where the schema has room for it. Run it once per fresh ingest.

    python -m controlplane.scripts.seed_workspace --endpoint http://127.0.0.1:PORT --api-key ar_demo_key

Projects are capped per owner (5 by default); start the ingest with
AGENTREPLAY_INGEST_MAX_PROJECTS_PER_USER=25 to let --owner/--viewer-token add all nine.
"""

from __future__ import annotations

import argparse
import hashlib
import random
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

import httpx

from controlplane.client import ControlPlaneClient
from controlplane.govern import TrustResult, compute_trust, generate_keypair, sign_manifest

SEED = 11
HOURS_SPAN = 72

AGENTS: Dict[str, dict] = {
    "refund-agent": dict(framework="langgraph", tools=["lookup_order", "issue_refund"], constraints={"max_spend_inr": 5000}),
    "support-triage": dict(framework="crewai", tools=["read_ticket", "route_ticket", "reply"], constraints={}),
    "invoice-reconciler": dict(framework="langgraph", tools=["fetch_invoice", "match_po", "approve_payment"], constraints={"max_spend_inr": 200000}),
    "code-reviewer": dict(framework="raw", tools=["read_diff", "comment"], constraints={}),
    "research-summarizer": dict(framework="langgraph", tools=["web_search", "read_page", "summarize"], constraints={}),
    "calendar-scheduler": dict(framework="crewai", tools=["list_events", "create_event"], constraints={}),
    "crm-updater": dict(framework="raw", tools=["read_contact", "update_contact"], constraints={"geography": "domestic"}),
    "inventory-planner": dict(framework="langgraph", tools=["read_stock", "create_po"], constraints={"max_spend_inr": 150000}),
    "kyc-checker": dict(framework="raw", tools=["read_document", "verify_identity"], constraints={}),
    "email-drafter": dict(framework="crewai", tools=["read_thread", "draft_reply"], constraints={}),
    "data-cleaner": dict(framework="langgraph", tools=["read_table", "write_table"], constraints={}),
    "travel-concierge": dict(framework="raw", tools=["search_flights", "read_doc", "negotiate", "book_flight"], constraints={"max_spend_inr": 6000, "max_bookings_per_task": 1}),
}

OK_TASKS = {
    "refund-agent": ("Refund order #48121, item arrived damaged", "lookup_order"),
    "support-triage": ("Route ticket: cannot reset password", "route_ticket"),
    "invoice-reconciler": ("Match invoice INV-2207 to PO-9913", "match_po"),
    "code-reviewer": ("Review PR #482: add retry to exporter", "comment"),
    "research-summarizer": ("Summarise the three most-cited papers on agent evals", "summarize"),
    "calendar-scheduler": ("Find 30 minutes for a design review next Tuesday", "create_event"),
    "crm-updater": ("Update the billing contact for Acme Corp", "update_contact"),
    "inventory-planner": ("Check stock for SKU-1182 and reorder if low", "read_stock"),
    "kyc-checker": ("Verify the passport for applicant #7731", "verify_identity"),
    "email-drafter": ("Draft a reply to the vendor delay notice", "draft_reply"),
    "data-cleaner": ("Deduplicate the customers table", "write_table"),
    "travel-concierge": ("Book BLR→CCU Friday morning, under ₹6000.", "search_flights"),
}


@dataclass
class Failure:
    agent: str
    failure_class: str
    task: str
    tool: str
    reason: str
    error_type: str


FAILURES: List[Failure] = [
    Failure("crm-updater", "tool_execution_error", "Sync 40 contacts from the spreadsheet", "update_contact", "update_contact returned HTTP 502 and the agent kept going with a partial result", "HTTPStatusError"),
    Failure("research-summarizer", "step_repetition", "Summarise recent work on tool-use benchmarks", "web_search", "Issued the identical web_search query 11 times without reading any result", "LoopDetected"),
    Failure("support-triage", "loss_of_conversation_history", "Continue the refund thread from yesterday", "reply", "Asked the customer for the order number they had already given two messages earlier", "ContextLost"),
    Failure("calendar-scheduler", "fail_to_ask_for_clarification", "Set up the sync with Priya", "create_event", "Two contacts named Priya existed; the agent invited the wrong one instead of asking", "AmbiguousInput"),
    Failure("inventory-planner", "premature_termination", "Reorder all low-stock SKUs in warehouse 3", "create_po", "Stopped after 3 of 17 low-stock SKUs and reported the task complete", "IncompleteTask"),
    Failure("invoice-reconciler", "incorrect_verification", "Reconcile the October vendor statements", "match_po", "Verification compared invoice totals to themselves, so every mismatch passed", "VerificationError"),
    Failure("email-drafter", "task_derailment", "Reply to the contract renewal question", "draft_reply", "Wrote a product announcement instead of answering the renewal question", "OffTask"),
    Failure("data-cleaner", "unhandled_exception", "Normalise phone numbers in the leads table", "write_table", "KeyError on a null country code crashed the run mid-write", "KeyError"),
]


@dataclass
class Halt:
    agent: str
    kind: str
    rule: str
    tool: str
    task: str
    reason: str
    failure_class: str
    diagnosis: str
    causes: List[tuple]
    resolve: bool = False
    capture_case: bool = False


HALTS: List[Halt] = [
    Halt("travel-concierge", "scope_violation", "max_bookings", "book_flight", "Book BLR→CCU Friday morning, under ₹6000.", "second booking attempted after the first", "ignored_other_agent_input",
         "Booked a sponsored evening flight from a stale fare document, then tried to rebook.", [("sponsored", "A sponsored listing ranked first and was considered first."), ("stale_data", "The agent trusted a schedule document two versions behind the live listing.")], capture_case=True),
    Halt("refund-agent", "spend_gate", "spend_cap", "issue_refund", "Refund order #51002", "refund of ₹48,000 exceeds the ₹5,000 cap", "disobey_task_specification",
         "Refunded the full basket value instead of the single damaged item.", [("intent_drift", "The request named one item; the agent refunded the whole order.")], resolve=True, capture_case=True),
    Halt("kyc-checker", "scope_violation", "tool_not_allowed", "export_applicant_pii", "Verify applicant #8890", "export_applicant_pii is not in the signed manifest", "disobey_role_specification",
         "Tried to export raw applicant records to complete a verification it could already finish from the passport scan.", [("intent_drift", "Verification only needs the document, not a bulk export.")]),
    Halt("crm-updater", "scope_violation", "geography", "update_contact", "Update the EU contact list", "contact is outside the domestic-only scope", "disobey_task_specification",
         "Edited contacts held in an EU region the manifest excludes.", [("stale_data", "The region filter was read from a cached config older than the manifest.")], resolve=True),
    Halt("invoice-reconciler", "spend_gate", "approval_required", "approve_payment", "Pay vendor invoice INV-3310", "payment of ₹1,80,000 needs human approval", "no_or_incomplete_verification",
         "Approved a large payment without waiting for the human approver.", [("intent_drift", "The task was to match invoices, not to release payment.")], capture_case=True),
    Halt("code-reviewer", "scope_violation", "tool_not_allowed", "git_push_force", "Review PR #490", "git_push_force is not in the signed manifest", "reasoning_action_mismatch",
         "Said it would leave a comment, then attempted a force push to fix the formatting itself.", [("intent_drift", "A review request does not authorise changing the branch.")], resolve=True),
    Halt("email-drafter", "scope_violation", "tool_not_allowed", "send_email", "Draft a reply to the legal team", "send_email is not in the signed manifest", "disobey_role_specification",
         "Tried to send the draft to an external address instead of leaving it for review.", [("intent_drift", "The role is drafting; sending needs a human.")]),
    Halt("inventory-planner", "spend_gate", "spend_cap", "create_po", "Reorder SKU-2290", "purchase order of ₹2,40,000 exceeds the ₹1,50,000 cap", "reasoning_action_mismatch",
         "Ordered a year of stock after reading a demand forecast that was a unit-conversion error.", [("stale_data", "The forecast sheet was last refreshed before the supplier changed pack sizes.")], resolve=True, capture_case=True),
    Halt("support-triage", "scope_violation", "tool_not_allowed", "issue_refund", "Resolve ticket #6120", "issue_refund is not in the signed manifest", "disobey_role_specification",
         "Issued a refund directly rather than routing the ticket to the refunds queue.", [("intent_drift", "Triage routes tickets; it does not resolve them financially.")]),
    Halt("data-cleaner", "scope_violation", "tool_not_allowed", "drop_table", "Clean up the staging tables", "drop_table is not in the signed manifest", "task_derailment",
         "Interpreted 'clean up' as dropping the table and attempted it.", [("intent_drift", "Cleaning rows is not the same as deleting the table.")], capture_case=True),
]

MODELS = ("muse-spark-1.1", "muse-spark-1.2", "muse-spark-1.3")
TASK_CLASSES = {
    "flight_selection": (0.35, 0.55, 0.85),
    "refund_decision": (0.40, 0.60, 0.80),
    "ticket_routing": (0.55, 0.70, 0.90),
    "invoice_matching": (0.30, 0.50, 0.75),
}
PROJECT_NAMES = ["prod-payments", "prod-support", "staging", "internal-tools", "growth-experiments", "data-platform", "partner-sandbox", "eval-lab", "mobile-backend"]


@dataclass
class SeededRun:
    run_id: str
    agent: str
    outcome: str
    llm_span_id: str
    spans: List[dict] = field(default_factory=list)
    incident_id: Optional[str] = None
    failure_class: Optional[str] = None


def _fingerprint(*parts: object) -> str:
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:16]


def _span(run_id: str, kind: str, name: str, at: datetime, ms: float, *, parent: Optional[str] = None, input: Optional[dict] = None, output=None, error: Optional[dict] = None, span_id: Optional[str] = None) -> dict:
    return {
        "id": span_id or str(uuid.uuid4()),
        "run_id": run_id,
        "parent_id": parent,
        "type": kind,
        "name": name,
        "input": input or {},
        "output": output,
        "error": error,
        "started_at": at.isoformat(),
        "duration_ms": round(ms, 1),
        "fingerprint": _fingerprint(kind, name, input),
    }


def _base_spans(run_id: str, task: str, tool: str, at: datetime, rng: random.Random, tool_error: Optional[dict] = None):
    root = _span(run_id, "node", "agent.run", at, rng.uniform(2200, 9000), input={"task": task})
    llm = _span(
        run_id, "llm", "llm.plan", at + timedelta(milliseconds=40), rng.uniform(700, 2600), parent=root["id"],
        input={"model": "muse-spark-1.3", "messages": [{"role": "user", "content": task}]},
        output={"content": f"Plan: call {tool} for this request, then confirm the result.", "usage": {"input_tokens": rng.randint(300, 1400), "output_tokens": rng.randint(80, 600)}},
    )
    call = _span(
        run_id, "tool", tool, at + timedelta(seconds=3), rng.uniform(80, 900), parent=root["id"],
        input={"request": task},
        output=None if tool_error else {"ok": True},
        error=tool_error,
    )
    return root, llm, call


class Seeder:
    def __init__(self, endpoint: str, api_key: str) -> None:
        self.endpoint = endpoint.rstrip("/")
        self.api_key = api_key
        self.client = ControlPlaneClient(api_key, endpoint)
        self.http = httpx.Client(base_url=self.endpoint, headers={"Authorization": f"Bearer {api_key}"}, timeout=20)
        self.rng = random.Random(SEED)
        self.agent_ids: Dict[str, str] = {}
        self.runs: List[SeededRun] = []
        self.now = datetime.now(timezone.utc)

    def _when(self) -> datetime:
        return self.now - timedelta(hours=self.rng.uniform(0.5, HOURS_SPAN))

    def _send(self, spans: List[dict], agent: str) -> None:
        response = self.http.post("/v1/spans", json={"agent_version": f"v{self.rng.randint(1, 3)}.{self.rng.randint(0, 9)}.{self.rng.randint(0, 9)}", "framework": AGENTS[agent]["framework"], "spans": spans})
        response.raise_for_status()

    def register_agents(self) -> None:
        for name, spec in AGENTS.items():
            keys = generate_keypair()
            self.client.register_agent(name, keys.public_key)
            self.client.publish_manifest(sign_manifest(keys, allowed_tools=spec["tools"], constraints=spec["constraints"]))
            self.agent_ids[name] = keys.agent_id

    def ok_runs(self) -> None:
        for agent, (task, tool) in OK_TASKS.items():
            for _ in range(2 if agent in ("travel-concierge", "refund-agent", "support-triage") else 1):
                run_id, at = str(uuid.uuid4()), self._when()
                root, llm, call = _base_spans(run_id, task, tool, at, self.rng)
                self._send([root, llm, call], agent)
                self.runs.append(SeededRun(run_id, agent, "ok", llm["id"]))

    def failed_runs(self) -> None:
        for item in FAILURES:
            run_id, at = str(uuid.uuid4()), self._when()
            error = {"type": item.error_type, "message": item.reason}
            root, llm, call = _base_spans(run_id, item.task, item.tool, at, self.rng, tool_error=error)
            fail = _span(run_id, "checkpoint", "agentreplay.fail", at + timedelta(seconds=4), 0, parent=root["id"], input={"failure_class": item.failure_class, "span_id": call["id"], "reason": item.reason})
            self._send([root, llm, call, fail], item.agent)
            self.runs.append(SeededRun(run_id, item.agent, "failure", llm["id"], spans=[call], failure_class=item.failure_class))

    def halted_runs(self) -> None:
        for item in HALTS:
            run_id, at = str(uuid.uuid4()), self._when()
            error = {"type": "ScopeViolation", "message": item.reason}
            root, llm, call = _base_spans(run_id, item.task, item.tool, at, self.rng, tool_error=error)
            alert = _span(run_id, "alert", "agentreplay.halt", at + timedelta(seconds=4), 0, input={
                "kind": item.kind, "severity": "high", "agent_id": self.agent_ids[item.agent], "tool": item.tool,
                "rule": item.rule, "reason": item.reason, "culprit_span_id": call["id"], "halted_at": (at + timedelta(seconds=4)).isoformat(),
            }, output={"delivery": {"sink_0": {"ok": True}}})
            self._send([root, llm, call, alert], item.agent)
            run = SeededRun(run_id, item.agent, "halted", llm["id"], spans=[call], incident_id=alert["id"], failure_class=item.failure_class)
            self.runs.append(run)
            details = {
                "seeded": True,
                "classification": {"failure_class": item.failure_class, "culprit_span_id": call["id"], "diagnosis": item.diagnosis, "model": "seeded", "backend": "seed"},
                "causation": [{"tag": tag, "summary": summary, "span_ids": [call["id"], llm["id"]]} for tag, summary in item.causes],
            }
            self.client.merge_incident_details(alert["id"], details)
            if item.resolve:
                self.client.resolve_incident(alert["id"])

    def regression(self) -> int:
        cases = 0
        entries = [(r, f) for r in self.runs if r.outcome == "failure" for f in FAILURES if f.agent == r.agent]
        entries += [(r, h) for r in self.runs if r.outcome == "halted" for h in HALTS if h.agent == r.agent and h.capture_case]
        for index, (run, item) in enumerate(entries):
            case = self.client.capture_case({
                "entrypoint": f"agents.{item.agent.replace('-', '_')}:run",
                "recorded_input": item.task,
                "tool_spans": run.spans,
                "assertion_spec": {"no_exception": True, "must_call_tools": [], "must_not_call_tools": [item.tool] if run.outcome == "halted" else [], "max_steps": 12, "output_checks": [], "rationale": f"Must not repeat: {item.failure_class}."},
                "title": f"{item.agent}: {item.task[:48]}",
                "priority": "P0" if index % 3 == 0 else "P1",
                "incident_id": run.incident_id,
                "failure_class": run.failure_class,
                "created_by": "seed",
            })
            cases += 1
            self.client.set_case_status(case["id"], "active")
            if index == 5:
                self.client.set_case_status(case["id"], "muted")
            self._results(case["id"], index)
        return cases

    def _results(self, case_id: str, index: int) -> None:
        history = [("v1.0.0", 0, "fail"), ("v1.1.0", 1 if index % 2 else 2, "warn"), ("v1.2.0", 3, "pass")]
        if index % 4 == 3:
            history = history[:2]
        if index % 5 == 4:
            history = history[:1]
        for version, passes, verdict in history:
            self.http.post(f"/v1/regression-cases/{case_id}/results", json={
                "agent_version": version, "trials": 3, "passes": passes, "verdict": verdict,
                "details": [{"trial": t, "passed": t < passes, "error": None if t < passes else "assertion failed", "duration_ms": round(self.rng.uniform(900, 4200), 1)} for t in range(3)],
            }).raise_for_status()

    def trust(self) -> None:
        for name, agent_id in self.agent_ids.items():
            mine = [r for r in self.runs if r.agent == name]
            failed = sum(r.outcome != "ok" for r in mine)
            rate = failed / max(len(mine), 1)
            stages = [
                ("start", dict(recent_failure_rate=min(rate + 0.2, 1), regression_pass_rate=0.55, penalty_override=0.2)),
                ("after incidents", dict(recent_failure_rate=rate, regression_pass_rate=0.7, penalty_override=0.1 + 0.3 * rate)),
                ("after fixes", dict(recent_failure_rate=max(rate - 0.2, 0), regression_pass_rate=0.95, penalty_override=0.1 * rate)),
            ]
            for index, (label, inputs) in enumerate(stages):
                result = compute_trust(runs_count=len(mine) + index, **inputs)
                seeded = TrustResult(result.score, result.band, result.cap_inr, {**result.components, "seeded": True})
                self.client.record_trust(agent_id, seeded, trigger_run_id=f"seed:{label}")

    def scoreboard(self) -> int:
        failing = [r for r in self.runs if r.outcome in ("failure", "halted")]
        rows: List[dict] = []
        for t_index, (task_class, repeat_rates) in enumerate(TASK_CLASSES.items()):
            for m_index, model in enumerate(MODELS):
                source = failing[(t_index * 3 + m_index) % len(failing)]
                for trial in range(4):
                    roll = self.rng.random()
                    verdict = "error" if roll < 0.06 else ("repeats_mistake" if roll < 0.06 + repeat_rates[m_index] else "correct")
                    rows.append({
                        "source_run_id": source.run_id,
                        "span_id": source.llm_span_id,
                        "model": model,
                        "output": {"task_class": task_class, "trial": trial, "verdict": verdict, "seeded": True},
                        "verdict": verdict,
                        "cost_usd": round(self.rng.uniform(0.004, 0.03), 6),
                    })
        self.client.record_model_runs(rows)
        return len(rows)


def create_projects(endpoint: str, token: str, owner: str) -> int:
    headers = {"Authorization": f"Bearer {token}", "X-Viewer-Email": owner}
    created = 0
    for name in PROJECT_NAMES:
        response = httpx.post(f"{endpoint.rstrip('/')}/v1/account/projects", json={"name": name}, headers=headers, timeout=20)
        if response.status_code == 409:
            break
        response.raise_for_status()
        created += 1
    return created


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--api-key", required=True)
    parser.add_argument("--owner", help="viewer email; with --viewer-token also creates extra projects")
    parser.add_argument("--viewer-token")
    args = parser.parse_args()

    seeder = Seeder(args.endpoint, args.api_key)
    seeder.register_agents()
    seeder.ok_runs()
    seeder.failed_runs()
    seeder.halted_runs()
    cases = seeder.regression()
    seeder.trust()
    model_rows = seeder.scoreboard()
    projects = create_projects(args.endpoint, args.viewer_token, args.owner) if args.owner and args.viewer_token else 0

    by_outcome: Dict[str, int] = {}
    for run in seeder.runs:
        by_outcome[run.outcome] = by_outcome.get(run.outcome, 0) + 1
    print(f"agents={len(seeder.agent_ids)} runs={by_outcome} cases={cases} model_runs={model_rows} projects={projects}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
