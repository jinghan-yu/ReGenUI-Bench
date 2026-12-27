from collections.abc import Mapping
from copy import deepcopy

from .plan_comparison import public_comparisons

EVIDENCE_GUIDANCE_INSTRUCTION = (
    "Reason over the complete combination of options, using the original request, earlier "
    "updates, the current update, and answers actually supplied by the user. For any "
    "public_pair_checks, only listed partners of a checked option satisfy that particular "
    "public relation. An absent row is unassessed; evaluate all other requirements "
    "independently. First check all hard conditions, including relations between "
    "different choices (for example a total cost limit or a required handoff time). Then "
    "apply the user's stated preferences and weights. An update supersedes only what it "
    "changes. Keep applied choices that still fit; distinguish a pending selection from "
    "an applied choice. If evidence or a material preference is missing, show the "
    "specific uncertainty and let the user resolve it. Never substitute an assumption for "
    "an already supplied answer. If a revised constraint invalidates a previously "
    "preferred combination, recommend a grounded replacement. Recommend only actual "
    "option IDs for their own active slots. Present the relevant facts and the tradeoff "
    "in plain language. Recommendations require a user's decision before writeback."
)


def evidence_guidance(observation, app_state, workspace):
    schema = observation.get("submission_schema") or {}
    phase = observation.get("phase", 0)
    slots = {
        field["slot"]: {
            "kind": field["kind"],
            "label": field.get("label") or field["slot"].replace("_", " "),
            "required": field.get("required", True),
            "options": [],
            "selected_id": None,
            "applied_id": None,
        }
        for field in schema.get("selections", [])
    }
    choices = app_state.get("selections") or {}
    tool_slots = {}
    options = {name: {} for name in slots}
    tool_selections = {name: set() for name in slots}
    for key, tool in (app_state.get("tools") or {}).items():
        if not isinstance(tool, Mapping) or tool.get("selection_eligible") is not True:
            continue
        slot = tool.get("benchmark_selection_slot")
        query = tool.get("query") or {}
        if slot not in slots or (query.get("selection_slot") and query["selection_slot"] != slot):
            continue
        tool_slots[key] = slot
        if query.get("phase") is not None and query["phase"] != phase:
            continue
        for row in tool.get("results") or ():
            if (
                not isinstance(row, Mapping)
                or not isinstance(row.get("id"), str)
                or (not row["id"])
            ):
                continue
            identifier = row["id"]
            label = row.get("label") or row.get("title") or identifier
            facts = {
                k: deepcopy(v)
                for k, v in row.items()
                if k not in {"id", "label", "title", "evidence_type"}
            }
            options[slot][identifier] = {"id": identifier, "label": label, "facts": facts}
        chosen = choices.get(key)
        if isinstance(chosen, str) and chosen:
            tool_selections[slot].add(chosen)
    spec = workspace.get("task_spec") or {}
    for receipt in spec.get("app_evidence_receipts") or ():
        if not isinstance(receipt, Mapping) or receipt.get("server_resolved") is not True:
            continue
        slot = tool_slots.get(receipt.get("tool_id"))
        if slot and isinstance(receipt.get("result_id"), str):
            slots[slot]["applied_id"] = receipt["result_id"]
    for slot, detail in slots.items():
        detail["options"] = list(options[slot].values())
        if len(tool_selections[slot]) == 1:
            detail["selected_id"] = next(iter(tool_selections[slot]))
        elif not tool_selections[slot] and isinstance(choices.get(slot), str) and choices[slot]:
            detail["selected_id"] = choices[slot]
    updates = [
        u["message"]
        for u in observation.get("released_updates", ())
        if isinstance(u, Mapping) and isinstance(u.get("message"), str)
    ]
    answers = [
        {k: deepcopy(answer[k]) for k in ("field_id", "label", "value") if k in answer}
        for answer in spec.get("submitted_answers", ())
        if isinstance(answer, Mapping)
        and answer.get("field_id")
        and (answer.get("value") is not None)
    ]
    result = {
        "initial_request": observation.get("initial_query") or "",
        "earlier_updates": updates[:-1],
        "current_update": updates[-1] if updates else None,
        "answered_questions": answers,
        "withdrawn_slots": list(schema.get("withdrawn_slots", ())),
        "slots": slots,
    }
    comparisons = public_comparisons(result)
    if comparisons:
        result["public_pair_checks"] = comparisons
    return result
