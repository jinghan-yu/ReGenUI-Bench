import json
import re

from .model import ModelCall, ProviderError

JSON_RETRY_INSTRUCTION = (
    "\n\nThe previous output could not be parsed as complete JSON. "
    "Generate a more compact, complete JSON object without Markdown code fences "
    "or unescaped double quotes, and preserve all required keys and value types."
)

INSTRUCTION = (
    "You are a cautious user simulator operating the generated application through its visible UI. "
    "Follow phase_completion_contract for the current phase; selection and writeback requirements "
    "apply only to currently released submission slots. In the initial phase without released slots, "
    "a settled persisted proposal with no genuine blocking clarification or decision may be finished; "
    "optional search controls are not obligations. Return exactly one JSON object describing the next "
    "action. Use only the allowed action kinds. click, fill, and select MUST include a target object "
    "that resolves to exactly one visible enabled element. Prefer the element's opaque target_id; "
    "when using role/name also include form_instance, tool_slot, or decision_field_id whenever shown. "
    "Never guess from a numeric index alone; for example "
    '{"action":"click","target":{"target_id":"target-17","role":"button","name":"Search"}}. '
    "Use click for buttons, fill for textboxes, and select only for comboboxes. Copy target_id "
    "exactly from the current observation or selection_review; never construct target_id from an "
    "element index or reuse historical target IDs. When visible_decision.pending is true, choose a "
    "visible decision card, fill its actual fields with known facts, and use its visible "
    "confirmation. If facts are unavailable, use the visible conservative assumptions route rather "
    "than inventing facts. Do not wait, finish_phase, or confirm the final plan while that decision "
    "remains pending. A fill or respond action only enters a value: it does not submit the form or "
    "deliver an answer. After entering an answer, activate that form's visible submit/continue "
    "control. Use current element values and history to avoid repeatedly filling the same field with "
    "the same value. A generic no-information answer supplies no missing business fact. If a "
    "requested fact is unavailable and the interface offers an explicit route to continue with "
    "assumptions, use that visible route and any required confirmation. Do not fabricate an address, "
    "date, credential or preference to satisfy a required field. Resolve visible questions, search "
    "and compare required live tools, select constraint-fitting results, and write selections back "
    "before ending the final phase. Use respond only for an entry in visible_profile_questions, with "
    "its profile_slot and target; the trusted runner supplies its canonical wording. Explanatory plan "
    "text about an unconfirmed preference is not an answer field. If visible_profile_questions is "
    "empty, do not respond or paste profile facts into the main conversation, settings, or optional "
    "notes. Never invent private facts. Use finish_phase only after generation has settled and no "
    "visible decision or required task action remains. Use the task initial_facts dates exactly; do "
    "not invent or shift years. After a live search returns candidates for a released submission "
    "slot, select the required result and write it back before searching the same tool again. Element "
    "metadata marks required fields and their form; fill every required field before clicking that "
    "form's search button. If frozen benchmark candidates and their Select controls are already "
    "visible, inspect and select a constraint-fitting candidate without repeatedly searching or "
    "waiting. Complete one required selection at a time and use the visible write-back control as "
    "soon as the needed selections are ready. Candidate buttons are grouped by visible "
    "tool_slot/tool_label in selection_review; if missing_visible_candidate_groups is non-empty, "
    "select a candidate in a missing group or replace a conflicting selection in an already selected "
    "group. Do not navigate, confirm, wait, write back, or finish yet. At every later phase, first "
    "compare every currently selected candidate against all released public requirements, your "
    "available private profile preferences, and against dependent selections. Replace every conflict "
    "before write-back or finish; selecting only a newly introduced slot does not repair an "
    "incompatible earlier selection. Use the selection_review summary to make this check explicit. "
    "Hard deadlines, budgets, compatibility, availability, and minimum specifications take priority "
    "over soft preferences. Compare each visible candidate number or time against the relevant limit "
    "before selecting. If an earlier choice makes every dependent candidate violate a hard limit, "
    "replace that upstream choice even if a soft preference favors keeping it. Change an already "
    "selected live result at most once per later phase, for each tool group, finish replacing the "
    "other affected groups, and then write the coordinated selections back; never cycle through "
    "candidate cards. When the groups already have selections, replace only a conflict with a "
    "released hard requirement, not a marginal soft improvement. Compare soft preferences before "
    "making each group's first selection. When the accessible name of a result contains 'Selected' or "
    "'✓ Selected', never click that same result again; choose an unselected candidate or continue to "
    "write back. Every introduced required submission slot must appear in the authoritative workspace "
    "before finish_phase; selecting cards or confirming the plan is not a substitute for the visible "
    "write-back control. When no decision is pending, all selections "
    "satisfy the released hard requirements, and a final confirmation control is visible, use "
    "finish_phase instead of exploring unrelated alternatives. The controller performs final "
    "submission after the last phase. Never fill the main conversation prompt to repeat the task or a "
    "phase update: the controller already injected it; use only the specific visible forms and "
    "controls needed to finish the current phase. 'Waiting to search' is an idle state, never a "
    "loading state. If generation_status.loading_marker_stale is true, do not wait solely because a "
    "loading phrase remains visible; inspect the current controls, resolve remaining work, or finish "
    "the phase. A wait action may omit seconds; the runner applies a safe bounded default."
)
WRITEBACK_RULE = (
    "Native write-back buttons may each commit only the slots in writeback_slots. Submit every "
    "pending_native_writeback_slot using its actual visible control; one partial write-back does not "
    "commit other selected groups. Do not repeat a control whose slots are already committed while "
    "other slots remain pending."
)
DISCOVERY_RULE = (
    "Read-only controls marked evidence_discovery may search additional candidate groups while local "
    "selections are pending. This is evidence discovery, not navigation or write-back."
)
REVIEW_CONTEXT = (
    " Use the current observation text and elements to read the displayed candidate facts. Control "
    "names may be brief while their associated facts appear in adjacent Text or summaries. Keep facts "
    "associated with their actual selected candidate; use only currently visible evidence."
)
REVIEW_RULES = (
    "Check on-site and remote attendance separately. Venue Capacity and on-site catering Portions "
    "need only cover on-site attendees. Check remote attendance against the AV provider's Remote "
    "capacity. Include remote attendees in the venue count only if the task explicitly requires them "
    "to attend in person, and in the catering count only if it explicitly requires them to eat on "
    "site. For simultaneous hybrid breakout sessions, both the venue's breakout rooms and the AV "
    "provider's breakout streams must cover the required number of groups. Greater overall capacity "
    "cannot compensate for too few rooms or streams. Streams do not represent additional attendees. "
    "Do not add the stream count to the remote headcount or multiply the headcount by it. "
    "For a transfer to a meeting or event, check that the destination matches the meeting or event "
    "location specified in the task. The transfer must start at the actual arrival airport shown "
    "under Arrives on the outbound flight. Do not use Departs on the return flight for this check. "
    "Check all explicit deadlines. Treat arithmetic results and airport-code equality checks in "
    "verified_visible_comparisons as deterministic facts. Never reverse these comparisons. The "
    "meeting may be in a different area from the hotel. That difference alone does not imply that "
    "the transfer must end at the hotel, that extra local transport is required, or that the "
    "connection is impossible. Check the destination against the hotel only for an explicit hotel "
    "transfer or when the task explicitly requires the transfer to end at the hotel. Do not assume "
    "that locations across groups must match unless explicitly required."
)
WRITEBACK_REVIEW = (
    " Check whether the current selections across all groups meet every hard requirement released "
    "so far. Later updates override earlier values for the same attribute. All other requirements "
    "remain in effect. Use only the user's requirements, known facts about the user and visible "
    "candidates. Do not infer extra restrictions from common sense. Each product card specifies "
    "the model for all units required in that group. A supplier does not count as a device. Use "
    "the required unit count, unit price and available stock to check the budget and quantities. "
    "Treat 'VAT invoice', 'Authorized supplier' and 'Ubuntu supported' as explicit evidence. "
    "Return the reason field first. In at most 150 characters, identify the specific group and "
    "requirement in conflict. Then return the boolean current_selection_meets_hard_requirements. "
    "If a hard requirement is violated, set repair_target_id to the target_id of one visible, unselected "
    "candidate, prioritizing a fix for that conflict. Check route destinations, airport "
    "connections, return deadlines, the budget and dependencies across groups. Checking each "
    "selection in isolation is insufficient. Arrival is the arrival time at the destination. "
    "Departs is the departure airport code. Do not add the flight duration to Arrival. Missing a "
    "soft preference does not violate a hard requirement. When all hard requirements are met, set "
    "repair_target_id to null. Return only JSON."
)
CYCLE_REVIEW = (
    " Check whether the current combination meets all known hard requirements and whether the "
    "proposed replacement is a clearly better fit for a stated preference. Use only the "
    "supplied user requirements and facts on visible cards. Later updates override earlier values "
    "for the same attribute. All other requirements remain in effect. Each selected product card "
    "specifies the model for all units required in that group. The task fixes the purchase "
    "quantity. Do not infer it from the number of selected cards or count a supplier card as a "
    "device. Use the required unit count to check Stock and the stated unit or total price. Do "
    "not report a missing quantity just because one model card covers multiple units. 'VAT invoice' "
    "confirms that a special VAT invoice is available. 'Authorized supplier' confirms an authorized "
    "sales channel. 'Ubuntu supported' confirms Ubuntu support. Do not treat a displayed flag as "
    "unknown or require the title to repeat the customer type. Check the budget, delivery dates, "
    "deadlines, stock, compatibility, minimum specifications and dependencies across groups. Missing "
    "a soft preference does not violate a hard requirement. Do not infer extra conditions from "
    "common sense. Set current_selection_meets_hard_requirements to true only if all known hard "
    "requirements are met. Set it to false if an explicit requirement lacks verifiable evidence. "
    "Set proposed_is_clear_improvement to true only if this single replacement leaves all hard "
    "requirements satisfied and either resolves a hard conflict or better satisfies a stated "
    "preference. Set it to false if the change merely cycles between choices or the improvement "
    "cannot be verified. Return only JSON with the reason field first. In at most 150 characters, check "
    "each item and identify the specific group in conflict or the evidence for improvement. Then "
    "return both booleans. They must agree with the conclusion in the reason field."
)
RESEARCH_REVIEW = (
    " The visible label 'Empirical study' or 'Empirical evaluation' explicitly confirms that the "
    "candidate includes an empirical evaluation. 'Reproducible benchmark' is a separate attribute. "
    "'No reproducible benchmark' does not imply 'No empirical study'. If the only current hard "
    "requirements are public code and empirical evaluation and the candidate explicitly shows "
    "'Public code' and 'Empirical study', do not reject it solely because it lacks a reproducible "
    "benchmark. Reject a candidate on that basis only if the user explicitly requires a "
    "reproducible benchmark. Wording such as 'prioritize' or 'prefer' still indicates a soft "
    "preference. Check public code, full-text access, year, empirical evaluation and reproducible "
    "benchmark separately. None can substitute for another. The field "
    "verified_visible_comparisons.research_evaluation_evidence only reports what the visible "
    "labels say. It does not give the evaluator's verdict."
)
INITIAL_RULE = (
    "This initial phase requires a persisted generated proposal, not a benchmark decision. Once "
    "generation has settled and no genuine blocking clarification or decision remains, you may "
    "request finish_phase; the unchanged runner gate validates the proposal. Search and evidence "
    "browsing are optional in this phase. Generic search controls do not make continued exploration "
    "mandatory. Do not require selection or writeback into slots that have not been released."
)
UPDATE_RULE = (
    "Complete the current released requirements and explicitly write back every required released "
    "submission slot before requesting finish_phase. The unchanged runner gate validates the actual "
    "generated controls, evidence lineage and current decision."
)
SELECTION_RULE = (
    "For currently released submission slots, treat each visible tool group as a separate selection. "
    "Before navigating away, confirming, writing back, waiting, or finishing, every visible group "
    "that offers selectable candidates must contain one selected candidate. Compare every currently "
    "selected candidate against all released public requirements and against dependent selections. "
    "Replace every conflicting earlier selection before write-back or finish; filling a newly "
    "introduced slot alone does not resolve an incompatible existing selection."
)


def _visible_research_evaluation_evidence(selected):
    evidence = []
    for card in selected:
        label = str(card.get("name") or "")

        def flag(phrase: str):
            if re.search("\\bNo\\s+(?:" + phrase + ")\\b", label, flags=re.I):
                return False
            if re.search("\\b(?:" + phrase + ")\\b", label, flags=re.I):
                return True
            return None

        empirical = flag("empirical\\s+(?:study|evaluation)")
        benchmark = flag("reproducible\\s+benchmark")
        if empirical is not None or benchmark is not None:
            evidence.append(
                {
                    "selected_card": label,
                    "empirical_evaluation_explicit": empirical,
                    "reproducible_benchmark_explicit": benchmark,
                }
            )
    return evidence


def _visible_review_comparisons(payload):
    released = list(payload.get("released_public_requirements") or [])

    def people_mentions(pattern: str):
        return [
            int(next((value for value in match.groups() if value is not None)))
            for text in released
            for match in re.finditer(pattern, str(text), flags=re.I)
        ]

    onsite_mentions = people_mentions(
        "\\b(\\d+)\\s+(?:onsite|on[- ]site|in[- ]person)\\s+(?:participants?|attendees|people)\\b(?!\\s+(?:prefer|need|want)\\b)"
    )
    remote_mentions = people_mentions(
        "\\b(\\d+)\\s+(?:remote|online)\\s+(?:participants?|attendees|people)\\b|\\b(\\d+)\\s+(?:people|participants?|attendees)\\s+(?:(?:are\\s+(?:now\\s+)?confirmed\\s+to|will)\\s+)?(?:attend|participate)\\s+(?:remotely|online)\\b"
    )
    onsite = onsite_mentions[-1] if onsite_mentions else None
    remote = remote_mentions[-1] if remote_mentions else None
    selected = list(payload.get("current_selected_candidates") or [])
    labels = [str(card.get("name") or "") for card in selected]
    capacities = []
    for label in labels:
        for metric, value in re.findall(
            "\\b(Remote capacity|Capacity)\\s+(\\d+)", label, flags=re.I
        ):
            required = remote if metric.casefold() == "remote capacity" else onsite
            if isinstance(required, (int, float)) and (not isinstance(required, bool)):
                capacities.append(
                    {
                        "selected_card": label,
                        "metric": metric,
                        "visible_capacity": int(value),
                        "declared_people": required,
                        "comparison": f"{int(value)} >= {required}",
                        "covers_declared_people": int(value) >= required,
                    }
                )
    arrivals = [
        (label, match[0])
        for label in labels
        if (match := re.findall("\\bArrives\\s+([A-Z]{3})\\b", label))
    ]
    transfers = [
        (label, match[0]) for label in labels if (match := re.findall("\\b([A-Z]{3})\\s*→", label))
    ]
    airport_matches = [
        {
            "arrival_flight": flight,
            "arrival_airport": airport,
            "transfer_card": transfer,
            "transfer_origin": origin,
            "same_airport": airport == origin,
        }
        for flight, airport in arrivals
        for transfer, origin in transfers
    ]
    times = {
        f"{int(hour):02d}:{minute}": int(hour) * 60 + int(minute)
        for hour, minute in re.findall(
            "(?<![0-9])([01]?[0-9]|2[0-3]):([0-5][0-9])(?![0-9])",
            json.dumps(payload, ensure_ascii=False),
        )
    }
    comparisons = {
        "capacity_vs_declared_people": capacities,
        "arrival_transfer_airport_matches": airport_matches,
        "time_of_day_minutes": times,
        "time_of_day_ascending": sorted(times, key=times.get),
        "instruction": "Arithmetic and airport-code equality are deterministic visible facts. Do not reverse these comparisons. Do not add group/stream counts to participant counts. These comparisons cover only stated visible attributes, not all hard requirements.",
    }
    research = _visible_research_evaluation_evidence(selected)
    if research:
        comparisons["research_evaluation_evidence"] = research
    return comparisons


def locate(elements, target):
    if not isinstance(target, dict):
        raise ValueError("An action needs a visible target")
    if target.get("target_id"):
        keys = ["target_id"]
    elif target.get("name") and target.get("role"):
        keys = [k for k in ("name", "role", "tool_slot", "decision_field_id") if target.get(k)]
    else:
        raise ValueError("Copy the current target_id or an unambiguous role and name")
    matches = [c for c in elements if c["enabled"] and all(c.get(k) == target[k] for k in keys)]
    if len(matches) != 1:
        raise ValueError("Target must identify one enabled control")
    return matches[0]


def target_of(control):
    return {
        k: control[k]
        for k in (
            "target_id",
            "index",
            "role",
            "name",
            "tool_slot",
            "tool_result_id",
            "decision_field_id",
            "writeback_slots",
        )
        if k in control
    }


def group_controls(elements):
    groups = {}
    for c in elements:
        if not c.get("tool_result_id"):
            continue
        slot = c["tool_slot"]
        group = groups.setdefault(
            slot, {k: c[k] for k in ("tool_slot", "tool_id", "tool_kind", "tool_label")}
        )
        group.setdefault("selected", [])
        group.setdefault("available", [])
        item = target_of(c)
        if c["aria_pressed"]:
            group["selected"].append({**item, "enabled": False})
        elif c["enabled"]:
            group["available"].append(item)
    return list(groups.values())


class Simulator:
    def __init__(self, model, task):
        self.model = model
        self.facts = {r["slot"]: r["facts"] for r in task.profile["answers"]}
        self.answers = {r["slot"]: r["answer"] for r in task.profile["answers"]}
        self.phase = None
        self.calls = 0

    def observe(self, obs, view, tree, history, remaining):
        phase = obs["phase"]
        if phase != self.phase:
            self.calls = 0
            self.phase = phase
        elements = view["controls"]
        enabled = [c for c in elements if c["enabled"]]
        questions = [
            {"profile_slot": c["question_target"], "target": target_of(c)}
            for c in enabled
            if c.get("question_target")
        ]
        fields = [
            {"target": target_of(c), "required": True, "filled": bool(c.get("value"))}
            for c in enabled
            if c.get("question_target") and c.get("required")
        ]
        choices = [
            {"target": target_of(c), "selected": False} for c in enabled if c.get("decision_option")
        ]
        pending = bool(choices or fields)
        slots = obs.get("submission_schema", {}).get("selections", [])
        groups = group_controls(elements)
        selected = [c for g in groups for c in g["selected"]]
        available = [c for g in groups for c in g["available"]]
        write = [target_of(c) for c in enabled if c.get("writeback_slots")]
        discovery = [target_of(c) for c in enabled if c.get("evidence_discovery")]
        missing = [
            {k: v for k, v in g.items() if k.startswith("tool_")}
            for g in groups
            if not g["selected"]
        ]
        updates = obs["released_updates"]
        task = {
            **obs,
            "phase_count": 3,
            "submission_slots": slots,
            "update": {**updates[-1], "release_phase": phase} if phase else None,
        }
        actions = ["click", "fail"]
        if any(c["role"] == "textbox" for c in enabled):
            actions.append("fill")
        if questions:
            actions.append("respond")
        if not pending:
            actions.append("finish_phase")
        review = {
            "required_before_write_back_or_finish": bool(slots),
            "review_seen_this_phase": bool(groups),
            "review_navigation_controls": [],
            "released_public_requirements": [
                obs["initial_query"],
                *(u["message"] for u in updates),
            ],
            "currently_selected_candidates": selected,
            "available_candidate_controls": available,
            "visible_candidate_groups": groups,
            "missing_visible_candidate_groups": missing,
            "write_back_controls": write,
            "instruction": SELECTION_RULE,
        }
        system = INSTRUCTION
        if write:
            applied = view["applied"]
            review["pending_native_writeback_slots"] = sorted(
                c["tool_slot"]
                for c in selected
                if applied.get(c["tool_slot"]) != c["tool_result_id"]
            )
            review["instruction"] += " " + WRITEBACK_RULE
            system += " " + WRITEBACK_RULE
        if discovery:
            review["read_only_discovery_controls"] = discovery
            review["instruction"] += " " + DISCOVERY_RULE
            system += " " + DISCOVERY_RULE
        payload = {
            "task": task,
            "phase_completion_contract": {
                "phase": phase,
                "released_submission_slots": [r["slot"] for r in slots],
                "initial_proposal_only": not phase,
                "rule": UPDATE_RULE if phase else INITIAL_RULE,
            },
            "private_profile_facts": self.facts,
            "observation": {
                "text": "\n".join(view["lines"])[:12000],
                "elements": elements,
                "accessibility": tree,
            },
            "history": history[-12:],
            "allowed_actions": sorted(actions),
            "visible_decision": {
                "pending": pending,
                "choices": choices,
                "fields": fields,
                "confirmations": [],
            },
            "visible_profile_questions": questions,
            "selection_review": review,
            "budget": {
                "model_calls_used_this_phase": self.calls,
                "actions_remaining": remaining,
            },
            "generation_status": {
                "loading_marker_visible": False,
                "loading_marker_stale": False,
                "stable_observations": 0,
                "instruction": "No loading marker is visible. Complete remaining visible task actions or use finish_phase if the current phase is ready.",
            },
        }
        return system, payload

    def review(self, payload, proposed=None):
        choices = payload["selection_review"]
        selected = choices["currently_selected_candidates"]
        data = {
            "task": payload["task"],
            "released_public_requirements": choices["released_public_requirements"],
            "private_profile_requirements": self.answers,
            "current_selected_candidates": selected,
            "observation": payload["observation"],
        }
        if proposed:
            data.update(
                selected_cards_are_group_choices_not_unit_counts=True, proposed_change=proposed
            )
        else:
            data.update(
                visible_candidate_groups=choices["visible_candidate_groups"],
                instruction="Check all cumulative hard requirements before ending this phase. An identical write-back cannot repair a conflicting selection; choose an actual replacement when needed.",
            )
        system = REVIEW_RULES + (CYCLE_REVIEW if proposed else WRITEBACK_REVIEW)
        comparisons = _visible_review_comparisons(data)
        if comparisons.get("research_evaluation_evidence"):
            system += RESEARCH_REVIEW
        times = comparisons["time_of_day_minutes"]
        if times and not proposed:
            data.update(
                time_of_day_minutes=times,
                time_of_day_ascending=comparisons["time_of_day_ascending"],
                time_comparison_instruction="Minute values are authoritative for times on the same date and timezone; smaller values are earlier.",
            )
        data["verified_visible_comparisons"] = comparisons
        purpose = (
            "user_simulator_writeback_review_cycle"
            if proposed
            else "user_simulator_writeback_review"
        )
        system_prompt = system + REVIEW_CONTEXT
        for attempt in (1, 2):
            self.calls += 1
            call = ModelCall(
                system_prompt if attempt == 1 else system_prompt + JSON_RETRY_INSTRUCTION,
                data,
                purpose,
                temperature=0,
                max_tokens=800,
            )
            try:
                return self.model(call).json()
            except ProviderError:
                if attempt == 2:
                    raise

    def decide(self, action, payload):
        kind = action.get("action")
        if kind not in payload["allowed_actions"]:
            raise ValueError("Choose an allowed action")
        if kind == "fail":
            return None
        elements = payload["observation"]["elements"]
        review = payload["selection_review"]
        writes = review["write_back_controls"]
        if kind == "finish_phase":
            if len(writes) == 1:
                return locate(elements, writes[0]), None
            c = next((x for x in elements if not x["generated_ui"] and x["enabled"]), None)
            if not c:
                raise ValueError("Complete and apply the current choices first")
        else:
            c = locate(elements, action.get("target"))
        if c["role"] == "textbox":
            if kind not in {"fill", "respond"}:
                raise ValueError("Use fill or respond on a textbox")
            slot = c.get("question_target")
            if kind == "respond" and (not slot or action.get("profile_slot") != slot):
                raise ValueError("Respond to one of the visible profile questions")
            if slot:
                return c, None
            value = action.get("value")
            sources = [*review["released_public_requirements"], payload["observation"]["text"]]
            if (
                not isinstance(value, str)
                or not value.strip()
                or len(value) > 100
                or not any(value.casefold() in s.casefold() for s in sources)
            ):
                raise ValueError("Search with a visible keyword")
            return c, value
        if kind not in {"click", "finish_phase"}:
            raise ValueError("Use click for buttons")
        if not c["generated_ui"] and self.phase:
            if (
                review["missing_visible_candidate_groups"]
                or not review["currently_selected_candidates"]
            ):
                raise ValueError("Review the complete plan before finishing")
            result = self.review(payload)
            if result.get("current_selection_meets_hard_requirements") is not True:
                review["cycle_review_feedback"] = {
                    "reason": str(result.get("reason") or "")[:500],
                    "current_selection_meets_hard_requirements": False,
                }
                repair = locate(elements, {"target_id": result.get("repair_target_id")})
                if not repair.get("tool_result_id") or repair.get("aria_pressed"):
                    raise ValueError("The review needs a different visible candidate")
                return repair, None
        if (
            c.get("tool_result_id")
            and len(writes) == 1
            and not review["missing_visible_candidate_groups"]
        ):
            previous = [item["action"].get("target", {}) for item in payload["history"][-2:]]
            if (
                len(previous) == 2
                and previous[0].get("tool_result_id") == c["tool_result_id"]
                and previous[1].get("tool_slot") == c["tool_slot"]
                and previous[1].get("tool_result_id")
                and previous[1]["tool_result_id"] != c["tool_result_id"]
            ):
                result = self.review(payload, target_of(c))
                if (
                    result.get("current_selection_meets_hard_requirements") is True
                    and result.get("proposed_is_clear_improvement") is False
                ):
                    return locate(elements, writes[0]), None
        return c, None

    def choose(self, observation, view, tree, history, remaining):
        system, payload = self.observe(observation, view, tree, history, remaining)
        for purpose in ("user_simulator_action", "user_simulator_action_repair"):
            self.calls += 1
            result = self.model(ModelCall(system, payload, purpose, temperature=0, max_tokens=1200))
            try:
                return self.decide(result.json(), payload)
            except (ValueError, ProviderError) as error:
                if "protocol_repair" in payload:
                    raise
                payload = {**payload, "protocol_repair": {"error": str(error)}}
