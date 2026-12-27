from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import replace
from html.parser import HTMLParser
from typing import Any

from benchmark.model import ModelCall, ModelResult, ProviderError

from .answer_checks import ANSWER_CHECK_INSTRUCTION, grounded_answer_checks
from .evidence_guidance import EVIDENCE_GUIDANCE_INSTRUCTION
from .fit_topics import question_topic_for_fact
from .joint_recommendation import review_recommendations

RANKING_INSTRUCTION = (
    " Distinguish the user's feasibility rules from scoring preferences. A weighted "
    "target, ideal, or workable range ranks otherwise eligible choices; falling outside "
    "it loses preference credit and does not veto a plan unless the user explicitly made "
    "the boundary compulsory. Keep the user's own practical requirements separate from "
    "attributes that the catalog can supply. Do not ask for published measurements, dates "
    "or locations solely to unlock a catalog that already accepts the available "
    "information. Treat new instructions as changes to the prior specification, retaining "
    "the other stated requirements."
)
EVIDENCE_PRESENTATION_SYSTEM = (
    (
        "You design the actual HTML workspace for a user completing a changing task. Return "
        "exactly two delimited blocks in this order, with no extra text outside them:\n"
        "<panels_meta>\n"
        '{"recommendations": {}, "discovery_query": "", "answer_checks": []}\n'
        "</panels_meta>\n"
        "<panels_html>\n"
        "<!doctype html>...one complete HTML document...</html>\n"
        "</panels_html>\n"
        "Write <panels_meta> first as a single valid JSON object containing recommendations, "
        "discovery_query, and answer_checks. Then write <panels_html> containing one complete "
        "raw HTML document (no JSON escaping or Markdown fences). Give the HTML a concise "
        "task-specific visual layout: state the active objective, concrete "
        "constraints/preferences, a useful task-specific comparison or schedule, plus the "
        "reason and evidence behind your proposed choices. Preserve the essential decisions "
        "and material changes between revisions. Use semantic HTML and modest responsive "
        "inline CSS. Focus on user-facing task content. Keep earlier choices distinct from "
        "new proposals. Display actual current applied selections as current only. Include "
        "<panels-evidence-workspace></panels-evidence-workspace> in the main content where "
        "the user reviews alternatives and makes decisions. This component implements the "
        "actual browse, ask, selection and writeback controls with an SDK. Do not implement "
        "other controls or scripts, duplicate the list of alternatives, invent evidence, or "
        "display raw internal IDs. An initial provisional plan can be useful immediately even "
        "before options are known. If it would help the user inspect public evidence, suggest "
        "a short discovery_query that is a literal search keyword likely to match a label or "
        "attribute; otherwise return an empty string. No generic preambles. Recommendations "
        "is an object mapping each active slot to its chosen option ID, based only on the "
        "actual current browsed records in evidence_guidance. A missing/unsupported "
        "recommendation is omitted. For repeated slots with the same kind, check whether the "
        "request expects distinct options. Mirror the user's language. Keep HTML concise; put "
        "concise constraint reasoning before the choice controls.\n"
    )
    + EVIDENCE_GUIDANCE_INSTRUCTION
    + RANKING_INSTRUCTION
    + ANSWER_CHECK_INSTRUCTION
)
OPTIONAL_FIT_INSTRUCTION = (
    " Proactive elicitation (optional_question): When the user's request or scorecard "
    "leaves a personal or practical fit criterion unstated and feasible browsed options "
    "differ on an unresolved practical, compatibility, access, or billing attribute that "
    "could rule out or decide between candidates, include optional_question inside "
    "<panels_meta> to ask the user before finalizing. Choose the single most "
    "consequential unresolved differing attribute (preferring functional or eligibility "
    "differences over cosmetic styling), and write one concise, neutral question naming "
    "the concrete option values in ordinary language without inferring the user's answer. "
    "Format: {prompt, concern_quote, slot, option_ids:[id1,id2], fact_path:[key,...], "
    "question_target}. concern_quote must be a verbatim phrase from the request/update "
    "showing why this aspect matters. fact_path must lead from each option's facts to the "
    "same property with differing known values. When evidence_guidance includes "
    "clarification_topics, set question_target to the single best matching identifier "
    "from clarification_topics (otherwise omit question_target). Omit optional_question "
    "if the preference value is already stated or no unresolved attribute separates "
    "feasible candidates. When offering a question keep the recommendation provisional, "
    "or omit it if no default is justified."
)


def _grounded_fit_question(raw, evidence):
    if not isinstance(raw, Mapping) or not evidence.get("allow_optional_question"):
        return None
    prompt, quote, slot = (raw.get(key) for key in ("prompt", "concern_quote", "slot"))
    if not all(isinstance(value, str) and value.strip() for value in (prompt, quote, slot)):
        return None
    sources = [
        evidence["initial_request"],
        *evidence["earlier_updates"],
        evidence["current_update"],
    ]
    if len(prompt) > 500 or not any(
        quote.strip().casefold() in source.casefold() for source in sources if source
    ):
        return None
    ids, path = (raw.get("option_ids"), raw.get("fact_path"))
    if (
        not isinstance(ids, list)
        or len(ids) != 2
        or (not all(isinstance(i, str) for i in ids))
        or (ids[0] == ids[1])
        or (not isinstance(path, list))
        or (not 1 <= len(path) <= 6)
        or (not all(isinstance(key, str) and key for key in path))
    ):
        return None
    rows = {row["id"]: row for row in evidence["slots"].get(slot, {}).get("options", ())}
    records = []
    for identifier in ids:
        row = rows.get(identifier, {})
        value = row.get("facts")
        for key in path:
            value = value.get(key) if isinstance(value, Mapping) else None
        parts = value if isinstance(value, list) else [value]
        if not parts or any(
            not isinstance(part, (str, int, float, bool))
            or str(part).strip().casefold() in {"", "n/a", "unknown", "unspecified"}
            for part in parts
        ):
            return None
        records.append(
            {
                "id": identifier,
                "label": row["label"],
                "value": ", ".join(str(part).strip() for part in parts),
            }
        )
    if records[0]["value"].casefold() == records[1]["value"].casefold():
        return None
    question = {
        "prompt": prompt.strip(),
        "concern_quote": quote.strip(),
        "slot": slot,
        "records": records,
        "fact_path": path,
    }
    if "clarification_topics" in evidence:
        allowed = set(evidence["clarification_topics"])
        declared = raw.get("question_target")
        if isinstance(declared, str) and declared.strip() in allowed:
            question["question_target"] = declared.strip()
        else:
            topic = question_topic_for_fact(path[-1], [r["value"] for r in records], allowed)
            if not topic:
                return None
            question["question_target"] = topic
    return question


def presentation_call(*, workspace, message, revision, evidence):
    review_instruction = (
        " When choices remain provisional or unapplied, summarize why the proposal fits the requirements and note that the user reviews and applies the selection."
        if evidence.get("public_pair_checks") or evidence.get("answered_questions")
        else ""
    )
    system_prompt = EVIDENCE_PRESENTATION_SYSTEM
    if evidence.get("allow_optional_question"):
        system_prompt = system_prompt.replace(
            "containing recommendations, discovery_query, and answer_checks.",
            "containing recommendations, discovery_query, answer_checks, and (when justified below) optional_question.",
            1,
        )
    return ModelCall(
        system=system_prompt
        + review_instruction
        + (OPTIONAL_FIT_INSTRUCTION if evidence.get("allow_optional_question") else ""),
        payload={
            "user_request": message,
            "revision": revision,
            "task_title": workspace.get("title"),
            "active_decision": workspace.get("decision_request"),
            "workspace_summary": workspace.get("summary"),
            "evidence_guidance": evidence,
        },
        temperature=0.15,
        max_tokens=16384,
        expects_json=False,
        json_mode=False,
        purpose="generated_workbench_presentation",
    )


def presentation_recovery_call(call: ModelCall) -> ModelCall:
    return replace(
        call,
        purpose="generated_workbench_presentation_recovery",
        expects_json=False,
        json_mode=False,
        max_tokens=max(call.max_tokens, 16384),
        system=call.system
        + (
            "\n"
            "The previous response could not be parsed as a valid presentation. Return ONLY the "
            "two complete delimited blocks in order, with no Markdown fences:\n"
            "<panels_meta>\n"
            '{"recommendations": {...}, "discovery_query": "", "answer_checks": []}\n'
            "</panels_meta>\n"
            "<panels_html>\n"
            "<!doctype html>...complete HTML document containing "
            "<panels-evidence-workspace></panels-evidence-workspace>...</html>\n"
            "</panels_html>\n"
            "Preserve optional_question inside <panels_meta> whenever justified by the proactive "
            "elicitation rules above."
        ),
    )


class _DocumentTags(HTMLParser):
    CDATA_CONTENT_ELEMENTS = (
        "script",
        "style",
        "textarea",
        "title",
        "xmp",
        "iframe",
        "noembed",
        "noframes",
    )

    def __init__(self):
        super().__init__()
        self.bounds = []

    def handle_starttag(self, tag, _attrs):
        if tag in ("html", "body"):
            self.bounds.append(tag)

    def handle_endtag(self, tag):
        if tag in ("html", "body"):
            self.bounds.append("/" + tag)


def _unwrap_document_fence(output: str) -> str:
    delimiters = list(re.finditer("^[ \\t]{0,3}(?:`{3,}|~{3,})[^\\n]*$", output, re.MULTILINE))
    if not delimiters or output.lstrip().startswith("<"):
        return output
    if len(delimiters) != 2:
        return output
    opening, closing = delimiters
    if (
        opening.group().strip().casefold() not in {"```html", "```"}
        or closing.group().strip() != "```"
    ):
        return output
    outside = output[: opening.start()] + "\n" + output[closing.end() :]
    if re.search("</?html\\b|<!doctype\\b", outside, re.IGNORECASE):
        return output
    document = output[opening.end() : closing.start()].strip()
    return document


def _unwrap_json_envelope_fence(output: str) -> str:
    cleaned = output.strip()
    if cleaned.startswith("{"):
        return cleaned
    for match in reversed(
        list(
            re.finditer(
                "```(?:json)?[^\\S\\r\\n]*\\r?\\n(.*?)\\r?\\n```",
                cleaned,
                re.IGNORECASE | re.DOTALL,
            )
        )
    ):
        inner = match.group(1).strip()
        if inner.startswith("{"):
            return inner
    return cleaned


def _extract_delimited_presentation(output: str) -> tuple[str, dict[str, Any] | None]:
    html_match = re.search(
        "<panels_html>\\s*(.*?)\\s*</panels_html>", output, re.IGNORECASE | re.DOTALL
    )
    if not html_match:
        return ("", None)
    html = html_match.group(1).strip()
    meta: dict[str, Any] = {}
    meta_match = re.search(
        "<panels_meta>\\s*(.*?)\\s*</panels_meta>", output, re.IGNORECASE | re.DOTALL
    )
    if meta_match:
        raw_meta = _unwrap_json_envelope_fence(meta_match.group(1).strip())
        first_b, last_b = (raw_meta.find("{"), raw_meta.rfind("}"))
        if first_b != -1 and last_b > first_b:
            raw_meta = raw_meta[first_b : last_b + 1]
        if raw_meta.strip():
            try:
                parsed = json.loads(raw_meta, strict=False)
            except json.JSONDecodeError as exc:
                raise ProviderError("presentation <panels_meta> block is not valid JSON") from exc
            if not isinstance(parsed, dict):
                raise ProviderError("presentation <panels_meta> block must be a JSON object")
            meta = parsed
    return (html, meta)


def _extract_evidence_metadata(envelope: Mapping[str, Any], evidence: Mapping[str, Any]):
    checks = grounded_answer_checks(envelope.get("answer_checks"), evidence)
    optional_question = _grounded_fit_question(envelope.get("optional_question"), evidence)
    recommendations = {}
    proposed = envelope.get("recommendations")
    if isinstance(proposed, dict):
        for slot, detail in evidence["slots"].items():
            candidate = proposed.get(slot)
            if isinstance(candidate, str) and any(
                row["id"] == candidate for row in detail["options"]
            ):
                recommendations[slot] = candidate
    discovery_query = ""
    query = envelope.get("discovery_query")
    if isinstance(query, str):
        discovery_query = query.strip()[:100]
    return (recommendations, checks, optional_question, discovery_query)


def normalize_presentation(
    result: ModelResult, *, revision: int, evidence: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    if result.truncated:
        raise ProviderError("Incomplete document")
    raw_content = result.content.strip()
    recommendations = {}
    checks = {}
    optional_question = None
    discovery_query = ""
    delim_html, delim_meta = _extract_delimited_presentation(raw_content)
    if delim_meta is None:
        html = raw_content
    else:
        html = delim_html
        if evidence is not None:
            recommendations, checks, optional_question, discovery_query = (
                _extract_evidence_metadata(delim_meta, evidence)
            )
    html = _unwrap_document_fence(html)
    if len(html.encode("utf-8")) > 800000:
        raise ProviderError("generated presentation exceeds document size limit")
    tags = _DocumentTags()
    try:
        tags.feed(html)
        tags.close()
    except (ValueError, AssertionError) as exc:
        raise ProviderError("presentation model returned invalid document markup") from exc
    if (
        not re.search("</html\\s*>\\s*$", html, re.IGNORECASE)
        or tags.bounds not in (["html", "body", "/body", "/html"], ["html", "body", "/html"])
        or (not re.match("<(?:html|!doctype)\\b", html, re.IGNORECASE | re.DOTALL))
    ):
        raise ProviderError("presentation model did not return one complete HTML document")
    metadata = {}
    if evidence is not None:
        if not re.search("<panels-evidence-workspace[\\s>]", html, re.IGNORECASE):
            raise ProviderError("presentation lacks the requested evidence workspace")
        recommendations, review = review_recommendations(recommendations, evidence)
        metadata = {
            "evidence_workspace": {
                "recommendations": recommendations,
                "discovery_query": discovery_query,
            }
        }
        if review:
            metadata["evidence_workspace"]["choice_review"] = review
        if checks:
            metadata["evidence_workspace"]["answer_checks"] = checks
        if optional_question:
            metadata["evidence_workspace"]["optional_question"] = optional_question
    return {**metadata, "revision": revision, "html": html}
