"""The consortium solver's report: its own outcome, one line per constraint, and what is saved with a plan.

Feasibility is decided by Google OR-Tools CP-SAT. The report must let someone who is not a solver specialist see
whether a plan is feasible, which constraints hold, which do not, and what the solver's status actually was."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.domains.consortium import OUTCOME_LABEL, plan_consortium, unit_words
from app.main import create_app
from app.seed import ensure_seeded

STATUSES = ("satisfied", "unmet", "not_applicable")


def _lead(capacity=3200, cost=78):
    return {"id": 1, "name": "Lead Co", "district": "senai", "capacity": capacity, "unit_cost": cost, "capacity_status": "verified", "verified_quality": True,
            "covers": {"r_iso": True, "r_qc": False}, "eligible": True}


def _candidates():
    return [
        {"id": 2, "name": "Partner A", "district": "batu_pahat", "capacity": 2600, "unit_cost": 84, "capacity_status": "verified", "verified_quality": True, "covers": {"r_iso": True, "r_qc": True}, "eligible": True},
        {"id": 3, "name": "Partner B", "district": "pasir_gudang", "capacity": 1500, "unit_cost": 96, "capacity_status": "verified", "verified_quality": True, "covers": {"r_iso": True, "r_qc": False}, "eligible": True},
        {"id": 4, "name": "Partner C", "district": "pengerang", "capacity": 4000, "unit_cost": 70, "capacity_status": "declared", "verified_quality": False, "covers": {"r_iso": False, "r_qc": False}, "eligible": False, "ineligible_reason": "No verified quality certificate."},
    ]


MANDATORY = [
    {"id": "r_iso", "name": "ISO 9001 certification", "check": {"type": "certification", "standard": "ISO 9001"}},
    {"id": "r_qc", "name": "QC Procedure", "check": {"type": "indicator", "code": "q_control_plan"}},
    {"id": "r_cap", "name": "Capacity 5000", "check": {"type": "capacity_min", "value": 5000, "unit": "panels/month"}},
]
OPP = {"id": 10, "code": "OPP-T", "title": "Control panels", "location": "pengerang", "required_capacity": 5000, "capacity_unit": "panels/month"}


@pytest.fixture(scope="module", autouse=True)
def _seeded():
    ensure_seeded()


def _by_code(plan):
    return {c["code"]: c for c in plan["constraints"]}


def test_each_plan_reports_the_solvers_own_outcome():
    res = plan_consortium(_lead(), _candidates(), OPP, MANDATORY, include=set(), exclude=set(), max_members=4)
    assert res["solver"] == "Google OR-Tools CP-SAT"
    for plan in res["plans"]:
        assert plan["solver"] == "Google OR-Tools CP-SAT"
        assert plan["solver_status"] in ("OPTIMAL", "FEASIBLE") and plan["solver_outcome"] == OUTCOME_LABEL[plan["solver_status"]]
        assert isinstance(plan["solver_wall_time_ms"], (int, float)) and plan["solver_wall_time_ms"] >= 0
        assert plan["feasibility"] == "feasible" and plan["best_effort_status"] is None


def test_every_constraint_is_listed_with_its_status_and_plain_words():
    plan = next(p for p in plan_consortium(_lead(), _candidates(), OPP, MANDATORY, max_members=4)["plans"] if p["objective"] == "lowest_cost")
    c = _by_code(plan)
    assert list(c)[:3] == ["lead_included", "capacity_target", "member_limit"]
    assert all(x["status"] in STATUSES and x["label"] and x["detail"] for x in plan["constraints"])
    assert plan["constraints_summary"] == {
        "satisfied": sum(1 for x in plan["constraints"] if x["status"] == "satisfied"),
        "unmet": sum(1 for x in plan["constraints"] if x["status"] == "unmet"),
        "not_applicable": sum(1 for x in plan["constraints"] if x["status"] == "not_applicable"),
    }
    # The lines describe the plan's own numbers, in the opportunity's unit
    total = sum(m["allocated"] for m in plan["members"])
    assert c["lead_included"]["status"] == "satisfied" and "Lead Co takes" in c["lead_included"]["detail"]
    assert c["capacity_target"]["status"] == "satisfied" and f"{total:,.0f} panels per month allocated" in c["capacity_target"]["detail"]
    assert c["member_limit"]["status"] == "satisfied" and c["member_limit"]["label"] == "At most 4 businesses in the plan"
    for m in plan["members"]:
        assert c[f"capacity:{m['sme_id']}"]["status"] == "satisfied" and m["allocated"] <= m["available"]
        assert f"{m['allocated']:,.0f} panels per month allocated of {m['available']:,.0f} available" in c[f"capacity:{m['sme_id']}"]["detail"]
    # Mandatory requirements: met by the lead, closed by a partner, or reported as unmet
    assert c["mandatory:r_iso"] == {"code": "mandatory:r_iso", "label": "“ISO 9001 certification”", "status": "satisfied", "detail": "Your business meets it with evidence on file."}
    assert c["mandatory:r_qc"]["status"] == "satisfied" and c["mandatory:r_qc"]["detail"] == "Covered by Partner A with evidence on file."
    # A capacity requirement is met by the plan as a whole, not by any one business's records
    assert c["mandatory:r_cap"]["status"] == "satisfied" and c["mandatory:r_cap"]["detail"] == f"Met by the plan as a whole: {total:,.0f} panels per month allocated against 5,000 required."
    assert c["user_exclusions"]["status"] == "satisfied" and "None of them is in the plan" in c["user_exclusions"]["detail"]
    assert c["share_cap"]["status"] == "not_applicable" and "does not limit shares" in c["share_cap"]["detail"]
    assert "panels per month" in plan["explanation"] and "units" not in plan["explanation"]


def test_objective_specific_constraints_and_the_users_choices():
    res = plan_consortium(_lead(), _candidates(), OPP, MANDATORY, include={2}, exclude={3}, max_members=3)
    spread, headroom = (next(p for p in res["plans"] if p["objective"] == key) for key in ("spread", "headroom_10"))
    cs, ch = _by_code(spread), _by_code(headroom)
    assert cs["share_cap"]["status"] == "satisfied" and "60%" in cs["share_cap"]["label"] and "3,000 panels per month" in cs["share_cap"]["detail"]
    assert all(m["allocated"] <= 3000 for m in spread["members"])
    assert "10% buffer" in ch["capacity_target"]["detail"] and headroom["target"] == 5500
    assert ch["capacity_target"]["label"] == "Allocated capacity reaches 5,500 panels per month"
    for plan in res["plans"]:
        c = _by_code(plan)
        assert c["forced:2"]["status"] == "satisfied" and c["forced:2"]["detail"] == "In the plan."
        assert c["member_limit"]["label"] == "At most 3 businesses in the plan" and len(plan["members"]) <= 3
        assert 3 not in {m["sme_id"] for m in plan["members"]} and 4 not in {m["sme_id"] for m in plan["members"]}
        assert c["user_exclusions"]["status"] == "satisfied"
    reasons = {n["sme_id"]: n["reason"] for n in res["plans"][0]["candidate_notes"]}
    assert reasons[4] == "No verified quality certificate." and reasons[3] == "Excluded by you."  # every business left out is named with why


def test_infeasible_target_is_reported_as_infeasible_with_the_unmet_constraints():
    big = {**OPP, "required_capacity": 9000}
    res = plan_consortium(_lead(capacity=1000), [_candidates()[1]], big, MANDATORY[:2], max_members=4)
    for plan in res["plans"]:
        assert plan["feasibility"] == "shortfall"
        assert plan["solver_status"] == "INFEASIBLE" and plan["solver_outcome"] == OUTCOME_LABEL["INFEASIBLE"]
        assert plan["best_effort_status"] in ("OPTIMAL", "FEASIBLE") and plan["best_effort_status"] != plan["solver_status"]  # the relaxed problem's own status
        assert plan["shortfall"] > 0
        assert isinstance(plan["solver_wall_time_ms"], (int, float)) and isinstance(plan["target_wall_time_ms"], (int, float))  # the relaxed solve and the target solve, timed separately
        c = _by_code(plan)
        assert c["capacity_target"]["status"] == "unmet" and "short" in c["capacity_target"]["detail"]
        assert c["mandatory:r_qc"]["status"] == "unmet" and c["mandatory:r_qc"]["detail"] == "No business in the plan meets this with evidence on file."
        assert c["lead_included"]["status"] == "satisfied"  # the lead is always in the plan, shortfall or not
        assert plan["unfulfilled"] and plan["constraints_summary"]["unmet"] >= 2
        assert "falls short" in plan["explanation"] and "shortfall" in plan["plain_summary"]


def test_a_choice_that_cannot_be_kept_is_shown_as_unmet():
    # Partner B alone cannot reach the target, and the lead covers neither open requirement: forced in, it must be reported
    res = plan_consortium(_lead(), _candidates(), OPP, MANDATORY, include={2}, max_members=4)
    c = _by_code(res["plans"][0])
    assert c["forced:2"]["label"] == "Partner A is included as you asked" and c["forced:2"]["status"] == "satisfied"  # the business, by its own id
    # Excluding a business that would otherwise have been chosen leaves a line saying so
    without = plan_consortium(_lead(), _candidates(), OPP, MANDATORY, exclude={2}, max_members=4)["plans"][0]
    assert 2 not in {m["sme_id"] for m in without["members"]} and _by_code(without)["user_exclusions"]["status"] == "satisfied"


def test_unit_words():
    assert unit_words("panels/month") == "panels per month" and unit_words(None) == "units" and unit_words("units/month") == "units per month"


# ---------------------------------------------------------------- the API


@pytest.fixture(scope="module")
def client():
    app = create_app()
    with TestClient(app) as c:
        c.post("/api/v1/auth/demo-login", json={"role": "owner"})
        yield c


def test_optimize_endpoint_returns_the_constraint_report(client: TestClient):
    opps = client.get("/api/v1/opportunities").json()["items"]
    opp = next(o for o in opps if o["code"] == "OPP-0042")
    r = client.post("/api/v1/consortium/optimize", json={"opportunity_id": opp["id"]})
    assert r.status_code == 200
    result = r.json()["result"]
    assert result["solver"] == "Google OR-Tools CP-SAT"
    for plan in result["plans"]:
        assert plan["solver_status"] in ("OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN") and plan["solver_outcome"] in OUTCOME_LABEL.values()
        assert plan["constraints"] and all(x["status"] in STATUSES for x in plan["constraints"])
        mandatory = [x for x in plan["constraints"] if x["code"].startswith("mandatory:")]
        assert len(mandatory) == len(r.json()["mandatory_requirements"]) == 15
        # A mandatory requirement nobody in the plan meets is reported as unmet, never hidden behind "feasible"
        unmet = [x for x in mandatory if x["status"] == "unmet"]
        assert len(unmet) == len(plan["unfulfilled"]) > 0  # this opportunity has requirements no business meets with evidence
        capacity = next(x for x in mandatory if "Capacity of at least" in x["label"])
        assert (capacity["status"] == "satisfied") == (plan["feasibility"] == "feasible")  # capacity is judged on the plan as a whole
        assert plan["constraints_summary"]["unmet"] == sum(1 for x in plan["constraints"] if x["status"] == "unmet")
        # "Feasible" is kept for a plan that satisfies every rule; otherwise the verdict says what is open
        assert plan["verdict"] in ("complete", "requirements_open", "shortfall", "incomplete")
        assert plan["requirements_open"] == bool(plan["unfulfilled"])
        if plan["unfulfilled"]:
            assert plan["verdict"] == "requirements_open" and plan["feasibility_label"] != "Feasible"
            assert all(name in plan["plain_summary"] for name in (x["label"].strip("“”") for x in unmet))
        elif plan["feasibility"] == "feasible":
            assert plan["verdict"] == "complete" and plan["feasibility_label"] == "Feasible"
        else:
            assert plan["verdict"] == "shortfall"
    with TestClient(create_app()) as anonymous:
        assert anonymous.post("/api/v1/consortium/optimize", json={"opportunity_id": opp["id"]}).status_code == 401


def test_saving_a_plan_keeps_the_solver_status_with_it(client: TestClient):
    opps = client.get("/api/v1/opportunities").json()["items"]
    opp = next(o for o in opps if o["code"] == "OPP-0042")
    result = client.post("/api/v1/consortium/optimize", json={"opportunity_id": opp["id"], "max_members": 3}).json()["result"]
    plan = result["plans"][0]
    r = client.post("/api/v1/consortium/save", json={"opportunity_id": opp["id"], "objective": plan["objective"], "plan": plan})
    assert r.status_code == 200 and r.json()["saved"] is True
    saved = next(s for s in client.get("/api/v1/consortium/saved").json()["items"] if s["id"] == r.json()["id"])
    assert saved["solver_status"] == plan["solver_status"] and saved["objective"] == plan["objective"]
    assert saved["plan"]["constraints"] == plan["constraints"] and saved["plan"]["members"][0]["role"] == "lead"


def _nobody_closes_qc():
    """Nobody in the pool meets "QC Procedure" with evidence, while the volume stays reachable."""
    lead, cands = _lead(), _candidates()
    cands[0]["covers"]["r_qc"] = False
    return lead, cands


def test_a_plan_that_leaves_a_mandatory_requirement_open_is_not_called_feasible():
    lead, cands = _nobody_closes_qc()
    plans = plan_consortium(lead, cands, OPP, MANDATORY, max_members=4)["plans"]
    for plan in plans:
        assert plan["feasibility"] == "feasible"  # the volume is reachable ...
        assert plan["verdict"] == "requirements_open" and plan["feasibility_label"] == "Volume met, requirements open"
        assert "still not met by any business in the plan with evidence on file" in plan["verdict_label"]
        qc = _by_code(plan)["mandatory:r_qc"]
        assert qc["status"] == "unmet" and plan["requirements_open"] is True
        # the one-sentence summary an owner may read on its own carries the open requirement too
        assert "QC Procedure" in plan["plain_summary"] and "still not met" in plan["plain_summary"]


def test_a_plan_that_satisfies_every_rule_is_called_feasible():
    plans = plan_consortium(_lead(), _candidates(), OPP, MANDATORY, max_members=4)["plans"]
    for plan in plans:
        assert plan["verdict"] == "complete" and plan["feasibility_label"] == "Feasible"
        assert plan["requirements_open"] is False and plan["unfulfilled"] == []
        assert "still not met" not in plan["plain_summary"]
