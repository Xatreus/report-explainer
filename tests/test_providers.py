import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import create_app
from providers import PRESETS, Choice, routes

ORDER = ("groq", "gemini", "zai", "cloudflare", "openrouter")


@pytest.fixture
def setup(tmp_path, monkeypatch):
    for pid in PRESETS:
        monkeypatch.delenv(pid.upper() + "_API_KEY", raising=False)
        monkeypatch.delenv(pid.upper() + "_MODEL", raising=False)
    monkeypatch.setenv("SEMANTIC_SEARCH", "false")
    c = TestClient(
        create_app(tmp_path / "temp.db"),
        base_url="http://localhost",
        headers={"X-Report-Client": "1"},
    )
    docs = c.get("/api/library").json()["docs"]
    choices = [
        {
            "id": pid,
            "key": "fake-key-for-" + pid,
            "account": "a" * 32 if pid == "cloudflare" else "",
        }
        for pid in ORDER
    ]
    return c, {"ids": [docs[0]["id"]], "providers": choices, "question": "Revenue"}


def transport(monkeypatch, handler):
    original = httpx.AsyncClient

    def build(**kw):
        assert not kw["follow_redirects"] and not kw["trust_env"]
        return original(**kw, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(httpx, "AsyncClient", build)


def reply(data):
    return httpx.Response(
        200, json={"choices": [{"message": {"content": json.dumps(data)}}]}
    )


def test_five_route_chain_and_exact_citations(setup, monkeypatch):
    client, payload = setup
    calls = []

    def handler(req):
        pid = ORDER[len(calls)]
        calls.append(pid)
        assert (
            req.url.scheme == "https"
            and req.url.host == httpx.URL(PRESETS[pid].url).host
        )
        assert req.headers["Authorization"] == "Bearer fake-key-for-" + pid
        assert b"fake-key" not in req.content
        body = json.loads(req.content)
        assert body["model"] == PRESETS[pid].model
        if pid == "groq":
            return httpx.Response(429, text="never forward this")
        if pid == "gemini":
            raise httpx.ReadTimeout("sensitive upstream detail")
        if pid == "zai":
            return httpx.Response(503)
        if pid == "cloudflare":
            assert "/accounts/" + "a" * 32 + "/ai/v1/" in req.url.path
            return reply({"items": [{"text": "Incorrect", "source_id": "invented"}]})
        return reply(
            {
                "items": [
                    {
                        "text": "Revenue reached USD 13.1 million.",
                        "source_id": payload["ids"][0] + ":S3",
                    }
                ]
            }
        )

    transport(monkeypatch, handler)
    r = client.post("/api/read", json=payload)
    assert tuple(calls) == ORDER
    assert r.json()["generated"] and r.json()["attempts"][-1]["status"] == "Completed"
    assert all(
        secret not in r.text for secret in ["never forward", "sensitive", "fake-key"]
    )


def test_personal_key_stays_in_environment(setup, monkeypatch):
    client, payload = setup
    monkeypatch.setenv("GROQ_API_KEY", "test-private-key")
    listing = client.get("/api/library")
    assert listing.json()["providers"][0]["configured"]
    assert "test-private-key" not in listing.text
    assert "test-private-key" not in repr(list(routes([Choice(id="groq")])))
    assert not list(routes([Choice(id="unknown", key="abcdefghi")]))
    assert not list(
        routes([Choice(id="cloudflare", account="../key", key="abcdefghi")])
    )
    assert not list(routes([Choice(id="openai", key="abcdefghi", model="test")]))
    monkeypatch.setenv("OPENAI_BASE_URL", "http://example.org")
    monkeypatch.setenv("OPENAI_API_KEY", "custom-key")
    assert not list(routes([Choice(id="openai", model="test")]))
    monkeypatch.setenv("OPENAI_BASE_URL", "http://localhost:11434/v1")
    assert list(routes([Choice(id="openai", model="test")]))[0].url.endswith(
        "/v1/chat/completions"
    )


@pytest.mark.parametrize(
    "bad", ["empty", "wrong-number", "bad-json", "no-redirect", "too-large", "auth"]
)
def test_local_rescue_and_no_unselected_routes(setup, monkeypatch, bad):
    client, payload = setup
    payload["providers"] = [payload["providers"][0]] * 2
    calls = []

    def handler(req):
        calls.append(req.url.host)
        if bad == "bad-json":
            return httpx.Response(200, text="{")
        if bad == "no-redirect":
            return httpx.Response(307, headers={"location": "https://example.org"})
        if bad == "too-large":
            return httpx.Response(200, content=b"a" * 130000)
        if bad == "auth":
            return httpx.Response(401, text="fake-key")
        if bad == "empty":
            return reply({"items": []})
        return reply(
            {
                "items": [
                    {
                        "text": "Revenue was 900 million",
                        "source_id": payload["ids"][0] + ":S3",
                    }
                ]
            }
        )

    transport(monkeypatch, handler)
    result = client.post("/api/read", json=payload).json()
    assert calls == ["api.groq.com"]
    assert not result["generated"] and result["items"]
    assert "fake-key" not in str(result)


def test_no_external_call_when_local_or_no_hits(setup, monkeypatch):
    client, payload = setup
    transport(monkeypatch, lambda req: pytest.fail("unexpected outbound request"))
    assert client.post("/api/read", json={**payload, "providers": []}).json()["items"]
    assert not client.post(
        "/api/read", json={**payload, "question": "volcanoes"}
    ).json()["items"]


def test_analyst_stays_in_scope_and_reviews(setup, monkeypatch):
    client, payload = setup
    calls = []

    def handler(req):
        body = json.loads(json.loads(req.content)["messages"][1]["content"])
        assert all(
            s["id"].startswith(payload["ids"][0] + ":") for s in body["evidence"]
        )
        calls.append(body)
        if len(calls) == 1:
            return reply({"query": "supplier"})
        if len(calls) == 2:
            return reply({"query": ""})
        return reply(
            {
                "items": [
                    {
                        "text": "Supplier concentration matters.",
                        "source_id": payload["ids"][0] + ":S4",
                    }
                ]
            }
        )

    transport(monkeypatch, handler)
    result = client.post("/api/read", json={**payload, "analyst": True}).json()
    assert result["generated"] and result["trace"][1]["query"] == "supplier"
    assert "draft" in calls[-1] and len(calls) == 4


def test_history_reaches_every_analyst_stage_and_backup(setup, monkeypatch):
    client, payload = setup
    calls = []

    def handler(req):
        body = json.loads(json.loads(req.content)["messages"][1]["content"])
        calls.append(body)
        if len(calls) == 2:
            return httpx.Response(429)
        if "short search phrase" in req.content.decode():
            return reply({"query": ""})
        return reply(
            {
                "items": [
                    {"text": "Revenue grew.", "source_id": body["evidence"][0]["id"]}
                ]
            }
        )

    transport(monkeypatch, handler)
    key = client.post("/api/read", json=payload | {"remember": True}).json()[
        "conversation_id"
    ]
    assert key
    follow = payload | {
        "question": "What about it?",
        "conversation_id": key,
        "analyst": True,
    }
    result = client.post("/api/read", json=follow).json()
    assert result["generated"] and result["conversation_id"] == key
    assert len(calls) == 5
    assert all(
        body["history"] == [{"question": "Revenue", "answer": "Revenue grew."}]
        for body in calls[1:]
    )
    assert calls[1] == calls[2]
    assert client.post("/api/read", json=follow | {"providers": []}).status_code == 409
    assert client.post("/api/read", json=follow | {"ids": ["other"]}).status_code == 409
    assert client.post("/api/forget", json={"conversation_id": key}).is_success
    assert client.post("/api/read", json=follow).status_code == 409
