"""Local, single-user Report Explainer server. Run with python app.py."""

from __future__ import annotations

import os
import re
import sqlite3
import threading
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from analysis_agent import explain, run_report_agent
from analytics import (
    compare_report_analyses,
    match_semantic_risks,
    match_semantic_risks_with_embeddings,
)
from brief import analyze, context, local_answer
from conversations import ConversationId, Conversations, Forget
from document_pipeline import MAX_BYTES, InputError, read_report
from document_store import DocumentStore
from providers import Choice, catalog, fallback

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env", interpolate=False)


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    ids: list[str] = Field(min_length=1, max_length=20)
    providers: list[Choice] = Field(default_factory=list, max_length=6)
    question: str = Field("", max_length=1000)
    remember: bool = False
    conversation_id: ConversationId | None = None
    language: Literal["English", "Hindi", "Arabic", "Urdu"] = "English"
    audience: Literal[
        "General reader", "Student", "Business leader", "Technical reader", "Researcher"
    ] = "General reader"
    depth: Literal["Quick", "Balanced", "Detailed"] = "Balanced"
    limit: int = Field(5, ge=1, le=12)
    rerank: bool = False
    analyst: bool = False
    steps: int = Field(2, ge=1, le=4)


class Library:
    def __init__(self, path):
        self.disk = DocumentStore(path)
        self.temp = DocumentStore(":memory:")
        # The samples and previews must not cause a model download on launch.
        self.temp.semantic = False
        self.samples = set()
        self.lock = threading.RLock()
        self.chats = Conversations()
        for q in (1, 2):
            file = ROOT / "sample_reports" / f"northstar_q{q}.txt"
            did = self.temp.ingest(file.name, file.read_text(encoding="utf-8"))["id"]
            if self.disk.get_document(did):
                self.temp.delete_document(did)
            else:
                self.samples.add(did)

    def documents(self):
        with self.lock:
            docs = []
            for store in (self.disk, self.temp):
                for row in store.list_documents():
                    row.pop("analysis_json", None)
                    row["kind"] = (
                        "sample"
                        if row["id"] in self.samples
                        else "temporary"
                        if store.memory
                        else "saved"
                    )
                    docs.append(row)
            return sorted(
                docs,
                key=lambda d: (d["kind"] != "sample", d["uploaded_at"]),
                reverse=True,
            )

    def add(self, name, raw, save):
        text, pages = read_report(name, raw)
        with self.lock:
            store = self.disk if save else self.temp
            if not save:
                store.semantic = self.disk.semantic
                if self.disk._embedding_model is not None:
                    store._embedding_model = self.disk._embedding_model
            result = store.ingest(name, text, pages)
            other = self.temp if save else self.disk
            did = result["id"]
            if other.get_document(did):
                if save and did not in self.samples:
                    other.delete_document(did)
                else:
                    if not result["duplicate"]:
                        store.delete_document(did)
                    result.update(
                        duplicate=True, file_name=other.get_document(did)["file_name"]
                    )
            result["unreadable_pages"] = [
                p["page"] for p in pages or [] if not p["text"]
            ]
            return result

    def passages(self, ids, embeddings=False):
        with self.lock:
            rows = self.disk.passages(ids, embeddings=embeddings) + self.temp.passages(
                ids, embeddings=embeddings
            )
            if {r["document_id"] for r in rows} != set(ids):
                raise HTTPException(
                    404, "Report no longer available. Refresh your library."
                )
            return rows


def create_app(path=None):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    library = Library(
        path or os.getenv("REPORT_DB_PATH") or ROOT / "data/report_explainer.db"
    )
    app.state.library = library

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        headers = request.headers
        if request.url.path.startswith("/api/"):
            origin = headers.get("origin")
            if (
                headers.get("x-report-client") != "1"
                or (
                    origin and origin != f"{request.url.scheme}://{headers.get('host')}"
                )
                or headers.get("sec-fetch-site", "same-origin")
                not in ("same-origin", "none")
            ):
                return JSONResponse(
                    {"detail": "Open the app directly on localhost."}, 403
                )
            if request.method == "POST":
                size = headers.get("content-length", "")
                limit = MAX_BYTES if request.url.path == "/api/import" else 32000
                if (
                    not size.isdecimal()
                    or len(size) > 10
                    or int(size) > limit
                    or "transfer-encoding" in headers
                ):
                    return JSONResponse(
                        {
                            "detail": "Request too large. Each report must be 12 MB or smaller."
                        },
                        413,
                    )
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "X-Frame-Options": "DENY",
                "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
            }
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse(
            {"detail": "Check the selected reports, settings and question length."}, 422
        )

    @app.exception_handler(InputError)
    async def invalid_file(request, exc):
        return JSONResponse({"detail": str(exc)}, 422)

    @app.exception_handler(sqlite3.Error)
    async def storage_error(request, exc):
        return JSONResponse(
            {
                "detail": "Could not access the report library. Check disk space and permissions."
            },
            503,
        )

    @app.get("/api/library")
    def listing():
        return {
            "docs": library.documents(),
            "providers": catalog(),
            "semantic": library.disk.semantic,
        }

    @app.post("/api/import")
    async def upload(request: Request, save: bool = False):
        from urllib.parse import unquote

        name = unquote(request.headers.get("x-report-name", ""))
        if (
            not name.strip()
            or len(name) > 180
            or re.search(r"[/\\\x00-\x1f\u202a-\u202e]", name)
        ):
            raise InputError(
                "Choose a shorter filename without folders or control characters."
            )
        return await run_in_threadpool(library.add, name, await request.body(), save)

    @app.delete("/api/reports/{did}")
    def remove(did: str):
        with library.lock:
            if did in library.samples:
                raise HTTPException(409, "Built-in examples are read-only.")
            if not (
                library.disk.delete_document(did) or library.temp.delete_document(did)
            ):
                raise HTTPException(404, "This report was already removed.")
            # Invalidate pending writes as well as stored answers about this report.
            library.chats.remove_report(did)
        return {"removed": True}

    @app.get("/api/reports/{did}")
    def read(did: str):
        rows = library.passages([did])
        return {"brief": analyze(rows), "sources": rows}

    @app.post("/api/insights")
    def insights(options: Selection):
        """Return only extracted items and their source passages, without a remote call."""
        result = []
        for did in dict.fromkeys(options.ids):
            rows = library.passages([did])
            brief = analyze(rows)
            groups = {key: brief[key] for key in ("metrics", "risks", "entities")}
            ids = {item["source_id"] for group in groups.values() for item in group}
            result.append(
                {
                    "id": did,
                    **groups,
                    "sources": [row for row in rows if row["id"] in ids],
                }
            )
        return result

    @app.get("/api/compare/{left}/{right}")
    def compare(left: str, right: str):
        if left == right:
            raise InputError("Choose two different reports.")
        before, after = (analyze(library.passages([did])) for did in (left, right))
        diff = compare_report_analyses(before, after)
        matcher = (
            match_semantic_risks_with_embeddings
            if library.disk.semantic
            else match_semantic_risks
        )
        diff["risk_review"] = matcher(before["risks"], after["risks"])
        return diff

    @app.post("/api/forget")
    def forget(payload: Forget):
        library.chats.forget(payload.conversation_id)
        return {"removed": True}

    @app.post("/api/read")
    async def generate(options: Selection):
        if not options.question and (len(options.ids) != 1 or options.analyst):
            raise InputError(
                "Enter a question to search more than one report or run the analyst."
            )

        if options.conversation_id and not options.question:
            raise InputError("Use a conversation only with a question.")
        scope = (bool(options.providers), tuple(sorted(set(options.ids))))
        chat = library.chats.read(options.conversation_id, scope)
        query = chat.search(options.question)

        def retrieve():
            rows = library.passages(options.ids, embeddings=bool(options.question))
            if options.question:
                hits = library.disk.rank(rows, query, options.limit, options.rerank)
                for row in rows:
                    row.pop("embedding_json", None)
                    row.pop("model", None)
                return rows, hits, local_answer(query, hits, options.limit)
            return rows, rows, analyze(rows)["findings"]

        rows, hits, local = await run_in_threadpool(retrieve)
        evidence = context(hits)

        async def task(route):
            if options.analyst:
                return await run_report_agent(
                    route, options, rows, hits, history=chat.history()
                )
            return {
                "items": await explain(
                    route, options, evidence, history=chat.history()
                ),
                "evidence": evidence,
            }

        result, attempts = (
            await fallback(options.providers, task) if evidence else (None, [])
        )
        used = result["evidence"] if result else []
        source_ids = {s["id"] for s in used} | {item["source_id"] for item in local}
        if options.question:
            source_ids.update(h["id"] for h in hits)
        items = result["items"] if result else local
        key = chat.key
        if (
            (options.remember or key)
            and options.question
            and items
            and (result or not options.providers)
        ):
            with library.lock:
                # A reader can remove a report while the provider is still running.
                if not set(options.ids).issubset(
                    {d["id"] for d in library.documents()}
                ):
                    raise HTTPException(409, "Report removed during analysis.")
                key = library.chats.save(
                    chat, options.question, "\n".join(item["text"] for item in items)
                )
        return {
            "conversation_id": key,
            "items": items,
            "generated": bool(result),
            "attempts": attempts,
            "trace": result.get("trace", []) if result else [],
            "sampled": bool(result)
            and sum(len(r["text"]) for r in used) < sum(len(r["text"]) for r in rows),
            "sources": [r for r in rows if r["id"] in source_ids],
        }

    @app.get("/")
    def home():
        return FileResponse(ROOT / "web/index.html")

    app.mount("/web", StaticFiles(directory=ROOT / "web"), name="assets")
    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(create_app(), host="127.0.0.1", port=8501, access_log=False)
