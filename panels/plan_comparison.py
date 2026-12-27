import re
from decimal import Decimal


def _words(name):
    return name.replace("_", " ").lower()


def _number(value):
    if type(value) in (int, float):
        value = Decimal(str(value))
        if value.is_finite():
            return value
    return None


def _time(value):
    if isinstance(value, str) and re.fullmatch("(?:[01]?\\d|2[0-3]):[0-5]\\d", value):
        h, m = map(int, value.split(":"))
        return h * 60 + m
    return None


def _field_reference(slot, field, text):
    return (
        re.search(
            "\\b" + re.escape(_words(slot)) + "(?:['’]s)?\\s+" + re.escape(_words(field)) + "\\b",
            text,
            re.IGNORECASE,
        )
        is not None
    )


def _relation(quote, left, right, x, y, same_day):
    line = _words(quote)
    if (
        x == "start_time"
        and y == "ready_time"
        and same_day
        and re.search(
            "\\b"
            + re.escape(_words(left))
            + " must start (?:once|after|when) (?:the )?"
            + re.escape(_words(right))
            + " is ready\\b",
            line,
        )
    ):
        return (
            "start_after_ready"
            if re.search("\\bmust start after\\b", line)
            else "start_at_or_after_ready",
            None,
        )
    if (
        x == y == "fee_usd"
        and all(_words(slot) in line for slot in (left, right))
        and re.search("\\b(?:combined|total) (?:published )?fees?\\b", line)
    ):
        bound = re.search(
            "\\bmust be (?:at most|no more than)\\s+\\$?(\\d+(?:\\.\\d+)?)\\s*(?:usd|us dollars)\\b",
            line,
        )
        if bound:
            return ("combined_fee_at_most", Decimal(bound[1]))
    cover = re.split("\\b(?:covers?|must cover|must accommodate)\\b", line, maxsplit=1)
    if (
        len(cover) == 2
        and _field_reference(left, x, cover[0])
        and _field_reference(right, y, cover[1])
    ):
        return ("capacity_at_least_load", None)
    return None


def public_comparisons(evidence):
    slots = {k: v["options"] for k, v in evidence.get("slots", {}).items() if v.get("options")}
    messages = [
        evidence.get("initial_request") or "",
        *evidence.get("earlier_updates", ()),
        evidence.get("current_update") or "",
    ]
    found = {}
    for message in messages:
        same_day = bool(re.search("\\bsame day\\b", message, re.IGNORECASE))
        for sentence in re.split("(?<=[.!?])\\s+|\\n+", message):
            if re.search(
                "\\b(?:no longer|waived?|disregard|ignore|cancel(?:led)?|instead of|not required)\\b",
                sentence,
                re.IGNORECASE,
            ):
                return []
            if re.search(
                "\\b(?:unless|if|ideally|prefer(?:red)?|optional|would like|need not|may exceed)\\b",
                sentence,
                re.IGNORECASE,
            ):
                continue
            if not re.search(
                "\\b(must|check|combined|total|covers?|accommodate)\\b", sentence, re.IGNORECASE
            ):
                continue
            for left, rows in slots.items():
                if _words(left) not in _words(sentence):
                    continue
                for right, peers in slots.items():
                    if right == left or _words(right) not in _words(sentence):
                        continue
                    for x in rows[0].get("facts", {}):
                        for y in peers[0].get("facts", {}):
                            relation = _relation(sentence, left, right, x, y, same_day)
                            if not relation:
                                continue
                            op, limit = relation
                            if op == "combined_fee_at_most":
                                named = {s for s in slots if _words(s) in _words(sentence)}
                                if left > right or named != {left, right}:
                                    continue
                            key = (left, x, right, y, op)
                            found[key] = (sentence.strip(), limit)
    comparisons = []
    for (left, x, right, y, op), (quote, limit) in found.items():
        convert = _time if op in {"start_at_or_after_ready", "start_after_ready"} else _number
        compatible = {}
        for row in slots[left]:
            a = convert(row["facts"].get(x))
            if a is None:
                continue
            partners = []
            for peer in slots[right]:
                b = convert(peer["facts"].get(y))
                if b is None:
                    break
                if op == "combined_fee_at_most":
                    fits = a + b <= limit
                elif op == "start_after_ready":
                    fits = a > b
                else:
                    fits = a >= b
                if fits:
                    partners.append(peer["id"])
            else:
                compatible[row["id"]] = partners
        if compatible:
            comparisons.append(
                {
                    "source": quote,
                    "slots": [left, right],
                    "fact_keys": [x, y],
                    "relation": op,
                    "compatible_partners": compatible,
                }
            )
    return comparisons
