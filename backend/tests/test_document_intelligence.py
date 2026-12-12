"""Document reading.

Which Azure AI Document Intelligence model reads which file type, how the service's result becomes pages with
their source references and measured word confidence, Excel workbooks with their cell references, and what happens
when the service is unavailable.

No endpoint or key is configured here, so the Azure tests drive the adapter with the official SDK's own model
objects and a stand-in client. That checks the adapter against the SDK it is written for; it is not a live call,
and the first deployment with credentials must still run one real document through it."""
from __future__ import annotations

import datetime
from types import SimpleNamespace

import pymupdf
import pytest
from azure.ai.documentintelligence.models import (
    AnalyzeResult,
    AnalyzedDocument,
    BoundingRegion,
    DocumentField,
    DocumentPage,
    DocumentParagraph,
    DocumentSpan,
    DocumentTable,
    DocumentTableCell,
    DocumentTableCellKind,
    DocumentWord,
    ParagraphRole,
)
from openpyxl import Workbook

from app.services.di import model_plan, reader_status
from app.services.di.azure import (
    AzureDocumentReader,
    AzureReadError,
    merge_workbook,
    normalise_contract,
    normalise_layout,
    select_models,
)
from app.services.di.canonical import ReadResult, describe_locator, locator_for_text
from app.services.di.excel import WorkbookError, read_workbook, sheet_view
from app.services.di.local import DocumentReadError, LocalDocumentReader

ENDPOINT = "https://example-resource.cognitiveservices.azure.com/"
KEY = "a-fake-key-that-must-never-appear-in-any-message"


def span(offset: int, length: int) -> DocumentSpan:
    return DocumentSpan(offset=offset, length=length)


def region(page: int, x: float = 1.0) -> BoundingRegion:
    return BoundingRegion(page_number=page, polygon=[x, 1.0, x + 2.0, 1.0, x + 2.0, 3.0, x, 3.0])


# ---------------------------------------------------------------- model selection: not every model reads every format


def test_layout_model_reads_every_supported_format_and_contract_model_only_pdfs_and_images():
    assert [m["model"] for m in select_models("Certificate.pdf", "evidence")] == ["prebuilt-layout"]
    assert [m["model"] for m in select_models("Certificate.pdf", "evidence", contract_fields=False)] == ["prebuilt-layout"]
    for name in ("Tender.pdf", "scan-of-tender.png", "Tender.JPG"):
        assert [m["model"] for m in select_models(name, "procurement")] == ["prebuilt-layout", "prebuilt-contract"]
    # prebuilt-contract does not read Office files, so a tender sent as Word or Excel never asks it
    for name in ("Tender.docx", "Schedule.xlsx"):
        assert [m["model"] for m in select_models(name, "procurement")] == ["prebuilt-layout"]
    with pytest.raises(DocumentReadError):
        select_models("Drawing.dwg", "evidence")


def test_reported_plan_is_per_document_type_and_honest_when_not_connected():
    plan = model_plan(contract_fields=True)
    assert plan["evidence"][".pdf"] == ["prebuilt-layout"]
    assert plan["procurement"][".pdf"] == ["prebuilt-layout", "prebuilt-contract"]
    assert plan["procurement"][".docx"] == ["prebuilt-layout"]
    assert model_plan(contract_fields=False)["procurement"][".png"] == ["prebuilt-layout"]
    status = reader_status()
    assert status["configured"] is False and status["engine"] == "local" and status["model_plan"] is None
    assert "not connected" in status["note"]
    assert status["accepts"] == [".pdf", ".docx", ".xlsx"]  # photos and scans are not claimed locally


# ---------------------------------------------------------------- the layout result as a canonical document


def _layout_result() -> AnalyzeResult:
    """One page: a section heading, a sentence, and a two-column table. Offsets are as the service reports them."""
    words = [
        DocumentWord(content="Supplier", confidence=0.99, span=span(0, 8)),
        DocumentWord(content="shall", confidence=0.97, span=span(9, 5)),
        DocumentWord(content="hold", confidence=0.41, span=span(15, 4)),
        DocumentWord(content="ISO", confidence=0.99, span=span(20, 3)),
        DocumentWord(content="9001", confidence=0.98, span=span(24, 4)),
    ]
    paragraphs = [
        DocumentParagraph(content="Supplier requirements", spans=[span(40, 20)], bounding_regions=[region(1)], role=ParagraphRole.SECTION_HEADING),
        DocumentParagraph(content="Supplier shall hold ISO 9001", spans=[span(0, 28)], bounding_regions=[region(1, 5.0)]),
        DocumentParagraph(content="Item", spans=[span(70, 4)], bounding_regions=[region(1, 9.0)]),  # table cell text, repeated as a paragraph
    ]
    cells = [
        DocumentTableCell(row_index=0, column_index=0, content="Item", spans=[span(70, 4)], bounding_regions=[region(1, 9.0)], kind=DocumentTableCellKind.COLUMN_HEADER),
        DocumentTableCell(row_index=0, column_index=1, content="Value", spans=[span(75, 5)], bounding_regions=[region(1, 12.0)], kind=DocumentTableCellKind.COLUMN_HEADER),
        DocumentTableCell(row_index=1, column_index=0, content="Delivery", spans=[span(81, 8)], bounding_regions=[region(1, 9.0)]),
        DocumentTableCell(row_index=1, column_index=1, content="95%", spans=[span(90, 3)], bounding_regions=[region(1, 12.0)]),
    ]
    page = DocumentPage(page_number=1, spans=[span(0, 100)], width=8.5, height=11.0, unit="inch", words=words)
    return AnalyzeResult(api_version="2024-11-30", model_id="prebuilt-layout", content="", pages=[page], paragraphs=paragraphs, tables=[
        DocumentTable(row_count=2, column_count=2, cells=cells)
    ])


def test_layout_result_keeps_pages_tables_and_measured_word_confidence():
    extracted, confidence_for, tables, roles, notes = normalise_layout(_layout_result(), "pdf")

    assert extracted["engine"] == "azure_di" and extracted["model"] == "prebuilt-layout" and extracted["page_count"] == 1
    page = extracted["pages"][0]
    # Order follows the text: the sentence (offset 0), then the table rows (offset 70+). The heading (offset 40) sits between.
    kinds = [(b["type"], b["text"]) for b in page["blocks"]]
    assert kinds[0] == ("paragraph", "Supplier shall hold ISO 9001")
    assert kinds[1] == ("paragraph", "Supplier requirements")
    assert kinds[2] == ("table_row", "Item | Value") and kinds[3] == ("table_row", "Delivery | 95%")
    assert [t for typ, t in kinds if typ == "paragraph"] == ["Supplier shall hold ISO 9001", "Supplier requirements"]  # cell text is not emitted twice
    # Every block can be traced to its place on the page
    sentence = page["blocks"][0]
    assert sentence["locator"]["page"] == 1 and sentence["locator"]["paragraph"] == 0 and len(sentence["locator"]["polygons"][0]) == 8
    assert sentence["locator"]["azure_size"] == [8.5, 11.0, "inch"]
    row = page["blocks"][3]
    assert row["locator"] == {"kind": "pdf", "page": 1, "table": 0, "row": 1, "polygons": row["locator"]["polygons"], "azure_size": [8.5, 11.0, "inch"]}
    assert row["locator"]["polygons"] and all(len(p) == 8 for p in row["locator"]["polygons"])
    assert roles == {"sectionHeading": 1, "none": 1}
    assert tables[0]["header"] == ["Item", "Value"] and tables[0]["rows"] == [["Item", "Value"], ["Delivery", "95%"]] and tables[0]["pages"] == [1]
    assert notes == []

    # Word confidence is the service's own measurement, for the words of the passage when they can be located
    assert confidence_for(1, "Supplier shall hold ISO 9001") == (pytest.approx((0.99 + 0.97 + 0.41 + 0.99 + 0.98) / 5, abs=1e-4), "passage")
    assert confidence_for(1, "Supplier shall") == (pytest.approx(0.98, abs=1e-4), "passage")
    # Wording that is not on the page falls back to the page's words, and says so
    page_value, basis = confidence_for(1, "A sentence the service never returned")
    assert basis == "page" and page_value == pytest.approx((0.99 + 0.97 + 0.41 + 0.99 + 0.98) / 5, abs=1e-4)
    # A page without words has no confidence to report: None, never an invented number
    assert confidence_for(7, "Supplier shall") is None


def test_paragraphs_without_positions_are_placed_by_their_text_span():
    """Word, Excel and PowerPoint results carry no bounding regions; the page is found from the text span."""
    paragraphs = [
        DocumentParagraph(content="Schedule 2026", spans=[span(0, 13)]),
        DocumentParagraph(content="CNC-01 500 hours", spans=[span(14, 16)]),
        DocumentParagraph(content="Second worksheet", spans=[span(40, 17)]),
    ]
    pages = [
        DocumentPage(page_number=1, spans=[span(0, 35)], width=None, height=None, unit=None, words=[]),
        DocumentPage(page_number=2, spans=[span(35, 30)], width=None, height=None, unit=None, words=[]),
    ]
    extracted, confidence_for, _tables, _roles, _notes = normalise_layout(
        AnalyzeResult(api_version="2024-11-30", model_id="prebuilt-layout", content="", pages=pages, paragraphs=paragraphs), "xlsx"
    )
    assert [b["text"] for b in extracted["pages"][0]["blocks"]] == ["Schedule 2026", "CNC-01 500 hours"]
    assert [b["text"] for b in extracted["pages"][1]["blocks"]] == ["Second worksheet"]
    assert extracted["pages"][0]["blocks"][0]["locator"]["polygons"] == [] and extracted["pages"][0]["ocr_confidence"] is None
    assert confidence_for(1, "Schedule 2026") is None


def _contract_result() -> AnalyzeResult:
    fields = {
        "ContractId": DocumentField(type="string", value_string="PO-2026-0188", confidence=0.97, bounding_regions=[region(1)]),
        "EffectiveDate": DocumentField(type="date", value_date=datetime.date(2026, 3, 1), confidence=0.91),
        "Parties": DocumentField(type="object", confidence=0.88, value_object={
            "Buyer": DocumentField(type="object", confidence=0.9, value_object={
                "Name": DocumentField(type="string", value_string="Buyer Co", confidence=0.95),
                "Alias": DocumentField(type="string", value_string=None, confidence=None),
            }),
        }),
        "ExpirationDate": DocumentField(type="date", value_date=None, confidence=None),  # not found in this document
    }
    return AnalyzeResult(
        api_version="2024-11-30", model_id="prebuilt-contract", content="", pages=[],
        documents=[AnalyzedDocument(doc_type="prebuilt-contract:contract", fields=fields, confidence=0.9)],
    )


def test_contract_fields_come_with_the_services_own_confidence_and_unfound_fields_are_dropped():
    out = normalise_contract(_contract_result())
    assert out["ContractId"] == {"value": "PO-2026-0188", "confidence": 0.97, "page": 1}
    assert out["EffectiveDate"]["value"] == "2026-03-01" and out["EffectiveDate"]["page"] is None
    assert out["Parties"]["value"] == {"Buyer": {"Name": "Buyer Co", "Alias": None}}
    assert "ExpirationDate" not in out
    assert normalise_contract(SimpleNamespace(documents=[])) is None


class _FakePoller:
    def __init__(self, result):
        self._result = result

    def wait(self, timeout=None):
        return None

    def done(self):
        return True

    def result(self):
        return self._result


class _ServiceError(Exception):
    """Shaped like the HttpResponseError the SDK raises: status_code, error.code and message."""

    def __init__(self, status_code=None, code=None, message=""):
        super().__init__(message)
        self.status_code = status_code
        self.error = SimpleNamespace(code=code)
        self.message = message


class _FakeClient:
    """Stands in for DocumentIntelligenceClient: records each request and answers with the next queued result."""

    def __init__(self, results):
        self.results = list(results)
        self.requests: list[tuple[str, object]] = []

    def begin_analyze_document(self, model_id, request, **kwargs):
        self.requests.append((model_id, request))
        out = self.results.pop(0)
        if isinstance(out, Exception):
            raise out
        return _FakePoller(out)


def _small_pdf(tmp_path):
    doc = pymupdf.open()
    doc.new_page().insert_text((60, 72), "Request for Quotation. The Supplier shall hold ISO 9001.")
    doc.new_page().insert_text((60, 72), "The Supplier shall sustain a production capacity of 1,000 units per month.")
    path = tmp_path / "Tender.pdf"
    doc.save(str(path))
    doc.close()
    return path


def test_reader_runs_the_models_the_plan_names_and_records_what_was_used(tmp_path):
    path = _small_pdf(tmp_path)
    client = _FakeClient([_layout_result(), _contract_result()])
    reader = AzureDocumentReader(ENDPOINT, KEY, client=client)

    result = reader.read(path, "Tender.pdf", "procurement")

    assert [m for m, _r in client.requests] == ["prebuilt-layout", "prebuilt-contract"]
    body = client.requests[0][1]
    assert type(body).__name__ == "AnalyzeDocumentRequest" and bytes(body.bytes_source).startswith(b"%PDF")
    assert isinstance(result, ReadResult)
    st = result.structure
    assert st["engine"] == "azure_di" and st["models_used"] == ["prebuilt-layout", "prebuilt-contract"] and st["api_version"] == "2024-11-30"
    assert st["key_fields"]["ContractId"]["confidence"] == 0.97  # the service's reading confidence, kept as its own number
    assert st["ocr_confidence"]["words"] == 5 and st["ocr_confidence"]["pages"] == 1 and st["ocr_confidence"]["min"] == pytest.approx(0.868, abs=1e-3)
    assert callable(result.confidence_for) and result.confidence_for(1, "Supplier shall hold ISO 9001")[1] == "passage"
    assert "fallback" not in st
    assert result.extracted["engine"] == "azure_di"


def test_evidence_pdf_does_not_run_the_contract_model(tmp_path):
    client = _FakeClient([_layout_result()])
    result = AzureDocumentReader(ENDPOINT, KEY, client=client).read(_small_pdf(tmp_path), "Certificate.pdf", "evidence")
    assert [m for m, _r in client.requests] == ["prebuilt-layout"]
    assert result.structure["key_fields"] is None


def test_service_failure_falls_back_to_the_local_reader_and_says_so_without_leaking_the_key(tmp_path):
    path = _small_pdf(tmp_path)
    rejected = _ServiceError(401, "401", "Access denied due to invalid subscription key or wrong API endpoint.")
    reader = AzureDocumentReader(ENDPOINT, KEY, client=_FakeClient([rejected]))
    result = reader.read(path, "Tender.pdf", "procurement")

    assert result.extracted["engine"] == "local" and result.structure["engine"] == "local"
    assert "rejected the credentials" in result.structure["fallback"]["reason"]
    assert result.structure["fallback"]["label"] in result.structure["notes"]
    assert "Supplier shall hold ISO 9001" in result.extracted["pages"][0]["text"]
    # Every message the adapter produces is safe to show
    for text in (result.structure["fallback"]["reason"], result.structure["fallback"]["label"], *result.structure["notes"]):
        assert KEY not in text and ENDPOINT not in text

    unreachable = _ServiceError(None, None, "")  # a network error carries no HTTP status
    reader = AzureDocumentReader(ENDPOINT, KEY, client=_FakeClient([unreachable]))
    result = reader.read(path, "Tender.pdf", "procurement")
    assert "could not be reached" in result.structure["fallback"]["reason"] and KEY not in result.structure["fallback"]["reason"]

    # A result with no pages is a failed read, never an empty document that looks processed
    empty = AnalyzeResult(api_version="2024-11-30", model_id="prebuilt-layout", content="", pages=[], paragraphs=[])
    reader = AzureDocumentReader(ENDPOINT, KEY, client=_FakeClient([empty]))
    result = reader.read(path, "Tender.pdf", "procurement")
    assert result.extracted["engine"] == "local" and "returned no pages" in result.structure["fallback"]["reason"]

    limited = _ServiceError(429, "TooManyRequests", "")
    reader = AzureDocumentReader(ENDPOINT, KEY, client=_FakeClient([limited]))
    result = reader.read(path, "Tender.pdf", "procurement")
    assert "limiting requests" in result.structure["fallback"]["reason"]

    # A failure of the second model keeps the first model's reading and records the failure
    reader = AzureDocumentReader(ENDPOINT, KEY, client=_FakeClient([_layout_result(), _ServiceError(500, None, "boom\nstack")]))
    result = reader.read(path, "Tender.pdf", "procurement")
    assert result.structure["engine"] == "azure_di" and result.structure["key_fields"] is None
    assert len(result.structure["notes"]) == 1 and "prebuilt-contract" in result.structure["notes"][0] and "boom" in result.structure["notes"][0]


def test_timeout_is_reported_not_guessed():
    class _NeverDone(_FakePoller):
        def done(self):
            return False

    client = SimpleNamespace(begin_analyze_document=lambda *a, **k: _NeverDone(None))
    with pytest.raises(AzureReadError, match="did not finish within 7 seconds"):
        AzureDocumentReader(ENDPOINT, KEY, timeout_seconds=7, client=client)._analyze("prebuilt-layout", b"%PDF")


def test_errors_from_the_service_are_raised_when_called_directly():
    with pytest.raises(AzureReadError) as info:
        AzureDocumentReader(ENDPOINT, KEY, client=_FakeClient([_ServiceError(400, "InvalidRequest", "Bad request.")]))._analyze(
            "prebuilt-layout", b"x"
        )
    assert "HTTP 400" in str(info.value) and "InvalidRequest" in str(info.value) and KEY not in str(info.value)


def test_merge_workbook_keeps_cell_references_and_takes_headings_from_the_service(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Machines"
    ws.append(["Planned maintenance schedule 2026"])
    ws.append(["Asset ID", "Machine", "Service interval"])
    ws.append(["CNC-01", "5-axis vertical machining centre", "500 hours"])
    ws.append(["LAT-01", "CNC lathe with live tooling", "1,000 hours"])
    path = tmp_path / "Schedule.xlsx"
    wb.save(str(path))

    paragraphs = [
        DocumentParagraph(content="Planned maintenance schedule 2026", spans=[span(0, 31)], role=ParagraphRole.TITLE),
        DocumentParagraph(content="Asset ID Machine Service interval", spans=[span(32, 33)], role=ParagraphRole.SECTION_HEADING),
        DocumentParagraph(content="CNC-01 5-axis vertical machining centre 500 hours", spans=[span(66, 44)]),
    ]
    page = DocumentPage(page_number=1, spans=[span(0, 140)], width=None, height=None, unit=None, words=[])
    extracted, _conf, _t, _r, _n = normalise_layout(
        AnalyzeResult(api_version="2024-11-30", model_id="prebuilt-layout", content="", pages=[page], paragraphs=paragraphs), "xlsx"
    )
    merged = merge_workbook(extracted, path)

    assert extracted["engine"] == "azure_di" and extracted["model"] == "prebuilt-layout"
    assert [s["name"] for s in merged["worksheets"]] == ["Machines"]
    assert merged["headings"] == [{"page": 1, "sheet": "Machines", "headings": [{"row": 1, "text": "Planned maintenance schedule 2026", "role": "title"}]}]
    rows = extracted["pages"][0]["blocks"]
    assert [b["type"] for b in rows] == ["sheet_text", "sheet_header", "sheet_row", "sheet_row"]
    assert rows[2]["locator"] == {"kind": "xlsx", "page": 1, "sheet": "Machines", "row": 3, "cells": "A3:C3"}
    # The service found a title on row 1, so the rows below it are labelled with it
    assert rows[2]["section"] == "Planned maintenance schedule 2026" and rows[0]["section"] == "Machines"
    # A workbook the local reader cannot open contributes no rows
    broken = tmp_path / "Broken.xlsx"
    broken.write_bytes(b"not a workbook")
    empty = {"pages": [], "meta": {}, "structure": {}}
    assert merge_workbook(empty, broken) == {"headings": [], "worksheets": []}


# ---------------------------------------------------------------- Excel workbooks


def _workbook(tmp_path):
    wb = Workbook()
    about = wb.active
    about.title = "About"
    about.append(["Planned maintenance schedule 2026"])
    about.append(["TepatTek Precision (synthetic company)."])
    ws = wb.create_sheet("Machines")
    ws.append(["Asset ID", "Machine", "Service interval", "Last service", "Overdue?"])
    ws.append(["CNC-01", "5-axis vertical machining centre", 500, datetime.date(2026, 11, 2), False])
    ws.append(["LAT-01", "CNC lathe with live tooling", 1000.0, datetime.datetime(2026, 10, 30, 8, 30), True])
    ws.append([None, None, None])
    ws.append(["GRD-01", None, "500 hours", None, None])  # a gap in the middle of the row
    log = wb.create_sheet("Service log")
    log.append(["Date", "Work done", "Hours"])
    log.append([datetime.date(2026, 11, 10), "500-hour service", 6])
    path = tmp_path / "Maintenance-Schedule.xlsx"
    wb.save(str(path))
    return path


def test_workbook_rows_keep_their_worksheet_row_and_cell_references(tmp_path):
    path = _workbook(tmp_path)
    extracted = read_workbook(path)

    assert extracted["kind"] == "xlsx" and extracted["engine"] == "local" and extracted["model"] == "openpyxl"
    assert [p["sheet"] for p in extracted["pages"]] == ["About", "Machines", "Service log"]  # one page unit per worksheet
    assert [s["data_rows"] for s in extracted["structure"]["worksheets"]] == [0, 3, 1]

    about, machines, log = extracted["pages"]
    assert [b["type"] for b in about["blocks"]] == ["sheet_text", "sheet_text"]  # single-column sheet reads as prose
    assert about["blocks"][1]["locator"] == {"kind": "xlsx", "page": 1, "sheet": "About", "row": 2, "cells": "A2"}

    header, first, second, fourth = machines["blocks"]
    assert header["type"] == "sheet_header" and header["cells"] == "A1:E1" and header["row"] == 1
    assert first["type"] == "sheet_row" and first["text"] == (
        "Asset ID: CNC-01 | Machine: 5-axis vertical machining centre | Service interval: 500 | Last service: 2026-11-02 | Overdue?: No"
    )
    assert first["locator"] == {"kind": "xlsx", "page": 2, "sheet": "Machines", "row": 2, "cells": "A2:E2"}
    assert first["context"] == "Asset ID | Machine | Service interval | Last service | Overdue?"
    # Dates, times, integers and booleans are written out as a person reads them
    assert "Last service: 2026-10-30T08:30:00 | Overdue?: Yes" in second["text"]
    assert second["values"][2] == "1000"
    # The empty row is skipped, and a real row number is kept even when cells are missing
    assert fourth["row"] == 5 and fourth["cells"] == "A5:C5" and fourth["text"] == "Asset ID: GRD-01 | Service interval: 500 hours"
    assert log["blocks"][1]["text"] == "Date: 2026-11-10 | Work done: 500-hour service | Hours: 6"

    # The viewer's rows and the locator a passage gets agree with each other
    view = sheet_view(path, 2)
    assert view["sheet"] == "Machines" and view["columns"] == ["Asset ID", "Machine", "Service interval", "Last service", "Overdue?"]
    assert [(r["row"], r["cells"]) for r in view["rows"]] == [(1, "A1:E1"), (2, "A2:E2"), (3, "A3:E3"), (5, "A5:C5")]
    assert locator_for_text(extracted, 2, "Service interval: 500") == {"kind": "xlsx", "page": 2, "sheet": "Machines", "row": 2, "cells": "A2:E2"}
    assert describe_locator(locator_for_text(extracted, 2, "Service interval: 500")) == "Sheet 'Machines', row 2 (A2:E2)"
    assert describe_locator(locator_for_text(extracted, 1, "synthetic company")) == "Sheet 'About', row 2 (A2)"


def test_workbook_that_cannot_be_read_is_reported_in_plain_words(tmp_path):
    broken = tmp_path / "Broken.xlsx"
    broken.write_bytes(b"PK\x03\x04 definitely not a spreadsheet")
    with pytest.raises(WorkbookError, match="could not be opened"):
        read_workbook(broken)
    empty = tmp_path / "Empty.xlsx"
    Workbook().save(str(empty))
    with pytest.raises(WorkbookError, match="No values were found"):
        read_workbook(empty)
    with pytest.raises(WorkbookError, match="does not exist"):
        sheet_view(_workbook(tmp_path), 9)


def test_local_reader_reads_workbooks_and_reports_no_confidence(tmp_path):
    result = LocalDocumentReader().read(_workbook(tmp_path), "Maintenance-Schedule.xlsx", "evidence")
    assert result.extracted["page_count"] == 3
    assert result.structure["engine"] == "local" and result.structure["model"] == "openpyxl"
    # The local reader does not measure anything about the words: it reports no confidence rather than a number
    assert result.confidence_for is None and result.structure["ocr_confidence"] is None and result.structure["key_fields"] is None


# ---------------------------------------------------------------- the local reader


def test_local_pdf_keeps_paragraphs_and_rejects_scans_with_an_explanation(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((60, 72), "2.1 Supplier requirements")  # set close to the line below it, as real PDFs often are
    page.insert_textbox(pymupdf.Rect(60, 84, 330, 150), "The Supplier shall hold a valid ISO 9001 certificate issued by an accredited certification body.")  # wraps over three lines
    page.insert_textbox(pymupdf.Rect(60, 160, 500, 190), "Certificate number MY-QMS-0142-2024. Issue date 15 August 2024.")
    path = tmp_path / "Tender.pdf"
    doc.save(str(path))
    doc.close()
    result = LocalDocumentReader().read(path, "Tender.pdf", "procurement")
    blocks = result.extracted["pages"][0]["blocks"]
    assert result.extracted["engine"] == "local" and result.extracted["model"] == "pymupdf" and result.extracted["page_count"] == 1
    heading = next(b for b in blocks if b["text"].startswith("2.1 Supplier requirements"))
    sentence = next(b for b in blocks if "shall hold a valid ISO 9001" in b["text"])
    assert heading["section"] == "2.1 Supplier requirements"  # a numbered heading labels the passages after it
    assert sentence["section"] == "2.1 Supplier requirements" and sentence["paragraph"] > heading["paragraph"]
    assert sentence["locator"] == {"kind": "pdf", "page": 1, "paragraph": sentence["paragraph"], "bbox": sentence["locator"]["bbox"]}
    assert len(sentence["locator"]["bbox"]) == 4 and 0 < sentence["locator"]["bbox"][1] < heading["locator"]["bbox"][1] + 60  # where it sits on the page
    assert len(sentence["text"]) == len("The Supplier shall hold a valid ISO 9001 certificate issued by an accredited certification body.")  # one passage, not one per printed line
    assert any("MY-QMS-0142-2024" in b["text"] and b is not sentence for b in blocks)  # and the next passage is not merged into it
    assert result.structure["ocr_confidence"] is None and result.confidence_for is None

    scan = pymupdf.open()
    pix = pymupdf.open(str(path))[0].get_pixmap(dpi=72)
    img = scan.new_page()
    img.insert_image(img.rect, pixmap=pix)
    scan_path = tmp_path / "Scan.pdf"
    scan.save(str(scan_path))
    scan.close()
    with pytest.raises(DocumentReadError, match="No text layer.*connect Azure AI Document Intelligence"):
        LocalDocumentReader().read(scan_path, "Scan.pdf", "evidence")


def test_local_reader_reads_word_files_by_paragraph_and_table(tmp_path):
    import docx

    d = docx.Document()
    d.add_heading("Inspection and Test Procedure QP-08", level=1)
    d.add_paragraph("This procedure sets out incoming, in-process and final inspection.")
    table = d.add_table(rows=2, cols=3)
    for row, values in zip(table.rows, (["Instrument", "Interval", "Next due"], ["Vernier calipers", "12 months", "2027-03-03"])):
        for cell, value in zip(row.cells, values):
            cell.text = value
    path = tmp_path / "QP-08.docx"
    d.save(str(path))

    result = LocalDocumentReader().read(path, "QP-08.docx", "evidence")
    blocks = result.extracted["pages"][0]["blocks"]
    # Word only paginates when printing, so the reference is the paragraph or the table row
    assert result.extracted["page_count"] is None and result.extracted["pages"][0]["page"] is None
    assert [(b["type"], b["locator"]) for b in blocks] == [
        ("paragraph", {"kind": "docx", "paragraph": 1}),
        ("paragraph", {"kind": "docx", "paragraph": 2}),
        ("table_row", {"kind": "docx", "table": 0, "row": 0}),
        ("table_row", {"kind": "docx", "table": 0, "row": 1}),
    ]
    assert blocks[1]["section"] == "Inspection and Test Procedure QP-08"
    assert blocks[3]["text"] == "Vernier calipers | 12 months | 2027-03-03"
    assert result.structure["tables"] == [{"index": 0, "rows": 2}]
    # In words, paragraphs and table rows are counted from 1, the way a person reads them; the locator counts from 0
    assert describe_locator(blocks[0]["locator"]) == "paragraph 2"
    assert describe_locator({"kind": "docx", "paragraphs": [1, 2, 3]}) == "paragraphs 2–4"
    assert describe_locator(blocks[2]["locator"]) == "table 1, row 1" and describe_locator(blocks[3]["locator"]) == "table 1, row 2"
    assert describe_locator({"kind": "docx", "paragraph": 0}) == "paragraph 1"


def test_local_reader_refuses_what_it_cannot_read(tmp_path):
    photo = tmp_path / "Certificate.png"
    pymupdf.open(str(_small_pdf(tmp_path)))[0].get_pixmap(dpi=36).save(str(photo))
    with pytest.raises(DocumentReadError, match="Photos and scans need Azure AI Document Intelligence, which is not connected"):
        LocalDocumentReader().read(photo, "Certificate.png", "evidence")
    other = tmp_path / "Drawing.dwg"
    other.write_bytes(b"AC1027")
    with pytest.raises(DocumentReadError):
        LocalDocumentReader().read(other, "Drawing.dwg", "evidence")
