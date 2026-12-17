"""Extractive reading aids. Every excerpt points at the exact stored passage."""

import heapq
import re

from report_utils import retrieve_chunks

SECTIONS = {
    "risks": r"\b(risks?|threats?|delays?|challenges?|uncertaint\w*|hazards?)\b",
    "limitations": r"\b(limitations?|unaudited|excludes?|missing|does not|did not|incomplete)\b",
    "actions": r"\b(actions?|next steps?|recommend\w*|should|plans? to|expects? to|will|must)\b",
}
METRIC = re.compile(
    r"^(?P<name>[^\d:;=]{2,60}?)\s*(?:[:=]|\b(?:is|was|were|reached|totaled|stood at|rose to|fell to)\b)\s*"
    r"(?P<currency>USD|EUR|GBP|INR|[$€£₹])?\s*(?P<amount>[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"
    r"(?:\s*(?P<unit>%|percent\b|billion\b|million\b|thousand\b|days?\b|seconds?\b|minutes?\b|ms\b|GB\b|MB\b|units?\b|USD\b|EUR\b))?"
    r"(?=$|[.,](?!\d)|\s|\()",
    re.I,
)


def metric(line, source_id):
    m = METRIC.match(line)
    if not m or re.search(r"\b(prior|previous|last year)\b", m["name"], re.I):
        return None
    tail = line[m.end() :].strip()
    if tail and not re.match(
        r"^(?:[.,(]|in\b|for\b|of\b|from\b|up\b|down\b|as\b)", tail, re.I
    ):
        return None
    name = m["name"].strip(" -•")
    if not name or len(name.split()) > 6:
        return None
    value = float(m["amount"].replace(",", ""))
    if abs(value) > 1e18:
        return None
    currency = (m["currency"] or "").upper()
    unit = m["unit"] or ""
    if unit.lower() == "percent":
        unit = "%"
    currency = {"€": "EUR", "£": "GBP", "₹": "INR"}.get(currency, currency)
    if currency and unit.lower() not in {"", "billion", "million", "thousand"}:
        return None
    period = re.search(r"\b(?:Q[1-4] )?20\d\d\b", tail)
    return {
        "name": name,
        "value": value,
        "unit": " ".join(filter(None, [unit, currency])),
        "period": period[0] if period else "",
        "source_id": source_id,
    }


def sentences(rows):
    seen = set()
    for row in rows:
        section = "findings"
        for line in row["text"].splitlines():
            line = line.strip(" \t•")
            if not line:
                continue
            if len(line) < 65 and (
                line.isupper() or line.lower().rstrip(":") in SECTIONS
            ):
                section = next(
                    (k for k, p in SECTIONS.items() if re.search(p, line, re.I)),
                    "findings",
                )
                if not any(c.isdigit() for c in line):
                    continue
            for phrase in (
                [line]
                if section == "risks" and ":" in line
                else re.split(r"(?<=[.!?।。])\s+", line)
            ):
                if phrase and phrase not in seen:
                    seen.add(phrase)
                    yield {"text": phrase, "source_id": row["id"], "kind": section}


def analyze(rows):
    groups = {k: [] for k in ["findings", "metrics", "entities", *SECTIONS]}
    entities = set()
    figures = {}
    highlights = []
    for position, item in enumerate(sentences(rows)):
        line = item["text"]
        if len(groups["entities"]) < 24:
            for name in re.findall(r"\b[A-Z][a-z]+(?: [A-Z][a-z]+){1,3}\b", line):
                if name not in entities:
                    groups["entities"].append(
                        {
                            "name": name,
                            "type": "Name candidate",
                            "source_id": item["source_id"],
                        }
                    )
                    entities.add(name)
        figure = metric(line, item["source_id"])
        if figure:
            key = (
                figure["name"].casefold(),
                figure["value"],
                figure["unit"].casefold(),
            )
            if len(figures) < 120:
                if key not in figures or ":" in line:
                    figures[key] = figure
            if ":" in line:
                continue
        if re.search(r", (prior|previous) [^:]+:", line, re.I):
            continue
        if len(line.split()) < 3 or "fictional sample report" in line.lower():
            continue
        kind = item["kind"]
        if kind == "findings":
            kind = next(
                (k for k, p in SECTIONS.items() if re.search(p, line, re.I)), kind
            )
        if kind == "findings":
            # Include outcomes and conclusions from later sections, even in long reports.
            score = (3 if position < 4 else 0) + (2 if re.search(r"\d", line) else 0)
            score += (
                4
                if re.search(
                    r"\b(conclud\w*|key finding|result\w*|overall|increased|decreased|significant\w*|improved|declined)\b",
                    line,
                    re.I,
                )
                else 0
            )
            score -= 2 if len(line) > 500 else 0
            entry = {
                "text": line[:600] + ("…" if len(line) > 600 else ""),
                "source_id": item["source_id"],
            }
            heapq.heappush(highlights, (score, -position, entry))
            if len(highlights) > 6:
                heapq.heappop(highlights)
        elif len(groups[kind]) < 40:
            entry = {
                "text": line[:600] + ("…" if len(line) > 600 else ""),
                "source_id": item["source_id"],
            }
            if kind == "risks":
                entry.update(title=line.split(":")[0][:120], description=entry["text"])
            groups[kind].append(entry)
    groups["metrics"] = sorted(
        figures.values(), key=lambda m: m["name"].casefold() != "revenue"
    )
    groups["findings"] = [
        item for _, _, item in sorted(highlights, key=lambda row: -row[1])
    ]
    if not groups["findings"] and rows:
        groups["findings"].append(
            {"text": rows[0]["text"][:500], "source_id": rows[0]["id"]}
        )
    return groups


def local_answer(question, hits, limit):
    """Select relevant sentences, retaining their parent source ID and any heading context."""
    candidates = list(sentences(hits))
    for item in candidates:
        if item["kind"] != "findings":
            item["text"] = item["kind"].title() + " · " + item["text"]
    matches = retrieve_chunks(question, candidates, limit)
    if not matches:
        matches = [
            {"text": h["text"][:600], "source_id": h["id"]} for h in hits[:limit]
        ]
    return [{"text": m["text"][:600], "source_id": m["source_id"]} for m in matches]


def context(rows, budget=14000):
    """Sample across a long document instead of silently cutting off its ending."""
    if not rows:
        return []
    n = min(16, len(rows))
    indices = [round(i * (len(rows) - 1) / max(1, n - 1)) for i in range(n)]
    complete = len(rows) <= n and sum(len(r["text"]) for r in rows) <= budget
    remaining = budget
    result = []
    for i, index in enumerate(indices):
        row = rows[index]
        body = row["text"] if complete else row["text"][: remaining // (n - i)]
        remaining -= len(body)
        result.append({"id": row["id"], "text": body})
    return result
