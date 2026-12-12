"""The activity log as a business owner reads it: every recorded action has a plain-language label and a one-line
summary built only from recorded values, next to the raw record itself."""
from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.services.audit_log import describe_audit, rubric_names
from app.seed import load_default_rubric

NAMES = rubric_names(load_default_rubric())


def test_every_action_the_code_records_is_written_in_words():
    APP = Path(__file__).resolve().parents[1] / "app"
    calls = " ".join(p.read_text() for p in APP.rglob("*.py"))
    recorded = set(re.findall(r'record_audit\(\s*db,\s*\w+,\s*"([a-z_]+)"', calls))
    assert len(recorded) >= 25, recorded  # the scan found the calls, not nothing
    unworded = sorted(a for a in recorded if describe_audit(a, "x", "1", None, NAMES)[0] == a.replace("_", " "))
    assert unworded == [], f"recorded but never put into words: {unworded}"


def test_each_line_says_only_what_was_recorded():
    line = lambda action, detail, entity_id="1", entity_type="record": describe_audit(action, entity_type, entity_id, detail, NAMES)  # noqa: E731
    assert line("demo_login", {"role": "owner"}) == ("Signed in to the demonstration", "as the business owner")
    assert line("evidence_search", {"k": 8, "document_type": "evidence", "words": 3})[1] == "8 passages asked for · supporting documents only · a question of 3 words"
    assert line("evidence_search", {"k": 1, "document_type": None, "words": 1})[1] == "1 passage asked for · all documents · a question of 1 word"
    assert line("ask_document", {"method": "extractive"})[1] == "answered with the most relevant passages (no language model is connected)"
    assert line("confirm_passage", {"criterion": "ops_maintenance", "document": "Schedule.xlsx", "source": "Sheet 'About', row 3 (A3)"})[1] == (
        "for Preventive maintenance programme · Schedule.xlsx · Sheet 'About', row 3 (A3)"
    )
    assert line("review_requirement", {"decision": "does_not_support", "document_id": None, "page": None})[1] == "the business does not meet it · no passage named"
    assert line("consortium_optimize", {"solver": "Google OR-Tools CP-SAT", "include": [5], "exclude": [2, 3]})[1] == (
        "by Google OR-Tools CP-SAT · 1 partner chosen by hand · 2 partners excluded"
    )
    assert line("consortium_optimize", {"solver": "Google OR-Tools CP-SAT", "include": [], "exclude": []})[1] == "by Google OR-Tools CP-SAT · the solver chose every partner"
    assert line("seed_demo_data", {"smes": 16, "opportunities": 1, "evidence_documents": 16})[1] == "16 businesses · 1 opportunity · 16 evidence documents"
    assert line("update_indicator", {"status": "declared", "value": "yes"}, entity_id="q_iso9001")[1] == "ISO 9001 quality management certification · self-declared · value yes"
    assert line("update_rubric_weights", {"weights": {"digital": 25, "operational": 15}})[1] == "Digital readiness 25% · Operational readiness 15%"
    assert line("upload_process_failed", {"step": "extract", "error": "No text layer."})[1] == "stopped at the extract step: No text layer."
    # A requirement that is not in the rubric keeps its code rather than being given a made-up name
    assert line("update_indicator", {"status": "verified", "value": None}, entity_id="custom_code")[1] == "custom code · verified"


def test_an_action_added_later_still_shows_with_its_record():
    assert describe_audit("exported_report", "report", "7", {"format": "docx"}, NAMES) == ("exported report", '{"format": "docx"}')


def test_the_activity_log_endpoint_gives_both_the_words_and_the_record():
    with TestClient(create_app()) as c:
        c.post("/api/v1/auth/demo-login", json={"role": "owner"})
        c.post("/api/v1/evidence/search", json={"query": "planned maintenance", "k": 5})
        items = c.get("/api/v1/audit").json()["items"]
        search = next(a for a in items if a["action"] == "evidence_search")
        assert search["action_label"] == "Searched the documents for evidence"
        assert search["summary"] == "5 passages asked for · all documents · a question of 2 words"
        assert search["detail"] == {"k": 5, "document_type": None, "words": 2}  # the raw record is still there
        assert search["actor_name"] and search["actor_role"] == "owner" and search["created_at"]
        assert all(a["action_label"] and a["summary"] is not None for a in items)
