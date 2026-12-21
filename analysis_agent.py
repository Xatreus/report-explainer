"""Bounded read-only analysis over a reader-selected set of documents."""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from brief import context
from providers import request
from report_utils import retrieve_chunks


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=1000)
    source_id: str


def checked_claims(data, evidence):
    sources = {row["id"]: row["text"] for row in evidence}
    if not isinstance(data.get("items"), list) or not 1 <= len(data["items"]) <= 12:
        raise ValueError("Expected cited items.")
    claims = TypeAdapter(list[Claim]).validate_python(data["items"])
    for item in claims:
        body = sources[item.source_id]

        # Check literal figures as well as the source handle. Semantic review remains human.
        def numbers(text):
            return set(re.findall(r"[+-]?\d+(?:\.\d+)?%?", text.replace(",", "")))

        if not numbers(item.text) <= numbers(body) or re.search(
            r"\[[^\]]+\]", item.text
        ):
            raise ValueError("Unverified figure or inline citation.")
        item.text.encode("utf-8")
    return [item.model_dump() for item in claims]


FORMAT = (
    'Return {"items":[{"text":"one short plain-language claim","source_id":"exact evidence id"}]}. '
    "Use one source per item. No Markdown or inline references. Only use numbers verbatim from that source. "
    "If unsupported return an empty items array."
)


async def explain(route, options, evidence, draft=None, *, history=None):
    task = (
        "Answer only the question from the evidence."
        if options.question
        else "Explain the main conclusion, significant figures, risks, actions and limitations where present."
    )
    data = {
        "question": options.question,
        "evidence": evidence,
        "history": history or [],
    }
    if not options.question:
        task += " Explain specialized terms in everyday language. State why each finding matters without speculation."
    task += (
        " Target "
        + {"Quick": "2", "Balanced": "4", "Detailed": "8"}[options.depth]
        + " items when supported."
    )
    if draft is not None:
        task += " Audit the proposed answer against the supplied passages. Remove unsupported claims."
        data["draft"] = draft
    data.update(
        audience=options.audience, depth=options.depth, language=options.language
    )
    result = await request(
        route,
        task + " Follow the requested audience, depth and output language. " + FORMAT,
        data,
    )
    return checked_claims(result, evidence)


async def run_report_agent(route, options, rows, hits, *, history=None):
    """A model may request a limited number of further searches within the original scope."""
    selected = {h["id"]: h for h in hits[:4]}
    trace = [{"query": options.question, "sources": list(selected)}]
    for _ in range(options.steps):
        plan = await request(
            route,
            'Return {"query":"short search phrase"} to find missing evidence, or {"query":""} to finish.',
            {
                "question": options.question,
                "history": history or [],
                "evidence": context(list(selected.values()), 6000),
            },
        )
        query = plan["query"]
        if not isinstance(query, str) or len(query) > 300:
            raise ValueError("Invalid query")
        if not query.strip() or any(t["query"] == query for t in trace):
            break
        matches = retrieve_chunks(query, rows, 3)
        new = {hit["id"]: hit for hit in matches if hit["id"] not in selected}
        trace.append({"query": query, "sources": list(new)})
        selected.update(new)
        if not new:
            break
    evidence = context(list(selected.values()))
    draft = await explain(route, options, evidence, history=history)
    checked = await explain(route, options, evidence, draft, history=history)
    return {"items": checked, "trace": trace, "evidence": evidence}
