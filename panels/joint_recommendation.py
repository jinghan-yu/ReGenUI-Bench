import re
from itertools import product
from math import prod

from .fit_topics import question_topic_for_fact
from .plan_comparison import public_comparisons


def _words(value):
    return " ".join(str(value).replace("_", " ").replace("-", " ").casefold().split())


def _word_in(needle, text):
    return bool(re.search("(?<!\\w)" + re.escape(_words(needle)) + "(?!\\w)", _words(text)))


def _verified_pairs(evidence):
    messages = [
        evidence.get("initial_request", ""),
        *evidence.get("earlier_updates", ()),
        evidence.get("current_update") or "",
    ]
    rules = []
    for rule in public_comparisons(evidence):
        quote = _words(rule["source"])
        if re.search(
            "\\b(?:not|never|might|maybe|can|should|could|optional|normally|usually|or|instead|unlikely|approximate(?:ly)?)\\b",
            quote,
        ):
            continue
        origin = max((i for i, m in enumerate(messages) if rule["source"] in m))
        later = messages[origin + 1 :]
        if any(
            re.search(
                "\\b(?:if|unless|except|instead|only for|change|replac\\w*|waiv\\w*|no longer|optional)\\b",
                m,
                re.IGNORECASE,
            )
            and (
                all(_word_in(s, m) for s in rule["slots"])
                or any(_word_in(s, m) for s in ("fees", "fee limit", "handover", "load limit"))
            )
            for m in later
        ):
            continue
        left, right = [re.escape(_words(s)) for s in rule["slots"]]
        kind = rule["relation"]
        if kind == "combined_fee_at_most":
            names = f"(?:{left} and (?:the )?{right}|{right} and (?:the )?{left})"
            pattern = f"\\b(?:combined|total) (?:published )?fees? (?:for|of) (?:the )?{names} must be (?:at most|no more than)\\s+\\$?\\d+(?:\\.\\d+)?\\s*(?:usd|us dollars)[.!]?$"
            if not re.search(pattern, quote):
                continue
        elif kind == "capacity_at_least_load":
            x, y = rule["fact_keys"]
            units = "(?:kg|g|lb|lbs|tons?|cm|mm|m|km|minutes?|hours?|people|seats?|units?)"
            lx = re.search(f"\\b({units})$", _words(x))
            ry = re.search(f"\\b({units})$", _words(y))
            if not lx or not ry or lx[1] != ry[1]:
                continue
            qualifier = (
                "check that " in quote or "must cover" in quote or "must accommodate" in quote
            )
            if not qualifier or not quote.rstrip(".!").endswith(_words(y)):
                continue
        else:
            same = [m for m in messages if rule["source"] in m]
            if (
                any(
                    re.search(
                        "\\b(?:different (?:days|time ?zones)|respective time ?zones|not (?:all |the )?same day)\\b",
                        m,
                        re.IGNORECASE,
                    )
                    for m in messages
                )
                or not same
                or (
                    not all(
                        re.search(
                            "\\b(?:(?:the |all )?(?:(?:posted|published|advertised|listed) )?times are local on the same day|same (?:time ?zone and (?:calendar )?day|day and time ?zone))\\b",
                            m,
                            re.IGNORECASE,
                        )
                        for m in same
                    )
                )
            ):
                continue
            if not re.search(
                f"\\b{left} must start (?:once|when|after) (?:the )?{right} is ready[.!]?$", quote
            ):
                continue
        rules.append(rule)
    return rules


def _literal_answer(text, fact, values):
    prop = _words(fact)
    values = {v for v in values if type(v) in (str, bool)}
    if values == {True, False}:
        choices = {prop: True}
    else:
        choices = {
            _words(v): v
            for v in values
            if isinstance(v, str)
            and v.strip()
            and (_words(v) not in {"n/a", "unknown", "unspecified", "other", "no", "yes"})
        }
    if len(choices) == 0:
        return None
    clause = _words(text).strip(" .!")
    if re.search(
        "\\b(?:if|unless|except|maybe|possibly|either|but|sometimes|usually|and|or)\\b", clause
    ):
        return None
    for name, value in choices.items():
        term = re.escape(name)
        for level, verb in (
            ("hard", "(?:i |we )?(?:require|need|must have|must use|can only use)"),
            ("soft", "(?:i |we )?(?:prefer|would prefer)"),
        ):
            if re.fullmatch(verb + f" (?:the )?{term}(?: {re.escape(prop)})?", clause):
                return (level, value, True)
        for level, verb in (
            ("hard", "(?:i |we )?(?:cannot use|must avoid|must not use|must not have)"),
            ("soft", "(?:i |we )?(?:prefer to avoid|would prefer to avoid)"),
        ):
            if re.fullmatch(verb + f" (?:the )?{term}(?: {re.escape(prop)})?", clause):
                return (level, value, False)
    return None


def _reply_rules(evidence):
    updates = [*evidence.get("earlier_updates", ()), evidence.get("current_update") or ""]
    latest = {
        a.get("field_id"): a for a in evidence.get("answered_questions", ()) if a.get("field_id")
    }
    rules = []
    for field, answer in latest.items():
        quote = answer.get("value")
        if not isinstance(quote, str) or not quote.strip():
            continue
        candidates = []
        for slot, detail in evidence["slots"].items():
            options = detail.get("options", ())
            for key in {k for row in options for k in row.get("facts", {})}:
                vals = [row["facts"].get(key) for row in options]
                if len({str(v) for v in vals if v is not None}) < 2:
                    continue
                linked = _words(key) == _words(field) or question_topic_for_fact(key, vals, {field})
                if not linked:
                    continue
                parsed = _literal_answer(quote, key, vals)
                if not parsed:
                    continue
                aliases = [field, key, parsed[1]] if isinstance(parsed[1], str) else [field, key]
                if any(any(_word_in(term, msg) for term in aliases) for msg in updates):
                    continue
                candidates.append((slot, detail.get("label") or slot, key, parsed))
        if len(candidates) > 1:
            candidates = [
                c
                for c in candidates
                if _word_in(c[0], answer.get("label", ""))
                or _word_in(c[1], answer.get("label", ""))
            ]
        if len(candidates) == 1:
            slot, _, fact, (level, value, wanted) = candidates[0]
            rules.append(
                dict(
                    slot=slot,
                    field=field,
                    fact=fact,
                    source=quote,
                    level=level,
                    value=value,
                    wanted=wanted,
                )
            )
    return rules


def _connected_sets(groups):
    components = []
    for group in groups:
        joined = set(group)
        other = []
        for component in components:
            if joined & component:
                joined.update(component)
            else:
                other.append(component)
        components = [*other, joined]
    return components


def review_recommendations(proposed, evidence):
    slots = evidence.get("slots") or {}
    rows = {
        s: {r["id"]: r.get("facts", {}) for r in d.get("options", ())} for s, d in slots.items()
    }
    pairs = _verified_pairs(evidence)
    replies = _reply_rules(evidence)
    hard = [r for r in replies if r["level"] == "hard"]
    soft = [r for r in replies if r["level"] == "soft"]
    reviewed = dict(proposed)
    notices = []

    def reply_holds(rule, plan):
        val = rows[rule["slot"]].get(plan.get(rule["slot"]), {}).get(rule["fact"])
        if type(val) is not type(rule["value"]):
            return None
        same = (
            _words(val) == _words(rule["value"]) if isinstance(val, str) else val == rule["value"]
        )
        return same is rule["wanted"]

    def checks(plan, relevant, mandatory):
        for rule in relevant:
            left, right = rule["slots"]
            partners = rule["compatible_partners"].get(plan.get(left))
            yield (
                plan[right] in partners
                if partners is not None and plan.get(right) in rows[right]
                else None
            )
        for rule in mandatory:
            yield reply_holds(rule, plan)

    for component in _connected_sets([r["slots"] for r in pairs] + [[r["slot"]] for r in hard]):
        names = [s for s in slots if s in component]
        if not any(s in proposed for s in names):
            continue
        relevant = [r for r in pairs if r["slots"][0] in component]
        mandatory = [r for r in hard if r["slot"] in component]
        preferences = [r for r in soft if r["slot"] in component]
        original = {
            s: proposed.get(s) or slots[s].get("selected_id") or slots[s].get("applied_id")
            for s in names
        }
        pending = {
            s: slots[s]["selected_id"]
            for s in names
            if slots[s].get("selected_id") and slots[s]["selected_id"] != slots[s].get("applied_id")
        }

        results = list(checks(original, relevant, mandatory))
        if all(v is True for v in results) and all(
            (original.get(s) == v for s, v in pending.items())
        ):
            continue
        options = [
            ([pending[s]] if pending[s] in rows[s] else []) if s in pending else list(rows[s])
            for s in names
        ]
        count = prod(map(len, options))
        best = []
        best_rank = None
        limited = count > 32768
        if not limited:
            for values in product(*options):
                plan = dict(zip(names, values, strict=True))
                if not all(v is True for v in checks(plan, relevant, mandatory)):
                    continue
                rank = (
                    sum(plan[s] == slots[s].get("applied_id") for s in names),
                    sum(plan[s] == proposed.get(s) for s in names),
                    bool(preferences) and all(reply_holds(r, plan) is True for r in preferences),
                )
                if best_rank is None or rank > best_rank:
                    best, best_rank = ([plan], rank)
                elif rank == best_rank and len(best) < 3:
                    best.append(plan)
        for s in names:
            reviewed.pop(s, None)
        unique = len(best) == 1 and all(original.values())
        if unique:
            reviewed.update(best[0])
        notices.append(
            {
                "slots": names,
                "status": "adjusted" if unique else "choice" if best else "unverified",
                "reason": "conflict"
                if False in results
                else "pending"
                if pending
                else "unassessed",
                "sources": list(dict.fromkeys(r["source"] for r in [*relevant, *mandatory])),
                "preferences": list(dict.fromkeys(r["source"] for r in preferences)),
                "alternatives": best if not unique else [],
            }
        )
    for rule in soft:
        slot = rule["slot"]
        if slot in reviewed and reply_holds(rule, reviewed) is False:
            matches = [
                {slot: identifier}
                for identifier in rows[slot]
                if reply_holds(rule, {slot: identifier}) is True
            ]
            if matches:
                notices.append(
                    {
                        "slots": [slot],
                        "status": "preference",
                        "sources": [],
                        "preferences": [rule["source"]],
                        "alternatives": matches[:3],
                    }
                )
    return (reviewed, notices)
