import re

_TOPICS = (
    ("invoice_requirement", "\\b(invoice|invoicing|receipt|billing)\\b"),
    ("citation_style", "\\b(citation|bibliographic style|reference format)\\b"),
    ("os_compatibility", "\\b(os|operating system|platform compatibility)\\b"),
    ("charger_preference", "\\b(charger|charging connector|charging port)\\b"),
    ("reproducibility_preference", "\\b(reproducibility|reproducible|replication materials)\\b"),
    ("access_requirement", "\\b(licen[cs]e|permission|open access|access rights)\\b"),
    ("accessibility", "\\b(accessibility|wheelchair|step free|accessible entrance)\\b"),
    ("airport_preference", "\\b(airport|airfield)\\b"),
    ("airline_preference", "\\b(airline)\\b"),
    ("location_preference", "\\b(neighbou?rhood|district|location|hotel area)\\b"),
    ("sunlight_preference", "\\b(sunlight|daylight|natural light)\\b"),
    ("return_deadline", "\\b(return time|return deadline|latest return)\\b"),
    ("decor_style", "\\b(decor|interior style|decoration)\\b"),
    ("theme_color", "\\b(theme colou?r)\\b"),
    ("color_preference", "\\b(colou?r)\\b"),
)


def _natural(value):
    return re.sub("[-_]+", " ", str(value)).strip()


def question_topic_for_fact(key, values, allowed):
    name = _natural(key).casefold()
    for target, terms in _TOPICS:
        if target in allowed and (
            re.search(terms, name)
            or (
                target == "accessibility"
                and any(re.search(terms, _natural(v), re.IGNORECASE) for v in values)
            )
        ):
            return target
    if (
        "accessibility" in allowed
        and re.search("\\b(channel|communication mode)\\b", name)
        and any(re.search("\\b(text|written|captioned)\\b", str(v), re.IGNORECASE) for v in values)
        and any(re.search("\\b(phone|voice|audio)\\b", str(v), re.IGNORECASE) for v in values)
    ):
        return "accessibility"
    return None


_ALIASES = {
    "access_requirement": ("access permissions",),
    "accessibility": ("wheelchair", "step-free"),
    "airline_preference": ("preferred airline", "carrier preference"),
    "airport_preference": ("preferred airport",),
    "charger_preference": ("charging preference",),
    "citation_style": ("citation format",),
    "color_preference": ("colour preference", "preferred color"),
    "decor_style": ("decoration style", "decorating style"),
    "invoice_requirement": ("invoice requirements",),
    "location_preference": ("hotel area preference", "preferred neighborhood", "preferred area"),
    "os_compatibility": ("operating system compatibility",),
    "reproducibility_preference": ("reproducible results",),
    "return_deadline": ("latest return",),
    "sunlight_preference": ("natural light preference",),
    "theme_color": ("theme colour",),
}


def question_target(field, topics):
    unknown = "unsupported_public_question"
    explicit = {
        str(field.get(k) or "").strip()
        for k in ("question_target", "clarification_target", "profile_slot", "target")
    }
    explicit.discard("")
    if explicit:
        return next(iter(explicit)) if len(explicit) == 1 and explicit.issubset(topics) else unknown
    identity = str(field.get("id") or "").strip()
    if identity in topics:
        return identity
    text = (
        " ".join(str(field.get(k) or "") for k in ("id", "prompt", "label"))
        .replace("_", " ")
        .casefold()
    )
    matches = {
        key
        for key in topics
        if any(t in text for t in (key.replace("_", " "), *_ALIASES.get(key, ())))
    }
    if ("wheelchair" in text or "step-free" in text) and not re.search(
        "permission|licensed|licensing|authorization|credential|(?:data|dataset|code|repository) access",
        text,
    ):
        matches.discard("access_requirement")
    prompt = str(field.get("prompt") or "").strip()
    if re.search(r"(?:arrival|destination)\s+airport", prompt, re.I):
        if re.search(r"(?:departure|origin)\s+(?:airport|city|and\b)", prompt, re.I) or matches - {
            "airport_preference"
        }:
            return unknown
        if re.fullmatch(
            r"(?:(?:please\s+)?(?:choose|select)\s+(?:(?:the|your)\s+)?|(?:which|what)\s+(?:is\s+)?(?:(?:the|your)\s+)?)?(?:arrival|destination)\s+airport(?:\s+(?:preference|choice))?\s*[?.:]?",
            prompt,
            re.I,
        ):
            matches.add("airport_preference")
    return next(iter(matches)) if len(matches) == 1 else unknown
