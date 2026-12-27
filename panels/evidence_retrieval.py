import json
import re
from collections.abc import Mapping
from copy import deepcopy

QUERY_GUIDANCE = (
    "A browse returns only the first page. For a released slot, when the CURRENT update "
    "or a preference actually answered by the user names a distinctive new subject, "
    "feature, place, or other search term, propose a targeted search to extend its "
    "coverage. Return evidence_queries first in the planner object as a list of "
    "{slot,query}. Quote a short verbatim substring of the current update or one "
    "submitted answer, without extra search operators. Pick the single most distinctive "
    "search per evidence kind. With repeated kinds, target the one slot best suited to "
    "carrying the new requirement and preserve the others. Reuse the existing result set "
    "if no grounded useful term exists. These are proposals only."
)


def supported_queries(raw, observation, answers):
    schema = observation.get("submission_schema") or {}
    kinds = {s["slot"]: s["kind"] for s in schema.get("selections") or []}
    updates = observation.get("released_updates") or []
    sources = [
        str(a["value"]) for a in reversed(answers) if isinstance(a, Mapping) and a.get("value")
    ]
    if updates:
        sources.append(str(updates[-1].get("message", "")))

    def normalize(s):
        return " ".join(s.casefold().split())

    haystacks = [normalize(s) for s in sources]
    accepted = {}
    seen = set()
    for request in raw if isinstance(raw, list) else []:
        if not isinstance(request, Mapping):
            continue
        slot, query = (request.get("slot"), request.get("query"))
        if (
            not isinstance(slot, str)
            or slot not in kinds
            or kinds[slot] in seen
            or (not isinstance(query, str))
        ):
            continue
        query = query.strip()
        if (
            not 2 <= len(query) <= 96
            or not re.search("\\w", query)
            or (not any(normalize(query) in source for source in haystacks))
        ):
            continue
        accepted[slot] = query
        seen.add(kinds[slot])
    return accepted


def join_searches(base, added, *, initiated_by):
    for field in ("id", "source", "benchmark_selection_slot", "evidence_kind"):
        if not base.get(field) or base[field] != added.get(field):
            return None
    before, after = (base.get("query") or {}, added.get("query") or {})
    if (
        before.get("phase") is None
        or before.get("phase") != after.get("phase")
        or before.get("episode_id") != after.get("episode_id")
    ):
        return None
    if base.get("status") != "ready" or added.get("status") != "ready":
        return None
    merged = deepcopy(base)
    index = {
        row["id"]: row
        for row in merged.get("results", [])
        if isinstance(row, Mapping) and row.get("id")
    }
    rows = added.get("results") or []
    index.update(
        {row["id"]: deepcopy(row) for row in rows if isinstance(row, Mapping) and row.get("id")}
    )
    merged["results"] = list(index.values())
    merged["selection_eligible"] = bool(index)
    log = merged.setdefault("public_searches", [])
    log.append(
        {
            "initiated_by": initiated_by,
            "query": deepcopy(after),
            "result_ids": [r["id"] for r in rows if isinstance(r, Mapping) and r.get("id")],
        }
    )
    return merged


_COMMON = frozenset(
    (
        "\n"
        "a an and are as at be been but by can could did do does each for from had has have "
        "her him his how i if in into is it its\n"
        "may me must my need no nor not of on one or our should so some than that the their "
        "them then there these they this those to\n"
        "us was we were what when where which who will with would you your mainly directly "
        "only least most every any all please\n"
    ).split()
)


def _tokens(text):
    return re.findall("[^\\W_]+", text.casefold())


def _source_phrases(text):
    for clause in re.split("[.!?;,:()\\n]", text):
        words = list(re.finditer("[^\\W_]+(?:[-’'][^\\W_]+)*", clause))
        for index, word in enumerate(words):
            if word.group().casefold() in _COMMON:
                continue
            for stop in range(index, min(index + 3, len(words))):
                raw = clause[word.start() : words[stop].end()]
                tokens = _tokens(raw)
                if len(raw) > 96 or words[stop].group().casefold() in _COMMON:
                    continue
                if any(t in _COMMON for t in tokens) or not any(len(t) >= 3 for t in tokens):
                    continue
                yield (raw, tokens)


def rare_public_terms(tools, observation, answers):
    updates = observation.get("released_updates") or []
    sources = [
        str(a["value"]) for a in reversed(answers) if isinstance(a, Mapping) and a.get("value")
    ]
    if updates:
        sources.append(str(updates[-1].get("message", "")))
    phrases = [
        (priority, phrase, terms)
        for priority, text in enumerate(sources)
        for phrase, terms in _source_phrases(text)
    ]
    chosen = {}
    for tool in tools:
        query = tool.get("query") or {}
        rows = tool.get("results") or []
        if (
            query.get("query")
            or len(rows) < query.get("limit", 5)
            or (not tool.get("benchmark_selection_slot"))
        ):
            continue
        documents = [
            " "
            + " ".join(
                _tokens(
                    json.dumps(
                        {k: v for k, v in row.items() if k not in ("id", "evidence_type")},
                        ensure_ascii=False,
                    )
                )
            )
            + " "
            for row in rows
        ]
        prior_queries = {
            tuple(_tokens(str((entry.get("query") or {}).get("query") or "")))
            for entry in tool.get("public_searches", [])
            if entry.get("initiated_by") in ("planner", "coverage")
        }
        best = None
        for priority, phrase, terms in phrases:
            if tuple(terms) in prior_queries:
                continue
            matches = sum(" " + " ".join(terms) + " " in document for document in documents)
            if not 0 < matches < len(documents):
                continue
            rank = (-priority, -matches, len(terms), len(phrase))
            if best is None or rank > best[0]:
                best = (rank, phrase)
        if best:
            chosen[tool["benchmark_selection_slot"]] = best[1]
    return chosen


def extend_evidence(search, tools, queries, *, coverage_terms=None):
    calls = 0
    searched_terms = {}
    for t in tools:
        kind = t.get("evidence_kind")
        for entry in t.get("public_searches", []):
            if entry.get("initiated_by") in ("planner", "coverage"):
                norm = tuple(_tokens(str((entry.get("query") or {}).get("query") or "")))
                searched_terms.setdefault(kind, set()).add(norm)
    used_this_call = set()
    model_slots = {
        t.get("evidence_kind") for t in tools if t.get("benchmark_selection_slot") in queries
    }
    for index, tool in enumerate(tools):
        slot = tool.get("benchmark_selection_slot")
        kind = tool.get("evidence_kind")
        strategy = "planner" if slot in queries else "coverage"
        if kind in model_slots and strategy != "planner":
            continue
        term = queries.get(slot) or (coverage_terms or {}).get(slot)
        norm = tuple(_tokens(term)) if term else ()
        prior = searched_terms.get(kind, set())
        if (
            not term
            or not norm
            or kind in used_this_call
            or prior
            or (tool.get("status") != "ready")
        ):
            continue
        used_this_call.add(kind)
        searched_terms.setdefault(kind, set()).add(norm)
        calls += 1
        result = search(tool["kind"], {"query": term, "limit": 5})
        merged = join_searches(tool, result, initiated_by=strategy)
        if merged is None:
            raise ValueError("Public search returned an incompatible source or phase")
        tools[index] = merged
    return calls
