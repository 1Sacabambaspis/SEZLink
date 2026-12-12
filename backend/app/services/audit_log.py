"""The activity log in words.

Each recorded action gets a plain-language label and a one-line summary built only from values that were recorded
with it. The raw record stays available beside these lines; nothing here adds a fact the record does not hold."""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

ROLE = {"owner": "business owner", "admin": "administrator", "viewer": "read-only viewer"}
STATUS = {"verified": "verified", "declared": "self-declared", "missing": "missing evidence", "needs_verification": "needs verification", "absent": "not in place"}
METHOD = {"rules": "wording rules", "llm": "a language model"}
ANSWER = {
    "llm": "answered by a language model from the passages it found",
    "extractive": "answered with the most relevant passages (no language model is connected)",
    "none": "no passages could be compared (none are stored, or the encoder failed)",
}
DECISION = {"supports": "meets it after review", "does_not_support": "does not meet it"}
OBJECTIVE = {"lowest_cost": "lowest cost", "headroom_10": "lowest cost with 10% headroom", "spread": "spread the volume"}
DOCUMENT_TYPE = {"evidence": "supporting document", "procurement": "buyer tender"}
PROFILE_FIELD_WORDS = {"capacity_value": "monthly capacity", "employee_count": "staff count", "district": "location", "registration_number": "registration number", "year_established": "year established"}


def _count(n: Any, singular: str, plural: str | None = None) -> str:
    n = int(n or 0)
    return f"{n} {singular if n == 1 else plural or singular + 's'}"


def _words(code: Any, names: dict[str, str]) -> str:
    """A recorded code in words: a readiness requirement is called by its name, anything else loses its underscores."""
    text = str(code)
    return names.get(text) or text.replace("_", " ")


def describe_audit(
    action: str,
    entity_type: str | None,
    entity_id: str | None,
    detail: dict[str, Any] | None,
    names: dict[str, str] | None = None,
) -> tuple[str, str]:
    """What happened, and the recorded details in one line."""
    names = names or {}
    d = detail or {}

    def words(code: Any) -> str:
        return _words(code, names)

    def failure() -> str:
        return f"stopped at the {words(d.get('step'))} step: {d.get('error') or 'no reason recorded'}"

    def joined(*parts: str) -> str:
        return " · ".join(p for p in parts if p)

    lines: dict[str, tuple[str, Callable[[], str]]] = {
        "login": ("Signed in", lambda: "with a password"),
        "demo_login": ("Signed in to the demonstration", lambda: f"as the {ROLE.get(d.get('role'), words(d.get('role')))}"),
        "update_profile": (
            "Updated the business profile",
            lambda: "changed: " + (", ".join(words(f) for f in d.get("fields") or []) or "no field named")
            + (f"; now typed by hand, no longer read from a file: {', '.join(PROFILE_FIELD_WORDS.get(f, words(f)) for f in d['typed_over'])}" if d.get("typed_over") else ""),
        ),
        "add_capability": ("Added a capability", lambda: str(d.get("name") or "not named")),
        "delete_capability": ("Removed a capability", lambda: f"record {entity_id}"),
        "add_machine": ("Added a machine", lambda: str(d.get("name") or "not named")),
        "delete_machine": ("Removed a machine", lambda: f"record {entity_id}"),
        "add_certification": ("Added a certification", lambda: str(d.get("standard") or "standard not named")),
        "delete_certification": ("Removed a certification", lambda: f"record {entity_id}"),
        "update_indicator": (
            "Changed a readiness requirement",
            lambda: joined(words(entity_id), STATUS.get(d.get("status"), words(d.get("status"))), f"value {d['value']}" if d.get("value") not in (None, "") else ""),
        ),
        "update_rubric_weights": (
            "Changed the readiness weights",
            lambda: " · ".join(f"{words(k)} {v}%" for k, v in (d.get("weights") or {}).items()) or "no weights recorded",
        ),
        "consortium_optimize": (
            "Calculated partner plans",
            lambda: f"by {d.get('solver') or 'the solver'} · "
            + (joined(
                _count(len(d["include"]), "partner chosen by hand", "partners chosen by hand") if d.get("include") else "",
                _count(len(d["exclude"]), "partner excluded", "partners excluded") if d.get("exclude") else "",
            )
               or "the solver chose every partner"),
        ),
        "consortium_save": ("Saved a partner plan", lambda: f"for {d.get('opportunity') or 'an opportunity'} · {OBJECTIVE.get(d.get('objective'), words(d.get('objective')))}"),
        "evidence_search": (
            "Searched the documents for evidence",
            lambda: joined(f"{_count(d.get('k'), 'passage')} asked for", "supporting documents only" if d.get("document_type") == "evidence" else "all documents", f"a question of {_count(d.get('words'), 'word')}"),
        ),
        "review_requirement": (
            "Recorded a decision on a tender requirement",
            lambda: f"the business {DECISION.get(d.get('decision'), words(d.get('decision')))} · " + (f"from {d['page']}" if d.get("page") else "no passage named"),
        ),
        "confirm_passage": ("Confirmed a passage as evidence", lambda: joined(f"for {words(d.get('criterion'))}", str(d.get("document") or ""), str(d.get("source") or "no place recorded"))),
        "link_evidence": ("Linked a document to a readiness requirement", lambda: joined(words(d.get("criterion")), str(d.get("document") or ""))),
        "confirm_extracted_evidence": (
            "Confirmed what was read from a document",
            lambda: joined(
                _count(len(d["criteria"]), "readiness requirement") if d.get("criteria") else "",
                _count(len(d["certifications"]), "certification") if d.get("certifications") else "",
                _count(len(d["capabilities"]), "capability") if d.get("capabilities") else "",
                "business details: " + ", ".join(PROFILE_FIELD_WORDS.get(f, words(f)) for f in d["facts"]) if d.get("facts") else "",
                f"monthly capacity {d['capacity_value']}" if d.get("capacity_value") is not None else "",
            ),
        ),
        "upload_document": (
            "Uploaded a document",
            lambda: joined(str(d.get("name") or ""), DOCUMENT_TYPE.get(d.get("type"), words(d.get("type"))), words(d["criterion"]) if d.get("criterion") else ""),
        ),
        "upload_process_failed": ("A document could not be read", failure),
        "reprocess_document": ("Read a document again", lambda: f"requirements found by {METHOD.get(d.get('method'), words(d.get('method')))}"),
        "ask_document": ("Asked a document a question", lambda: ANSWER.get(d.get("method"), words(d.get("method")))),
        "analyze_opportunity": (
            "Read a buyer tender",
            lambda: joined(str(d.get("document") or ""), f"requirements found by {METHOD.get(d.get('method'), words(d.get('method')))}"),
        ),
        "analyze_opportunity_failed": ("A buyer tender could not be read", failure),
        "matching_analyze": ("Compared the business with an opportunity", lambda: f"match {d.get('fit')}%" if d.get("fit") is not None else "no match figure recorded"),
        "seed_demo_data": (
            "Reset the demonstration data",
            lambda: joined(*(_count(d[key], one, many) for key, one, many in (("smes", "business", "businesses"), ("opportunities", "opportunity", "opportunities"), ("evidence_documents", "evidence document", "evidence documents")) if d.get(key) is not None)),
        ),
    }
    # An action added later still shows, with its own record, rather than disappearing from the log.
    label, summary = lines.get(action, (words(action), lambda: json.dumps(d, ensure_ascii=False) if d else ""))
    return label, summary()


def rubric_names(rubric: dict[str, Any]) -> dict[str, str]:
    """Readiness requirement codes and dimension keys with their names, for the log's wording."""
    names = {c["code"]: c["name"] for c in rubric.get("criteria") or [] if c.get("code") and c.get("name")}
    names.update({dim["key"]: dim["name"] for dim in rubric.get("dimensions") or [] if dim.get("key") and dim.get("name")})
    return names


__all__ = ["describe_audit", "rubric_names"]
