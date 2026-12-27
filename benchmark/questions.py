import re


def _canonical_target(value: str) -> str:
    return "".join(re.findall("[\\w]+", value.lower(), flags=re.UNICODE))


_QUESTION_TOPICS = {
    "booking channel": "booking channel|contact method|communication (?:channel|mode|method)|when communicat|how .* (?:contact|book)|voice calls?|phone calls?|text exchanges?|by (?:phone|text)|booking chat",
    "handover arrangement": "handover|hand[ -]?off|step[ -]?free|vehicle[ -]?side|wheelchair|accessible (?:entrance|desk)",
    "receipt format": "receipt|invoic(?:e|ing)|separate bills|itemi[sz]ed|consolidated bill",
    "accepted payment": "\\bpay(?:ment|ing)?\\b|bank transfer|credit card|debit card|corporate card|purchase order|cash",
    "identification color": "identification colou?r|colou?r (?:of|for) (?:the |your )?(?:badge|tag)|(?:badge|tag) colou?r",
    "materials theme": "materials? theme|theme colou?r|colou?r theme|palette",
    "contact office by station": "\\blocation\\b|(?:near|by|at) (?:a |the )?station|contact office",
    "reproduction package": "reproducib|reproduction|replication",
    "citation style": "citation|bibliograph|author.date|numbered references",
    "service client": "service client|operating system|device|tablet|\\bOS\\b",
    "daylight": "daylight|sunlight|natural light",
    "decor style": "decora?ti|d[eé]cor|aesthetic|interior style",
}
_ACCESS_FIELDS = {"accessibility", "access_requirement"}


def public_answer_record(records, target, prompt, phase):
    records = list(records)
    declared = str(target).strip().casefold()
    normalized = _canonical_target(declared)
    question = re.sub("[_–—-]+", " ", str(prompt).casefold()).strip()
    topics = {
        topic
        for topic, pattern in _QUESTION_TOPICS.items()
        if re.search(pattern, question, re.IGNORECASE)
    }

    def subtopics(record):
        return {str(a).casefold() for a in record.get("aliases", ())} & _QUESTION_TOPICS.keys()

    matches = [
        r
        for r in records
        if normalized in {_canonical_target(str(k)) for k in [r["slot"], *r.get("aliases", ())]}
    ]
    if len(matches) > 1:
        return None
    if matches and int(matches[0].get("available_from_phase", 0)) <= phase:
        record = matches[0]
        known = subtopics(record)
        if (
            record.get("aliases")
            and record["slot"] in {"color_preference", "theme_color"}
            and (not known)
        ):
            known = {
                "identification color"
                if record["slot"] == "color_preference"
                else "materials theme"
            }
        if not known:
            return record
        generic = re.fullmatch(
            "(?:(?:your answer|answer|your response|your question)(?:\\s*/\\s*(?:question detail|requirement|preference|answer value))?|please (?:answer|clarify))[.!]?",
            question,
        )
        names = [
            str(n).replace("_", " ").casefold()
            for n in (record["slot"], *record.get("aliases", ()))
        ]
        named = any(
            re.fullmatch(
                "(?:what (?:is|are) (?:the|your) |any |visible question about |please answer )?"
                + re.escape(name)
                + "[?.!]?",
                question,
            )
            for name in names
        )
        if generic or named or (len(topics) == 1 and bool(known & topics)):
            return record
        if (
            not topics
            and record["slot"] in {"color_preference", "theme_color"}
            and re.search("\\bcolou?r preferences?\\b", question)
        ):
            return record
    if declared not in _ACCESS_FIELDS or len(topics) != 1:
        return None
    alternatives = [
        r
        for r in records
        if r["slot"] in _ACCESS_FIELDS
        and int(r.get("available_from_phase", 0)) <= phase
        and subtopics(r) & topics
    ]
    return alternatives[0] if len(alternatives) == 1 else None
