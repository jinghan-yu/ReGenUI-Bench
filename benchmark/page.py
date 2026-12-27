import re
from itertools import pairwise

_BOUNDARY = re.compile(
    "[;.!?\\n]|\\b(?:but now|but|instead|now uses?|now have|now has|and now)\\b", re.IGNORECASE
)
_NEGATIVE_BEFORE = re.compile(
    "\\b(?:no longer|not|never|without|formerly|previously|used to|removed|dropped|cancelled|canceled|replaced|rather than|instead of|from)\\b(?:[\\s,:'-]+[\\w/-]+){0,3}[\\s:'-]*$",
    re.IGNORECASE,
)
_NEGATIVE_AFTER = re.compile(
    "^\\s*(?:(?:was|is|has been)\\s+)?(?:removed|dropped|cancelled|canceled|withdrawn|replaced|changed to|switched to|no longer)\\b",
    re.IGNORECASE,
)
_HYPOTHETICAL = re.compile(
    "\\b(?:if|perhaps|possibly|could|might|consider(?:ing)?|optionally|available options?|alternatives?|candidates?|choose between)\\b",
    re.IGNORECASE,
)
_ASSERTIVE = re.compile(
    "\\b(?:will|has|have|uses?|using|includes?|scheduled|confirmed|selected|changed|switched|current|active|adopted|set to|now)\\b",
    re.IGNORECASE,
)


def _phrase(value):
    tokens = [re.escape(token) for token in re.split("[\\s_-]+", value.strip()) if token]
    return re.compile("(?<!\\w)" + "[\\s_‐‑–-]+".join(tokens) + "(?!\\w)", re.IGNORECASE)


def _affirmed(line, match):
    before, after = (line[: match.start()], line[match.end() :])
    left = _BOUNDARY.split(before)[-1]
    right = _BOUNDARY.split(after, maxsplit=1)[0]
    left = re.sub("^.*\\bfrom\\b.+?\\bto\\s+", "", left, flags=re.IGNORECASE)
    if _NEGATIVE_BEFORE.search(left) or _NEGATIVE_AFTER.search(right):
        return False
    return not _HYPOTHETICAL.search(left)


def _visible_value(fact, side, lines, pairs):
    aliases = [fact["fact_id"].replace("_", " "), *fact.get("field_aliases", [])]
    fields = [_phrase(alias) for alias in aliases]
    values = [_phrase(value) for value in fact.get(side + "_values", []) if value]
    relevant = list(lines)
    for label, value in pairs:
        if any(field.fullmatch(label.strip().rstrip(":").strip()) for field in fields):
            relevant.append(label + ": " + value)
    for line in relevant:
        for clause in re.split("[;.!?\\n]+", line):
            if not clause.strip() or _HYPOTHETICAL.search(clause):
                continue
            for value in values:
                for match in value.finditer(clause):
                    labeled = any(field.search(clause) for field in fields)
                    if not labeled and (
                        len(re.findall("\\w+", match[0])) < 2
                        or ":" in clause
                        or (not _ASSERTIVE.search(clause))
                    ):
                        continue
                    if _affirmed(clause, match):
                        return True
    return False


def _choice_clauses(lines):
    supplementary = re.compile(
        "\\b(?:is|are|would be)\\s+(?:(?:the|an?)\\s+)?(?:only\\s+)?(?:other\\s+(?:(?:fully|also|still)\\s+)?(?:feasible|viable|available|eligible|compatible|possible|option|alternative)\\b|(?:alternative|backup|fallback)\\b)",
        re.IGNORECASE,
    )
    for line in lines:
        if not supplementary.search(line):
            yield line
            continue
        for clause in re.split(
            "[;.!?\\n]+|\\b(?:whereas|while|but)\\b|,\\s*(?:which|who)\\b",
            line,
            flags=re.IGNORECASE,
        ):
            comparison = supplementary.search(clause)
            if not comparison:
                yield clause
                continue
            before = clause[: comparison.start()]
            preceding = re.split(",\\s*|\\s+and\\s+", before, flags=re.IGNORECASE)
            if len(preceding) > 1 and _ASSERTIVE.search(" ".join(preceding[:-1])):
                yield " ".join(preceding[:-1])


def _current_catalog_ids(lines, known):
    declared = set()
    for line in lines:
        for i, label in known.items():
            for match in _phrase(label).finditer(line):
                if not _affirmed(line, match):
                    continue
                masked = any(
                    (
                        j != i
                        and any(
                            (
                                n.start() <= match.start() and n.end() >= match.end()
                                for n in _phrase(other).finditer(line)
                            )
                        )
                        for j, other in known.items()
                    )
                )
                if not masked:
                    declared.add(i)
    return declared


_ROLE_TERMS = (
    "\n"
    "crossing|crossing|ferry|waterbus\n"
    "luggage_service|luggage|baggage|trunk|easel transport\n"
    "train_ticket|train|rail|sleeper\n"
    "handoff_service|handoff|porter|instrument transfer|cello transport\n"
    "trail_leg|walking route|trail|route segment|canal route\n"
    "overnight_stop|overnight|lodging|accommodation\n"
    "cycle_segment|ride|cycling|bike route|riding segment\n"
    "repair_visit|mobile repair|repair|mechanic\n"
    "coach|coach|overnight bus\n"
    "shuttle|shuttle|local connection\n"
    "boat_circuit|boat|cruise|water circuit\n"
    "guide_session|guide|guided session\n"
    "intercity_leg|intercity|transit|itinerary\n"
    "guide_booking|guide|guided stop|guided first stop\n"
    "excursion|excursion|reserve route|access route\n"
    "ranger_briefing|ranger|orientation\n"
    "transfer_leg|transfer|stopover ride\n"
    "cloakroom|cloakroom|bag storage|case storage\n"
    "valley_route|itinerary|valley route|excursion\n"
    "gear_carrier|gear|equipment transfer|equipment transport\n"
    "session_format|presentation|oral history|event format\n"
    "caption_service|caption|captioning|subtitles\n"
    "floor_layout|layout|floor plan\n"
    "checkin_crew|check in|checkin|registration\n"
    "sale_format|sale|auction\n"
    "order_desk|order processing|order desk|collection desk\n"
    "debate_slot|debate|running order\n"
    "recording_crew|recording|film crew\n"
    "work_station|workshop|station\n"
    "handling_service|handling|piece transport\n"
    "recording_session|recording|choir session\n"
    "playback_rig|playback|listening workshop\n"
    "demo_island|demonstration|cooking island|demo station\n"
    "cleanup_package|cleanup|clean up|cleaning\n"
    "tour_program|tour|walk\n"
    "checkin_desk|check in|checkin|registration\n"
    "intake_session|intake|repair booking\n"
    "bench_shift|bench|supervision\n"
    "projection_package|projection|projector\n"
    "technical_shift|technical|technician|crew shift\n"
    "label_printer|printer|labeler\n"
    "media_plan|media|label subscription|consumables\n"
    "lamp_kit|lamp|lighting|light kit\n"
    "installer|installer|installation\n"
    "projection_cart|projection cart|projector cart|cart\n"
    "service_plan|support|service plan|servicing\n"
    "return_unit|book return|return unit|drop box\n"
    "collection_service|collection|pickup\n"
    "tool_kit|tool kit|toolkit|tool set\n"
    "replenishment|replenishment|restock|refill\n"
    "cart|cart|trolley\n"
    "cleaning_slot|cleaning|turnaround|sanitization\n"
    "stitch_station|embroidery|stitching|stitch station\n"
    "digitizing_suite|digitizing|digitising|digitization|software\n"
    "cooler_bank|cooler|refrigeration\n"
    "delivery_crew|delivery|delivery crew\n"
    "mat_cutter|mat cutter|cutter|cutting machine\n"
    "training_session|training|staff course|training session\n"
    "case_set|case|crate\n"
    "handling_contract|handling|handler\n"
    "studio|studio|binding space\n"
    "press_move|press move|mover|press transport\n"
    "practice_room|practice room|rehearsal space|practice space\n"
    "tuner_visit|tuner|tuning\n"
    "storage_bay|storage|bay\n"
    "furniture_pickup|collection|pickup|furniture transport\n"
    "darkroom|darkroom|photography space\n"
    "hookup_service|hookup|hook up|connection service\n"
    "shopfront|shopfront|storefront|retail space\n"
    "fitting_installation|fitting room|installation\n"
    "workshop_space|workspace|studio|workshop\n"
    "kiln_service|kiln|firing\n"
    "prop_unit|storage|unit\n"
    "hoist_shift|hoist|hoisting|lifting crew\n"
    "van_pitch|pitch|van space|parking\n"
    "inspection|inspection|electrical check\n"
    "loom_room|rental room|room|classroom\n"
    "loom_transfer|transport|loom mover|loom move\n"
    "rental_flat|accommodation|housing|flat|rental\n"
    "linen_package|linen|bedding\n"
    "index_workflow|indexing|index|workflow\n"
    "publication_service|publication|publishing\n"
    "aggregation_recipe|aggregation|processing recipe\n"
    "lesson_service|lesson|delivery service|student delivery\n"
    "analysis_package|analysis|analytics\n"
    "briefing_session|briefing|presentation session\n"
    "synthesis_approach|synthesis|analysis approach\n"
    "distribution_channel|distribution|circulation\n"
    "transcript_workflow|processing|transcript workflow|digest workflow\n"
    "delivery_venue|delivery|venue|outlet\n"
    "study_summary|study summary|summary|synthesis\n"
    "workshop_provider|workshop|staff training\n"
    "map_treatment|map|mapping\n"
    "consultation_session|public session|consultation|community session\n"
    "digitizing_method|digitize|digitise|digitizing|digitising|digitization|scanning\n"
    "pack_outlet|outlet|distribution|teaching pack\n"
    "report_design|report|report design\n"
    "queue_workflow|study workflow|queue study|observation workflow\n"
    "staff_demo|staff demonstration|staff demo|demonstration\n"
)
ROLE_TERMS = {
    cols[0]: cols[1:] for line in _ROLE_TERMS.strip().splitlines() if (cols := line.split("|"))
}
CRITERIA = (
    (
        "compatibility",
        "compatible",
        "fit together",
        "interoperate",
        "matches",
        "match",
        "paired",
        "pairing",
    ),
    ("capacity", "covers", "fits", "load", "places", "payload", "weight", "seats"),
    ("connector", "connection", "encoding", "accepted", "format", "standard", "interface"),
    ("walking", "walk", "walking time", "walking distance"),
    ("rebooking", "change fee", "rebook"),
    ("changeover", "setup time", "turnaround"),
    ("overrun", "buffer", "overtime"),
    ("warranty", "coverage"),
    ("extra visit", "service visit", "extra-visit", "callout fee"),
    ("deposit", "upfront payment"),
    ("reschedule", "rescheduling", "notice period"),
    ("verification", "verify", "verification work"),
    ("revision history", "history retention", "version history"),
    ("personal fit", "personal preference"),
    ("scorecard", "weights", "weighted"),
)


def _text(value):
    return re.sub("[^a-z0-9]+", " ", str(value).casefold()).strip()


def _mentions(text, term):
    term = _text(term)
    return bool(term and re.search("(?<!\\w)" + re.escape(term) + "(?:s|es)?(?!\\w)", _text(text)))


def _goal_values(fact, target):
    field = {k: fact[k] for k in ("fact_id", "field_aliases")}
    for side, other in (("expected", "stale"), ("stale", "expected")):
        if _text(target) in {_text(value) for value in fact[side + "_values"]}:
            return {
                **field,
                "expected_values": fact[side + "_values"],
                "stale_values": fact[other + "_values"],
            }
    return {**field, "expected_values": [str(target)], "stale_values": []}


def opening(task, capture):
    if capture is None:
        return None
    visible = capture.get("controls", [])
    controls = [
        c for c in visible if c.get("generated_ui") and c.get("visible") and c.get("enabled")
    ]
    text = list(capture.get("lines", []))
    text.extend(c.get("name", "") for c in controls)
    text.extend(c.get("label", "") for c in visible)
    contents = " ".join(text)
    records = [r for r in task.pair["evidence_records"] if r["available_from_phase"] == 0]
    decisions = {}
    for slot in task.slots(1)[:2]:
        terms = [slot.replace("_", " "), *ROLE_TERMS.get(slot, ())]
        terms.extend(r["label"] for r in records if r["kind"] == slot)
        decisions[slot] = any(_mentions(contents, word) for word in terms)
    prompt = task.pair["initial_query"]
    criterion = any(
        any(_mentions(prompt, t) for t in group) and any(_mentions(contents, t) for t in group)
        for group in CRITERIA
    )
    target = task.profile.get("initial_target")
    active = True
    if target:
        fact = _goal_values(task.rule["display"][0], target)
        active = any(
            _affirmed(line, match)
            for line in text
            for v in fact["expected_values"]
            for match in _phrase(v).finditer(line)
        )
    enabled = any(
        c.get("evidence_discovery") or c.get("question_target") or c.get("tool_result_id")
        for c in controls
    )
    executed = any(
        a.get("phase") == 0 and a.get("typed_effects") for a in capture.get("actions", [])
    )

    def describes(record, line):
        if not _mentions(line, record["label"]):
            return False
        for field, raw in record["fields"].items():
            for value in raw if isinstance(raw, list) else [raw]:
                if _mentions(line, value) and (
                    _mentions(line, field) or len(_text(value).split()) >= 2
                ):
                    return True
        return False

    compared = [r["id"] for r in records if any(describes(r, line) for line in text)]
    passed = (
        len(decisions) == 2
        and all(decisions.values())
        and criterion
        and active
        and (enabled or executed or len(compared) >= 2)
    )
    return int(passed)


def check_page(task, plan, lines):
    if not lines:
        return None
    declared = _current_catalog_ids(
        _choice_clauses(lines), {r["id"]: r["label"] for r in task.catalog(2)}
    )
    if declared != set(plan.values()):
        return 0
    pairs = list(pairwise(lines))
    return int(
        all(
            _visible_value(f, "expected", lines, pairs)
            and not _visible_value(f, "stale", lines, pairs)
            for f in task.rule["display"]
        )
    )
