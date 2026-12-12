"""Consortium planning with constraint optimisation (Google OR-Tools CP-SAT).

The model, in words:
  * the lead SME is always in the plan;
  * each candidate is either in or out; when in, its monthly allocation is between 0 and its available capacity;
  * total allocated capacity must reach the requirement plus the objective's headroom;
  * every mandatory requirement the lead does not meet must be closed by a partner that meets it with evidence,
    or it is reported as unfulfilled (never hidden);
  * at most `max_members` SMEs in total;
  * partners the user excluded are out; partners the user included are forced in when that is feasible.
Objectives, in priority order: fewest unfulfilled mandatory requirements, then
  A lowest cost at the required volume;
  B lowest cost with 10% headroom;
  C spread the volume, so that no single SME supplies more than 60% of it.
Proximity (stops between districts on the corridor) is a tie-breaker only.
Feasibility is decided here, never by a language model. Nothing in the output implies that any SME agreed.

Each plan reports the solver's outcome (OPTIMAL, FEASIBLE, INFEASIBLE or UNKNOWN, as CP-SAT returned it) and one
line per constraint saying whether the plan satisfies it, checked against the plan's own numbers after solving.
This module is a mixed-integer optimisation model: Boolean partner-selection variables, integer monthly
allocations, linear constraints and a weighted linear objective, solved by CP-SAT.
"""
from __future__ import annotations

import math
from functools import lru_cache
from itertools import combinations
from typing import Any

CORRIDOR = ["senai", "johor_bahru", "pasir_gudang", "pengerang"]

OBJECTIVES = [
    {"key": "lowest_cost", "label": "Lowest cost", "headroom": 0.0, "verified_only": False, "fewest": False,
     "summary": "Meet the required volume at the lowest estimated cost."},
    {"key": "headroom_10", "label": "Lowest cost, 10% headroom", "headroom": 0.10, "verified_only": False, "fewest": False,
     "summary": "Meet the required volume plus a 10% buffer, at the lowest estimated cost."},
    {"key": "spread", "label": "Spread the volume", "headroom": 0.0, "verified_only": False, "fewest": False, "max_share": 0.6,
     "summary": "Meet the required volume with no single SME supplying more than 60% of it."},
]

UNFULFILLED_W = 1_000_000_000
MEMBER_W = 10_000_000
PROXIMITY_W = 100
CAPACITY_W = 10_000
UNIT = "units"


def unit_words(capacity_unit: str | None) -> str:
    """"panels/month" becomes "panels per month", for sentences that a person reads."""
    return (capacity_unit or UNIT).replace("/", " per ")


def corridor_distance(a: str | None, b: str | None) -> int:
    """Stops between two districts on the corridor schematic; inland towns count as two stops away."""
    if not a or not b or a == b:
        return 0
    if a in CORRIDOR and b in CORRIDOR:
        return abs(CORRIDOR.index(a) - CORRIDOR.index(b))
    if a not in CORRIDOR and b not in CORRIDOR:
        return 3
    return 2


def _int(x: float) -> int:
    return int(math.ceil(x - 1e-9))


@lru_cache(maxsize=1)
def _ortools_available() -> bool:
    try:
        import ortools.sat.python.cp_model  # noqa: F401

        return True
    except Exception:
        return False


def _unfulfilled_ids(members: list[dict], open_reqs: list[dict]) -> list[int]:
    return [r["id"] for r in open_reqs if not any(c["covers"].get(r["id"]) for c in members)]


def _solver():
    from ortools.sat.python import cp_model

    s = cp_model.CpSolver()
    s.parameters.max_time_in_seconds = 20.0
    s.parameters.num_search_workers = 1  # one worker and a fixed seed keep results reproducible
    s.parameters.random_seed = 1
    return s


def _admitted(cands: list[dict], obj: dict) -> list[dict]:
    if not obj["verified_only"]:
        return list(cands)
    return [c for c in cands if c.get("verified_quality")]


def _solve_cp_sat(lead: dict, cands: list[dict], need: int, open_reqs: list[dict], max_members: int, obj: dict, forced: set[int]) -> dict:
    """Find the best plan that reaches `need`.

    Returns the plan with status OPTIMAL or FEASIBLE, or, when no admissible combination reaches the target (or the
    solver stopped without a result), `{"unreachable": True, "status": INFEASIBLE | UNKNOWN}`."""
    from ortools.sat.python import cp_model

    m = cp_model.CpModel()
    x = {c["id"]: m.NewBoolVar(f"x{c['id']}") for c in cands}
    alloc = {c["id"]: m.NewIntVar(0, _int(c["capacity"]), f"a{c['id']}") for c in cands}
    lead_cap = _int(lead["capacity"])
    share_cap = _int(need * obj["max_share"]) if obj.get("max_share") else need
    lead_floor = min(lead_cap, share_cap, need)
    lead_alloc = m.NewIntVar(lead_floor, min(lead_cap, share_cap), "lead_alloc")
    for c in cands:
        m.Add(alloc[c["id"]] <= _int(c["capacity"]) * x[c["id"]])
        if c["id"] in forced:
            m.Add(x[c["id"]] == 1)
        if not c.get("verified_quality") and obj["verified_only"]:
            m.Add(x[c["id"]] == 0)
    m.Add(lead_alloc + sum(alloc.values()) >= need)
    m.Add(sum(x.values()) <= max(0, max_members - 1))
    if obj.get("max_share"):  # concentration limit: nobody supplies more than this share of the target
        cap = _int(need * obj["max_share"])
        m.Add(lead_alloc <= cap)
        for c in cands:
            m.Add(alloc[c["id"]] <= cap)

    unful = []
    for r in open_reqs:
        closers = [x[c["id"]] for c in cands if c["covers"].get(r["id"])]
        u = m.NewBoolVar(f"u{r['id']}")
        if closers:
            m.Add(sum(closers) + u >= 1)
        else:
            m.Add(u == 1)  # nobody in the pool can close it: say so instead of hiding it
        unful.append(u)

    cost = sum(alloc[c["id"]] * _int(round(c["unit_cost"] or 0)) for c in cands)
    cost += lead_alloc * _int(round(lead["unit_cost"] or 0))
    proximity = sum(x[c["id"]] * corridor_distance(lead["district"], c["district"]) for c in cands)
    terms = [sum(unful) * UNFULFILLED_W, cost, proximity * PROXIMITY_W]
    if obj["fewest"]:
        terms.insert(1, sum(x.values()) * MEMBER_W)
    m.Minimize(sum(terms))

    s = _solver()
    status = s.Solve(m)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {"unreachable": True, "status": "INFEASIBLE" if status == cp_model.INFEASIBLE else "UNKNOWN", "wall_time_ms": s.WallTime()}

    chosen = [c for c in cands if s.Value(x[c["id"]])]
    allocations = {c["id"]: s.Value(alloc[c["id"]]) for c in chosen}
    allocations[lead["id"]] = s.Value(lead_alloc)
    return {
        "members": [lead, *chosen],
        "allocations": allocations,
        "unfulfilled_ids": [r["id"] for r, u in zip(open_reqs, unful) if s.Value(u)],
        "status": "OPTIMAL" if status == cp_model.OPTIMAL else "FEASIBLE",
        "solver": "ortools",
        "wall_time_ms": s.WallTime(),
    }


def _solve_enumeration(lead: dict, cands: list[dict], need: int, open_reqs: list[dict], max_members: int, obj: dict, forced: set[int]) -> dict | None:
    """Exact fallback for small candidate lists when OR-Tools cannot be imported."""
    best = None
    for size in range(0, min(max(0, max_members - 1), len(cands)) + 1):
        for subset in combinations(cands, size):
            if not forced <= {c["id"] for c in subset}:
                continue
            if lead["capacity"] + sum(c["capacity"] for c in subset) < need:
                continue
            members = [lead, *subset]
            alloc, cost = _fill(members, need, obj.get("max_share"))
            if sum(alloc.values()) < need:
                continue
            key = (len(_unfulfilled_ids(members, open_reqs)), size if obj["fewest"] else 0, round(cost),
                   sum(corridor_distance(lead["district"], c["district"]) for c in subset), sorted(c["id"] for c in subset))
            if best is None or key < best[0]:
                best = (key, {"members": members, "allocations": alloc, "unfulfilled_ids": _unfulfilled_ids(members, open_reqs),
                              "status": "OPTIMAL", "solver": "enumeration"})
    return best[1] if best else {"unreachable": True, "status": "INFEASIBLE", "solver": "enumeration"}


def _fill(members: list[dict], need: int, max_share: float | None = None) -> tuple[dict[int, int], float]:
    """Lead commits its own capacity first (up to any share cap), then cheapest partners fill the remaining volume."""
    order = [members[0], *sorted(members[1:], key=lambda c: (c["unit_cost"] if c["unit_cost"] is not None else 10**9, c["id"]))]
    left, alloc, cost = need, {}, 0.0
    for c in order:
        take = min(left, _int(c["capacity"]))
        if max_share:
            take = min(take, _int(need * max_share))
        alloc[c["id"]] = take
        cost += take * (c["unit_cost"] or 0)
        left -= take
    return alloc, cost


def _most_capacity(lead: dict, cands: list[dict], open_reqs: list[dict], max_members: int, obj: dict, forced: set[int], required: float = 0.0) -> dict:
    """No combination reaches the target: take the admissible set with the most capacity and report the shortfall."""
    admitted = _admitted(cands, obj)
    if not _ortools_available():
        forced_ok = [c for c in admitted if c["id"] in forced]
        rest = sorted((c for c in admitted if c["id"] not in forced), key=lambda c: (-c["capacity"], c["unit_cost"] or 0, c["id"]))
        members = [lead, *(forced_ok + rest)[: max(0, max_members - 1)]]
        return _shortfall(members, open_reqs, "enumeration", obj.get("max_share"), required)

    from ortools.sat.python import cp_model

    m = cp_model.CpModel()
    x = {c["id"]: m.NewBoolVar(f"x{c['id']}") for c in admitted}
    for c in admitted:
        if c["id"] in forced:
            m.Add(x[c["id"]] == 1)
    m.Add(sum(x.values()) <= max(0, max_members - 1))
    # most capacity first; among equally large sets, the cheaper one nearer the lead
    objective = sum(
        x[c["id"]] * (_int(c["capacity"]) * CAPACITY_W - _int(c["unit_cost"] or 0) * 10 - corridor_distance(lead["district"], c["district"]))
        for c in admitted
    )
    m.Maximize(objective)
    s = _solver()
    status = s.Solve(m)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        out = _shortfall([lead], open_reqs, "ortools", obj.get("max_share"), required)
        out["relaxed_status"] = "UNKNOWN"
    else:
        chosen = [c for c in admitted if s.Value(x[c["id"]])]
        out = _shortfall([lead, *chosen], open_reqs, "ortools", obj.get("max_share"), required)
        out["relaxed_status"] = "OPTIMAL" if status == cp_model.OPTIMAL else "FEASIBLE"
    out["wall_time_ms"] = s.WallTime()
    return out


def _shortfall(members: list[dict], open_reqs: list[dict], solver: str, max_share: float | None = None, required: float = 0.0) -> dict:
    """The closest admissible group when no combination reaches the target. Its own status describes the relaxed
    problem (most capacity), never the target."""
    limit = _int(required * max_share) if max_share else None
    return {"members": members, "allocations": {c["id"]: min(_int(c["capacity"]), limit) if limit else _int(c["capacity"]) for c in members},
            "unfulfilled_ids": _unfulfilled_ids(members, open_reqs), "status": "SHORTFALL", "relaxed_status": "FEASIBLE", "solver": solver}


def plan_consortium(lead: dict, candidates: list[dict], opportunity: dict, mandatory: list[dict],
                    include: list[int] | None = None, exclude: list[int] | None = None, max_members: int = 4) -> dict[str, Any]:
    """Build one plan per objective. `lead` and each candidate carry: id, name, district, capacity, unit_cost,
    capacity_status, verified_quality and covers (requirement id -> met with evidence)."""
    include, exclude = set(include or []), set(exclude or [])
    eligible = [c for c in candidates if c.get("eligible", True) and c["id"] not in exclude]
    forced = {c["id"] for c in eligible if c["id"] in include}
    open_reqs = [
        r
        for r in mandatory
        if not lead["covers"].get(r["id"]) and (r.get("check") or {}).get("type") != "capacity_min"
    ]
    required = float(opportunity["required_capacity"] or 0)
    plans = []
    for obj in OBJECTIVES:
        admitted = _admitted(eligible, obj)
        need = _int(required * (1 + obj["headroom"]))
        solve = _solve_cp_sat if _ortools_available() else _solve_enumeration
        sol = solve(lead, admitted, need, open_reqs, max_members, obj, forced)
        if sol.get("unreachable"):
            # No admissible combination reaches this target. Show the closest admissible group and keep the
            # solver's verdict on the target alongside it.
            target_status, target_ms = sol["status"], sol.get("wall_time_ms")
            sol = _most_capacity(lead, eligible, open_reqs, max_members, obj, forced, required)
            sol["target_status"], sol["target_wall_time_ms"] = target_status, target_ms
        plans.append(_describe(sol, obj, lead, eligible, candidates, mandatory, required, forced, exclude, max_members, unit_words(opportunity.get("capacity_unit"))))
    return {
        "required": required,
        "unit": opportunity.get("capacity_unit") or UNIT,
        "max_members": max_members,
        "plans": plans,
        "open_requirements": [{"id": r["id"], "name": r["name"]} for r in open_reqs],
        "solver": SOLVER_NAME["ortools"] if _ortools_available() else SOLVER_NAME["enumeration"],
    }


SOLVER_NAME = {"ortools": "Google OR-Tools CP-SAT", "enumeration": "Exact enumeration (OR-Tools not installed)"}

def _verdict(feasibility: str, constraints: list[dict[str, Any]]) -> tuple[str, str, str]:
    """What the plan amounts to, in one word group, a sentence and a short label.

    "Feasible" is reserved for a plan that satisfies every rule in its own constraint list. A plan that reaches the
    volume while a mandatory requirement is met by nobody in it says so: for a buyer, that plan is not complete."""
    if feasibility != "feasible":
        return "shortfall", "Shortfall: no admissible combination of partners reaches the required volume.", "Shortfall"
    unmet = [c for c in constraints if c["status"] == "unmet"]
    if not unmet:
        return "complete", "Feasible: every rule in the list below is satisfied by this plan.", "Feasible"
    open_mandatory = [c for c in unmet if c["code"].startswith("mandatory:")]
    if len(open_mandatory) == len(unmet):
        n = len(open_mandatory)
        return ("requirements_open",
                f"The volume is reachable, but {n} mandatory {'requirement' if n == 1 else 'requirements'} {'is' if n == 1 else 'are'} still not met "
                "by any business in the plan with evidence on file.",
                "Volume met, requirements open")
    return "incomplete", f"The volume is reachable, but {len(unmet)} rule{'s' if len(unmet) != 1 else ''} in the list below {'is' if len(unmet) == 1 else 'are'} not satisfied.", "Rules not satisfied"


OUTCOME_LABEL = {
    "OPTIMAL": "Best possible plan: the solver proved that no other admissible combination does better for this objective.",
    "FEASIBLE": "A good plan found within the time limit; a better combination may exist.",
    "INFEASIBLE": "No combination of admissible partners reaches the target. The closest admissible group is shown instead.",
    "UNKNOWN": "The solver stopped before it could reach or rule out the target. The closest admissible group is shown instead.",
}


def _constraints(members: list[dict], obj: dict, lead: dict, mandatory: list[dict], required: float, forced: set[int], exclude: set[int],
                 max_members: int, candidates: dict[int, dict], lead_covers: dict, unit: str = "units per month") -> list[dict[str, Any]]:
    """One line per constraint, checked against the plan's own numbers after solving. `candidates` is every candidate
    business by id, for the lines about the businesses the user asked to include or leave out."""
    target = _int(required * (1 + obj["headroom"]))
    total = sum(m["allocated"] for m in members)
    chosen = {m["sme_id"] for m in members}
    out: list[dict[str, Any]] = []

    def add(code: str, label: str, status: str, detail: str) -> None:
        out.append({"code": code, "label": label, "status": status, "detail": detail})

    add("lead_included", "Your business leads the plan", "satisfied", f"{lead['name']} takes {members[0]['allocated']:,.0f} {unit}." if members else "")
    buffer = f" (the target includes a {int(obj['headroom'] * 100)}% buffer)" if obj["headroom"] else ""
    if total >= target:
        add("capacity_target", f"Allocated capacity reaches {target:,.0f} {unit}", "satisfied", f"{total:,.0f} {unit} allocated{buffer}.")
    else:
        add("capacity_target", f"Allocated capacity reaches {target:,.0f} {unit}", "unmet", f"{total:,.0f} {unit} allocated, {target - total:,.0f} short{buffer}.")
    add("member_limit", f"At most {max_members} businesses in the plan", "satisfied" if len(members) <= max_members else "unmet", f"{len(members)} businesses.")
    for m in members:
        ok = m["allocated"] <= m["available"] + 1e-9
        add(f"capacity:{m['sme_id']}", f"{m['name']} stays within its available capacity", "satisfied" if ok else "unmet",
            f"{m['allocated']:,.0f} {unit} allocated of {m['available']:,.0f} available.")
    for r in mandatory:
        if (r.get("check") or {}).get("type") == "capacity_min":
            # Capacity is met by the plan as a whole, never by one business's records.
            need = float((r.get("check") or {}).get("value") or 0)
            add(f"mandatory:{r['id']}", f"“{r['name']}”", "satisfied" if total >= need - 1e-9 else "unmet",
                f"Met by the plan as a whole: {total:,.0f} {unit} allocated against {need:,.0f} required."
                if total >= need - 1e-9 else f"The plan allocates {total:,.0f} {unit} against {need:,.0f} required.")
            continue
        if lead_covers.get(r["id"]):
            add(f"mandatory:{r['id']}", f"“{r['name']}”", "satisfied", "Your business meets it with evidence on file.")
            continue
        closers = [m["name"] for m in members if m["role"] != "lead" and m["closes"] and r["name"] in m["closes"]]
        if closers:
            add(f"mandatory:{r['id']}", f"“{r['name']}”", "satisfied", f"Covered by {', '.join(closers)} with evidence on file.")
        else:
            add(f"mandatory:{r['id']}", f"“{r['name']}”", "unmet", "No business in the plan meets this with evidence on file.")
    for fid in sorted(forced):
        c = candidates.get(fid)
        if c and c["id"] != lead["id"]:
            add(f"forced:{fid}", f"{c['name']} is included as you asked", "satisfied" if fid in chosen else "unmet",
                "In the plan." if fid in chosen else "No plan that includes it reaches this target.")
    excluded_in = [candidates[i]["name"] for i in exclude if i in chosen and i in candidates]
    add("user_exclusions", "Partners you excluded stay out", "unmet" if excluded_in else "satisfied", ", ".join(excluded_in) if excluded_in else "None of them is in the plan.")
    if obj.get("max_share"):
        cap = _int(required * obj["max_share"])
        over = [m["name"] for m in members if m["allocated"] > cap + 1e-9]
        add("share_cap", f"No business supplies more than {int(obj['max_share'] * 100)}% of the volume", "unmet" if over else "satisfied",
            f"Largest share is {max((m['allocated'] for m in members), default=0):,.0f} {unit} of a {cap:,.0f} limit.")
    else:
        add("share_cap", "Limit on any one business's share of the volume", "not_applicable", "This objective does not limit shares.")
    return out


def _describe(sol: dict, obj: dict, lead: dict, eligible: list[dict], all_candidates: list[dict], mandatory: list[dict], required: float, forced: set[int],
              exclude: set[int] = frozenset(), max_members: int = 4, unit: str = "units per month") -> dict[str, Any]:
    allocations = sol["allocations"]
    members = []
    for c in sol["members"]:
        allocated = float(allocations.get(c["id"], 0))
        is_lead = c["id"] == lead["id"]
        closes = [] if is_lead else [r["name"] for r in mandatory if not lead["covers"].get(r["id"]) and c["covers"].get(r["id"])]
        members.append({
            "sme_id": c["id"], "name": c["name"], "district": c["district"], "role": "lead" if is_lead else "partner",
            "allocated": allocated, "available": c["capacity"], "unit_cost": c["unit_cost"],
            "cost": round(allocated * (c["unit_cost"] or 0), 2), "capacity_status": c.get("capacity_status", "declared"),
            "verified_quality": bool(c.get("verified_quality")), "closes": closes,
            "corridor_distance": corridor_distance(lead["district"], c["district"]),
        })
    total = sum(m["allocated"] for m in members)
    cost = sum(m["cost"] for m in members)
    by_id = {r["id"]: r for r in mandatory}
    candidates = {c["id"]: c for c in all_candidates}
    chosen_ids = {m["sme_id"] for m in members}
    eligible_ids = {c["id"] for c in eligible}
    notes = []
    min_partner_cost = min((m["unit_cost"] for m in members if m["role"] == "partner" and m["allocated"] > 0), default=None)
    for c in all_candidates:
        if c["id"] == lead["id"] or c["id"] in chosen_ids:
            continue
        if not c.get("eligible", True):
            reason = c.get("ineligible_reason") or "Not eligible for this opportunity."
        elif c["id"] in forced:
            reason = "You asked to include this SME, but no plan with it reaches this target."
        elif c["id"] not in eligible_ids:
            reason = "Excluded by you."
        elif obj["verified_only"] and not c.get("verified_quality"):
            reason = "This plan admits only partners with a verified ISO 9001 certificate."
        elif min_partner_cost is not None and (c["unit_cost"] or 0) >= min_partner_cost:
            reason = f"Not needed: partners in the plan supply the volume at RM {min_partner_cost:g} per unit or less."
        else:
            reason = "Not needed: the plan already covers the target volume."
        notes.append({"sme_id": c["id"], "name": c["name"], "included": False, "eligible": bool(c.get("eligible", True)), "reason": reason})
    for m in members:
        if m["role"] == "partner":
            text = f"{m['allocated']:,.0f} {unit} at RM {m['unit_cost']:g} per unit." if m["allocated"] else "Joins for capability coverage only."
            if m["closes"]:
                text += f" Closes: {', '.join(m['closes'])}."
            notes.append({"sme_id": m["sme_id"], "name": m["name"], "included": True, "eligible": True, "reason": text})

    shortfall = max(0.0, required - total)
    feasibility = "feasible" if shortfall <= 0 else "shortfall"
    unfulfilled = [by_id[i]["name"] for i in sol.get("unfulfilled_ids", []) if i in by_id]
    if feasibility == "feasible":
        solver_status = sol.get("status", "FEASIBLE")
    else:
        solver_status = sol.get("target_status", "INFEASIBLE")  # the verdict on the target, not on the relaxed problem
    constraints = _constraints(members, obj, lead, mandatory, required, forced, set(exclude), max_members, candidates, lead["covers"], unit)
    verdict, verdict_label, feasibility_label = _verdict(feasibility, constraints)
    if feasibility == "feasible":
        first = f"The plan reaches the required {required:,.0f} {unit} with {total:,.0f} {unit} allocated across {len(members)} SMEs"
        first += f", leaving {total - required:,.0f} of headroom." if total > required else "."
    else:
        first = f"The plan falls short of the required {required:,.0f} {unit}: {total:,.0f} {unit} allocated across {len(members)} SMEs, a shortfall of {shortfall:,.0f}."
    explanation = [first, f"Estimated combined cost RM {cost:,.0f} a month at the indicative unit costs on file."]
    if unfulfilled:
        explanation.append("Still unfulfilled: " + "; ".join(unfulfilled) + ". No SME in this plan meets " + ("it" if len(unfulfilled) == 1 else "them") + " with evidence on file.")
    elif open_reqs_exist(mandatory, lead):
        explanation.append("Every mandatory requirement the lead does not meet is closed by a partner with evidence on file.")
    else:
        explanation.append("The lead already meets every mandatory requirement; partners add capacity only.")
    total_available = sum(m["available"] for m in members)
    unallocated = max(0.0, total_available - total)
    lead_m = next((m for m in members if m["role"] == "lead"), members[0] if members else None)
    partner_alloc = sum(m["allocated"] for m in members if m["role"] != "lead")
    if feasibility == "feasible":
        plain_summary = (
            f"This opportunity requires {required:,.0f} {unit}. "
            f"{lead_m['name'] if lead_m else 'Your business'} contributes {lead_m['allocated']:,.0f} {unit} "
            f"and selected partners contribute {partner_alloc:,.0f} {unit}, meeting the monthly production requirement "
            f"at an estimated combined cost of RM {cost:,.0f} per month."
        )
        if unfulfilled:
            # The plain summary is the one sentence an owner may read on its own, so it must carry this too.
            plain_summary += (
                f" However, {len(unfulfilled)} mandatory {'requirement' if len(unfulfilled) == 1 else 'requirements'} "
                f"{'is' if len(unfulfilled) == 1 else 'are'} still not met by any business in the plan with evidence on file: "
                + "; ".join(unfulfilled) + "."
            )
    else:
        plain_summary = (
            f"This opportunity requires {required:,.0f} {unit}. "
            f"The selected businesses currently reach {total:,.0f} {unit}, leaving a shortfall of {shortfall:,.0f} {unit}."
        )
    return {
        "objective": obj["key"], "objective_label": obj["label"], "summary": obj["summary"], "headroom_pct": int(obj["headroom"] * 100),
        "feasibility": feasibility, "feasibility_label": feasibility_label,
        # `feasibility` is the verdict on the volume alone; `verdict` is what the plan amounts to as a whole.
        "verdict": verdict, "verdict_label": verdict_label, "requirements_open": bool(unfulfilled),
        "solver": SOLVER_NAME.get(sol.get("solver", "ortools"), sol.get("solver")), "solver_status": solver_status,
        "solver_outcome": OUTCOME_LABEL.get(solver_status, solver_status),
        "best_effort_status": sol.get("relaxed_status") if feasibility != "feasible" else None,
        "solver_wall_time_ms": sol.get("wall_time_ms"),
        # When the target could not be reached: the time spent establishing that, kept apart from the relaxed solve above
        "target_wall_time_ms": sol.get("target_wall_time_ms") if feasibility != "feasible" else None,
        "constraints": constraints,
        "constraints_summary": {
            "satisfied": sum(1 for c in constraints if c["status"] == "satisfied"),
            "unmet": sum(1 for c in constraints if c["status"] == "unmet"),
            "not_applicable": sum(1 for c in constraints if c["status"] == "not_applicable"),
        },
        "required": required, "target": _int(required * (1 + obj["headroom"])),
        "total_capacity": total, "total_available": round(total_available, 2), "unallocated_capacity": round(unallocated, 2),
        "headroom": round(total - required, 2), "shortfall": round(shortfall, 2),
        "estimated_cost": round(cost, 2), "members": members,
        "unfulfilled": [{"id": i, "requirement_id": i, "name": by_id[i]["name"]} for i in sol.get("unfulfilled_ids", []) if i in by_id],
        "candidate_notes": notes, "explanation": " ".join(explanation), "plain_summary": plain_summary,
    }


def open_reqs_exist(mandatory: list[dict], lead: dict) -> bool:
    return any(not lead["covers"].get(r["id"]) for r in mandatory)
