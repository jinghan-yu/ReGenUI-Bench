import re
from collections.abc import Mapping

ANSWER_CHECK_INSTRUCTION = (
    " Also return answer_checks, an array of {kind, field_id, quote, fact, expected}. Use "
    "a check only when an actual current answered_questions entry explicitly makes a "
    "property mandatory or forbidden for each individual candidate of that kind. Copy the "
    "complete supporting clause verbatim into quote; fact is the exact key of a Boolean "
    "public attribute that directly expresses that requirement and varies among "
    "alternatives. expected is the Boolean value required by the user. Never infer a "
    "prohibition from a preference, absence of information, a relation between multiple "
    "choices, an exception, or a superseded answer. If ambiguous use []."
)
_HARD_CUE = re.compile(
    "\\b(must|required|require[sd]?|needs? to|can(?:not|'t|’t)|only|essential|mandatory|never|prohibited|have to|has to|non-negotiable)\\b",
    re.IGNORECASE,
)
_QUALIFIED = re.compile(
    "\\b(if|unless|except|ideally|prefer(?:s|red)?|at least (?:one|1)|one of|either)\\b",
    re.IGNORECASE,
)


def grounded_answer_checks(proposals, evidence):
    if not isinstance(proposals, list):
        return {}
    answers = {
        a.get("field_id"): a.get("value")
        for a in evidence.get("answered_questions", ())
        if isinstance(a, Mapping) and isinstance(a.get("value"), str)
    }
    checks = {}
    for item in proposals[:16]:
        if not isinstance(item, Mapping):
            continue
        kind, field, fact, quote = (item.get(k) for k in ("kind", "field_id", "fact", "quote"))
        expected = item.get("expected")
        if not all(isinstance(s, str) and s for s in (kind, field, fact, quote)):
            continue
        if (
            type(expected) is not bool
            or not 12 <= len(quote) <= 320
            or quote not in answers.get(field, "")
        ):
            continue
        if not _HARD_CUE.search(quote) or _QUALIFIED.search(quote):
            continue
        for slot, detail in evidence.get("slots", {}).items():
            if detail.get("kind") != kind:
                continue
            values = [row.get("facts", {}).get(fact) for row in detail.get("options", ())]
            if not any(v is True for v in values) or not any(v is False for v in values):
                continue
            rule = {"field_id": field, "quote": quote, "fact": fact, "expected": expected}
            previous = checks.setdefault(slot, [])
            if rule not in previous:
                previous.append(rule)
    clean = {}
    for slot, rules in checks.items():
        directions = {}
        for rule in rules:
            directions.setdefault(rule["fact"], set()).add(rule["expected"])
        consistent = [rule for rule in rules if len(directions[rule["fact"]]) == 1]
        if consistent:
            clean[slot] = consistent
    return clean
