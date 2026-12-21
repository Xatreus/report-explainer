import json
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app import create_app
from brief import analyze, context
from document_pipeline import MAX_BYTES, InputError, read_report
from document_store import DocumentStore
from retrieval_eval import evaluate_dataset, ndcg_at_k

HEADERS = {"X-Report-Client": "1"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SEMANTIC_SEARCH", "false")
    return TestClient(
        create_app(tmp_path / "library.db"),
        base_url="http://localhost",
        headers=HEADERS,
    )


def add(client, name, content, save=False):
    return client.post(
        "/api/import?save=" + str(save).lower(),
        headers={"X-Report-Name": name},
        content=content,
    )


def pdf(encrypted=False):
    writer = PdfWriter()
    writer.add_blank_page(width=320, height=240)
    page = writer.add_blank_page(width=320, height=240)
    font = DictionaryObject(
        {
            NameObject(k): NameObject(v)
            for k, v in [
                ("/Type", "/Font"),
                ("/Subtype", "/Type1"),
                ("/BaseFont", "/Helvetica"),
            ]
        }
    )
    page["/Resources"][NameObject("/Font")] = DictionaryObject(
        {NameObject("/F1"): font}
    )
    stream = DecodedStreamObject()
    stream.set_data(
        b"BT /F1 12 Tf 10 200 Td (Revenue: USD 12 million in Q1 2026.) Tj ET"
    )
    page[NameObject("/Contents")] = stream
    if encrypted:
        writer.encrypt("test")
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def test_pdf_upload_to_question_preserves_page(client):
    added = add(client, "quarterly.pdf", pdf()).json()
    assert added["unreadable_pages"] == [1]
    payload = {"ids": [added["id"]], "question": "How much revenue?"}
    r = client.post("/api/read", json=payload).json()
    assert not r["generated"] and "12 million" in r["items"][0]["text"]
    assert r["sources"][0]["page_start"] == 2
    assert r["sources"][0]["id"] == r["items"][0]["source_id"]
    assert add(client, "locked.pdf", pdf(True)).status_code == 422


@pytest.mark.parametrize(
    "name,raw",
    [
        ("bad.pdf", b"%PDF-broken"),
        ("bad.txt", b"\xff"),
        ("empty.txt", b" "),
        ("bad.txt", b"binary\0"),
        ("../bad.txt", b"test"),
        ("test.js", b"script"),
    ],
)
def test_bad_files(client, name, raw):
    response = add(client, name, raw)
    assert response.status_code == 422
    assert len(client.get("/api/library").json()["docs"]) == 2


def test_limits_and_origin(client):
    with pytest.raises(InputError):
        read_report("big.txt", b"x" * (MAX_BYTES + 1))
    assert (
        client.get(
            "/api/library", headers={"Origin": "https://other.invalid"}
        ).status_code
        == 403
    )
    assert (
        client.get("/api/library", headers={"Host": "other.invalid"}).status_code == 400
    )
    assert (
        client.get("/api/library", headers={"x-report-client": "0"}).status_code == 403
    )
    assert client.get("/.env").status_code == 404
    assert (
        "frame-ancestors 'none'" in client.get("/").headers["content-security-policy"]
    )
    response = client.post(
        "/api/read", json={"ids": [], "providers": [{"key": "secret-value"}]}
    )
    assert response.status_code == 422 and "secret-value" not in response.text


def test_local_library_lifecycle(client):
    added = add(client, "report.txt", "Nothing substantial here.").json()
    store = client.app.state.library.disk
    assert not store.list_documents()
    saved = add(client, "report.txt", "Nothing substantial here.", True).json()
    assert added["id"] == saved["id"]
    assert add(client, "copy.txt", "Nothing substantial here.", True).json()[
        "duplicate"
    ]
    assert len(store.list_documents()) == 1
    did = saved["id"]
    assert (
        client.post(
            "/api/read", json={"ids": [did], "question": "What is revenue?"}
        ).json()["items"]
        == []
    )
    assert client.get(f"/api/compare/{did}/{did}").status_code == 422
    assert client.delete("/api/reports/" + did).status_code == 200
    assert not store.passages()
    assert client.get("/api/reports/" + did).status_code == 404
    assert client.post("/api/read", json={"ids": [did]}).status_code == 404


def test_samples_and_comparison(client):
    newest, oldest = client.get("/api/library").json()["docs"]
    assert client.delete("/api/reports/" + newest["id"]).status_code == 409
    diff = client.get(f"/api/compare/{oldest['id']}/{newest['id']}").json()
    metrics = {m["name"]: m for m in diff["shared_metrics"]}
    assert len(metrics) == 3
    assert metrics["Revenue"]["absolute_change"] == 700000
    assert metrics["Online conversion rate"]["absolute_change"] == pytest.approx(0.2)
    assert metrics["Operating expenses"]["later_source"].startswith(newest["id"])
    assert metrics["Revenue"]["earlier_source"].startswith(oldest["id"])


def test_local_unicode_and_offline_degradation(tmp_path):
    class Broken:
        def encode(self, *args, **kwargs):
            raise OSError("offline")

    store = DocumentStore(tmp_path / "library.db", embedding_model=Broken())
    did = store.ingest("currency.txt", "تم تسجيل الإيرادات والنتائج.")["id"]
    assert store.search("الإيرادات؟", rerank=False)[0]["document_id"] == did
    assert not store.search("notfound")
    assert not store.search("الإيرادات", document_ids=[])
    assert store.passages([did], embeddings=True)[0]["embedding_json"] == json.dumps([])


def test_long_report_sampling_and_limits():
    rows = [{"id": str(i), "text": "A" * 2000} for i in range(101)]
    sampled = context(rows)
    assert sampled[-1]["id"] == "100"
    assert sum(len(r["text"]) for r in sampled) <= 14000
    assert analyze([{"id": "a", "text": "Costs: 17 unknown units."}])["metrics"] == []


def test_duplicate_relevance_and_missing_runs():
    assert ndcg_at_k(["a", "a"], {"a": 1}, 2) == 1
    assert (
        evaluate_dataset({"q1": ["a"]}, {"q1": {"a": 1}, "q2": {"b": 1}})["mrr"] == 0.5
    )


def test_removed_report_invalidates_its_chat(client):
    text = "Atlas revenue was USD 43 million."
    did = add(client, "atlas.txt", text).json()["id"]
    body = {"ids": [did], "question": "Atlas revenue", "remember": True}
    key = client.post("/api/read", json=body).json()["conversation_id"]
    assert key
    assert client.delete("/api/reports/" + did).is_success
    assert add(client, "atlas.txt", text).json()["id"] == did
    assert (
        client.post("/api/read", json=body | {"conversation_id": key}).status_code
        == 409
    )
