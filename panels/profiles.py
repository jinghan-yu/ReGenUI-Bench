PROFILES = {
    "travel_planning": {
        "id": "travel_booking",
        "label": "Travel planning",
        "default_title": "Travel plan",
        "artifact_kind": "itinerary",
        "navigation_label": "Plan",
        "task_input_key": "travel_query",
        "artifact_schema_guidance": "workspace_artifact uses an itinerary structure: "
        "metrics are cards with stable IDs; timeline is a "
        "daily array whose entries contain stable id, label, "
        "title, summary, morning, afternoon, evening, meta, "
        "fallback, and image_query fields; each time-of-day "
        "field is an object with time, title, location, "
        "transport, walk_minutes, rest, and cost; lodging is "
        "an object with area, type, nights, elevator, "
        "station_walk_minutes, budget, transport, note, and "
        "status; sections hold non-daily budget, booking, and "
        "risk information. image_query must be a search "
        "intent, never an image URL.",
        "input_labels": {
            "origin": "Origin",
            "destination": "Destination",
            "departureDate": "Departure date",
            "returnDate": "Return date",
            "city": "Hotel city",
            "countryCode": "Country/region",
            "checkin": "Check-in date",
            "checkout": "Check-out date",
            "adults": "Adults",
            "children": "Children",
            "childrenAges": "Children's ages",
            "rooms": "Rooms",
            "budget": "Total budget",
        },
        "agent_roles": [
            {
                "id": "route_access",
                "name": "Route and accessibility agent",
                "focus": "Check daily routes, transfers, exertion, and "
                "accessibility constraints",
                "source_family": "mobility",
            },
            {
                "id": "booking_budget",
                "name": "Booking and budget agent",
                "focus": "Check real flight and hotel dependencies, price "
                "evidence, and budget limits",
                "source_family": "commerce",
            },
            {
                "id": "experience_risk",
                "name": "Experience and risk agent",
                "focus": "Balance traveler experience, safety, pacing, and "
                "reversible alternatives",
                "source_family": "experience",
            },
        ],
        "workspace_panels": [
            {
                "title": "Daily plan",
                "purpose": "Maintain daily activities, transfers, rest "
                "pacing, and alternatives",
            },
            {
                "title": "Budget and bookings",
                "purpose": "Distinguish estimates, live candidates, and "
                "traceable selections written back",
            },
            {
                "title": "Risks and disagreements",
                "purpose": "Preserve preference conflicts, verification "
                "gaps, and recovery branches",
            },
        ],
        "default_app_slots": [
            {
                "id": "flight_booking",
                "kind": "flight",
                "label": "Flight booking",
                "description": "Search and compare live flights for the trip dates",
                "capability": "flight_search_and_booking",
                "read_only": True,
            },
            {
                "id": "hotel_booking",
                "kind": "hotel",
                "label": "Hotel booking",
                "description": "Search and compare live hotels at the destination",
                "capability": "hotel_search_and_booking",
                "read_only": True,
            },
        ],
        "planner_guidance": "Extract travel inputs: origin, destination, departureDate, "
        "returnDate, city, countryCode, checkin, checkout, adults, "
        "children, rooms, and childrenAges. Use YYYY-MM-DD dates; "
        "count seniors as adults; normalize the total budget as "
        "budget; never invent facts the user did not provide.",
        "orchestrator_guidance": "Generate an itinerary and preserve one timeline entry "
        "per requested day. Each item includes stable id, label, "
        "title, summary, morning, afternoon, evening, meta, "
        "fallback, and image_query fields. For a useful daily "
        "plan, morning, afternoon, and evening should be objects "
        "with time, title, location, transport, walk_minutes, "
        "rest, and cost fields rather than one short sentence. "
        "Also include a lodging object with name only when "
        "evidenced, plus area, type, nights, elevator, "
        "station_walk_minutes, budget, transport, note, and "
        "status. Call only still-valid backend flight and hotel "
        "results live evidence; keep separate flight and hotel "
        "App slots.",
    },
    "event_organization": {
        "id": "event_organization",
        "label": "Event organization",
        "default_title": "Event execution plan",
        "artifact_kind": "roadmap",
        "navigation_label": "Event plan",
        "task_input_key": "event_query",
        "artifact_schema_guidance": "workspace_artifact uses a roadmap structure: "
        "timeline represents preparation or on-site phases "
        "and each item contains only stable id, label, "
        "title, summary, meta, and fallback fields; "
        "sections hold owners, resource dependencies, "
        "approvals, and risks.",
        "input_labels": {
            "event_name": "Event name",
            "city": "Host city",
            "venue": "Venue",
            "start_date": "Start time",
            "end_date": "End time",
            "attendees": "Attendees",
            "budget": "Event budget",
        },
        "agent_roles": [
            {
                "id": "program",
                "name": "Program and experience agent",
                "focus": "Design the flow, content pacing, and attendee experience",
                "source_family": "program",
            },
            {
                "id": "operations",
                "name": "Venue and operations agent",
                "focus": "Check venue, supplier, staffing, and on-site dependencies",
                "source_family": "operations",
            },
            {
                "id": "event_risk",
                "name": "Budget and risk agent",
                "focus": "Check budget, safety, permits, and emergency recovery paths",
                "source_family": "risk",
            },
        ],
        "workspace_panels": [
            {
                "title": "Flow and milestones",
                "purpose": "Maintain preparation phases and the on-site run-of-show",
            },
            {
                "title": "Resource coordination",
                "purpose": "Maintain venue, staffing, supplier, and timing dependencies",
            },
            {
                "title": "Risk and approvals",
                "purpose": "Maintain budget, safety, permits, and escalation decisions",
            },
        ],
        "default_app_slots": [
            {
                "id": "venue_search",
                "kind": "venue",
                "label": "Venue search",
                "description": "Search for traceable event venues by "
                "city and location; capacity, "
                "availability, and pricing require venue "
                "confirmation",
                "capability": "venue_search",
                "read_only": True,
            },
            {
                "id": "venue_access",
                "kind": "access",
                "label": "Venue access and amenities",
                "description": "Search for public transit, parking, and "
                "event amenities near the venue",
                "capability": "venue_access_search",
                "read_only": True,
            },
        ],
        "planner_guidance": "Extract the event name, timing, city or venue, attendance, "
        "budget, and hard operational constraints; leave unknown "
        "facts empty.",
        "orchestrator_guidance": "Generate a roadmap centered on phases, owners, "
        "dependencies, the on-site run-of-show, and emergency "
        "triggers; do not generate a daily travel itinerary or "
        "flight and hotel tools.",
    },
    "product_procurement": {
        "id": "product_procurement",
        "label": "Procurement decision",
        "default_title": "Procurement comparison and execution plan",
        "artifact_kind": "comparison",
        "navigation_label": "Procurement plan",
        "task_input_key": "procurement_query",
        "artifact_schema_guidance": "workspace_artifact uses a comparison structure: "
        "timeline must be empty; metrics summarize key "
        "constraints or comparisons; sections hold the "
        "requirements baseline, candidate matrix, "
        "evidence, costs, and approvals, with stable IDs "
        "for every section and item.",
        "input_labels": {
            "item": "Item",
            "quantity": "Quantity",
            "specifications": "Specifications",
            "budget": "Budget",
            "deadline": "Delivery deadline",
            "delivery_location": "Delivery location",
        },
        "agent_roles": [
            {
                "id": "requirements",
                "name": "Requirements and specifications agent",
                "focus": "Freeze mandatory specifications, quantities, and acceptance criteria",
                "source_family": "requirements",
            },
            {
                "id": "sourcing",
                "name": "Supplier and cost agent",
                "focus": "Compare sources, total cost of ownership, and delivery terms",
                "source_family": "sourcing",
            },
            {
                "id": "procurement_risk",
                "name": "Compliance and risk agent",
                "focus": "Check qualifications, contracts, continuity of "
                "supply, and alternatives",
                "source_family": "risk",
            },
        ],
        "workspace_panels": [
            {
                "title": "Requirements baseline",
                "purpose": "Maintain specifications, quantity, budget, and acceptance criteria",
            },
            {
                "title": "Supplier matrix",
                "purpose": "Compare price, delivery, quality, and evidence sources",
            },
            {
                "title": "Approval and execution",
                "purpose": "Maintain approval gates, contract risks, and "
                "pre-order confirmations",
            },
        ],
        "default_app_slots": [
            {
                "id": "supplier_catalog",
                "kind": "supplier",
                "label": "Products and sources",
                "description": "Search for real products and retail "
                "sources that match the specifications",
                "capability": "supplier_search",
                "read_only": True,
            },
            {
                "id": "quote_comparison",
                "kind": "quote",
                "label": "Live retail quotes",
                "description": "Compare traceable prices, stock status, "
                "and merchants for the same product",
                "capability": "quote_comparison",
                "read_only": True,
            },
        ],
        "planner_guidance": "Extract the item, quantity, specifications, budget, "
        "deadline, delivery location, and compliance requirements; "
        "never treat unverified quotes as facts.",
        "orchestrator_guidance": "Generate a comparison using stable candidate IDs to "
        "compare specification fit, evidence, lifecycle cost, "
        "delivery, and risk; do not generate travel fields.",
    },
    "rental_relocation": {
        "id": "rental_relocation",
        "label": "Rental relocation",
        "default_title": "Rental and relocation plan",
        "artifact_kind": "checklist",
        "navigation_label": "Relocation plan",
        "task_input_key": "relocation_query",
        "artifact_schema_guidance": "workspace_artifact uses a checklist structure: "
        "timeline must be empty; sections separately express "
        "property candidates, moving tasks, contracts, and "
        "costs, and each item contains stable id, title, "
        "content, and meta fields.",
        "input_labels": {
            "origin": "Current location",
            "destination": "Target area",
            "move_date": "Move date",
            "household_size": "Household size",
            "housing_budget": "Housing budget",
            "move_budget": "Moving budget",
            "requirements": "Housing requirements",
        },
        "agent_roles": [
            {
                "id": "housing",
                "name": "Housing match agent",
                "focus": "Compare areas, layouts, commutes, and hard housing constraints",
                "source_family": "housing",
            },
            {
                "id": "move_ops",
                "name": "Moving operations agent",
                "focus": "Plan packing, transport, handover, and utility transitions",
                "source_family": "operations",
            },
            {
                "id": "relocation_risk",
                "name": "Cost and contract agent",
                "focus": "Check leases, deposits, fees, timing, and recovery plans",
                "source_family": "risk",
            },
        ],
        "workspace_panels": [
            {
                "title": "Housing candidates",
                "purpose": "Maintain candidate properties, commutes, and housing constraints",
            },
            {
                "title": "Moving task graph",
                "purpose": "Maintain packing, transport, handover, and dependencies",
            },
            {
                "title": "Contracts and costs",
                "purpose": "Maintain leases, deposits, budgets, and confirmation gates",
            },
        ],
        "default_app_slots": [
            {
                "id": "property_search",
                "kind": "property",
                "label": "Live property search",
                "description": "Search Elron's public catalog of "
                "furnished rentals, currently concentrated "
                "in Switzerland",
                "capability": "property_search",
                "read_only": True,
            },
            {
                "id": "neighborhood_search",
                "kind": "neighborhood",
                "label": "Neighborhood amenities",
                "description": "Search for transit, schools, healthcare, "
                "and daily services near the target area",
                "capability": "neighborhood_search",
                "read_only": True,
            },
            {
                "id": "moving_service",
                "kind": "moving",
                "label": "Moving service directory",
                "description": "Search for traceable moving services near "
                "the target area; availability and quotes "
                "require merchant confirmation",
                "capability": "moving_service_search",
                "read_only": True,
            },
        ],
        "planner_guidance": "Extract the current location, target area, move date, "
        "household size, housing and moving budgets, and "
        "non-negotiable constraints.",
        "orchestrator_guidance": "Generate a checklist that separates housing choices "
        "from the moving task graph and explicitly records "
        "dependencies, confirmations, compensation, and "
        "rollback points. OpenStreetMap results verify only "
        "locations, amenities, and service listings; never "
        "present them as available rentals, mover availability, "
        "or quotes.",
    },
    "research_to_action": {
        "id": "research_to_action",
        "label": "Research to action",
        "default_title": "Research and action workspace",
        "artifact_kind": "roadmap",
        "navigation_label": "Action roadmap",
        "task_input_key": "research_query",
        "artifact_schema_guidance": "workspace_artifact uses a roadmap structure: "
        "timeline represents milestones from research to "
        "decision to action, and each item contains only "
        "stable id, label, title, summary, meta, and "
        "fallback fields; sections hold sources, "
        "counterevidence, conclusion boundaries, and "
        "actions.",
        "input_labels": {
            "question": "Research question",
            "decision": "Target decision",
            "deadline": "Decision deadline",
            "audience": "Audience",
            "deliverable": "Deliverable",
            "evidence_constraints": "Evidence constraints",
        },
        "agent_roles": [
            {
                "id": "evidence",
                "name": "Evidence research agent",
                "focus": "Search for and distinguish source quality, facts, and uncertainty",
                "source_family": "evidence",
            },
            {
                "id": "research_critic",
                "name": "Counterevidence and boundaries agent",
                "focus": "Find counterexamples, extrapolation limits, and missing evidence",
                "source_family": "critique",
            },
            {
                "id": "action",
                "name": "Decision and action agent",
                "focus": "Turn research conclusions into executable steps, "
                "ownership, and validation points",
                "source_family": "action",
            },
        ],
        "workspace_panels": [
            {
                "title": "Evidence map",
                "purpose": "Maintain sources, conclusions, "
                "counterevidence, and confidence boundaries",
            },
            {
                "title": "Decision memo",
                "purpose": "Maintain candidate directions, tradeoffs, and open decisions",
            },
            {
                "title": "Action roadmap",
                "purpose": "Maintain tasks, owners, deadlines, and feedback loops",
            },
        ],
        "default_app_slots": [
            {
                "id": "evidence_search",
                "kind": "research",
                "label": "Scholarly evidence search",
                "description": "Search OpenAlex for traceable papers, "
                "authors, years, and citation metadata",
                "capability": "evidence_search",
                "read_only": True,
            }
        ],
        "planner_guidance": "Extract the research question, target decision, time "
        "range, audience, deliverable, and evidence constraints; "
        "never present model memory as retrieved evidence.",
        "orchestrator_guidance": "Generate a roadmap connecting evidence conclusions, "
        "remaining disagreements, and executable actions; "
        "state the trigger and validation method for each "
        "action.",
    },
}

TOOL_CONTRACT = {
    "search_evidence": {
        "arguments": {
            "query": {"type": "string", "default": ""},
            "kind": {"type": ["string", "null"], "default": None},
            "limit": {
                "type": "integer",
                "minimum": 1,
                "maximum": 5,
                "default": 5,
                "boolean_allowed": False,
            },
        },
        "requires": "At least one nonempty query or explicit evidence kind.",
        "matching": "The query is an alphanumeric-normalized literal substring of the "
        "public record JSON, not a natural-language constraint solver. A "
        "nonempty query may return no records even when other evidence exists.",
        "browse": "With an explicit evidence kind, query='' returns that kind's available "
        "records up to limit. With no kind, a nonempty query is required; there "
        "is no unfiltered all-kind inventory endpoint.",
        "kind_rule": "A kind may be actor-declared or read from a currently released "
        "submission slot. Unknown kinds return an empty array. No "
        "task-specific hidden kind inventory is supplied.",
        "empty_result": "An empty result is a completed search with zero matches, not a "
        "transport failure or evidence that the entire task has no "
        "candidates.",
        "unknown_kind_result": [],
        "ordering": "Deterministic shared-prefix order; at most the requested limit.",
        "phase_rule": "Only evidence available in the current released phase is returned.",
        "selection_rule": "Before a slot is released, discovered evidence is inspection "
        "only. Once a matching public submission slot is released, the "
        "user may explicitly select/write back any previously discovered "
        "ID whose record kind matches that slot and is still available. "
        "A fresh slot-bound search is not required.",
    },
    "inspect_evidence": {
        "arguments": {"evidence_id": {"type": "string"}},
        "phase_rule": "Unknown or not-yet-released evidence IDs are rejected.",
    },
    "ask_user": {
        "arguments": {
            "target": {"type": "string", "nonempty": True},
            "prompt": {"type": "string", "nonempty": True},
        },
        "target_rule": "One actor-declared target per canonical question; the public ontology is "
        "guidance, not a private allowlist.",
        "unknown_or_unavailable_answer": "There is no additional information available for this "
        "question.",
        "submission_rule": "Submitting a genuine question counts once; filling a field alone does "
        "not submit it.",
    },
    "state": {
        "episode_identity": "Shared public prefix only.",
        "phase_rule": "The evaluator releases phases after checkpoints; browser/actor requests "
        "cannot advance phase.",
        "slot_rule": "Submission slots come only from the currently released public schema. Phase 0 "
        "has no submission slots.",
    },
}

PUBLIC_SCOPE = {
    "evidence_search_ui": {
        "browse_action": "Browse available options",
        "browse_rule": "For an explicitly declared public tool kind, browse with an "
        "empty query and the current result limit.",
        "filter_rule": "The optional text query matches a literal substring of public "
        "evidence, not natural-language constraints.",
        "kind_rule": "Use only an actor-declared public tool kind or a kind in the "
        "currently released public submission schema. No hidden kind "
        "inventory is supplied.",
        "query_only_rule": "Without an explicit kind, a nonempty query is still "
        "required; there is no browse-all action.",
    },
    "query_only_app": {
        "id": "frozen_evidence_search",
        "kind": "",
        "label": "Public evidence discovery",
        "description": "Search current public evidence by keywords when its kind is uncertain.",
    },
    "planning_guidance": [
        "Use the current released observation. Do not invent future submission slots.",
        "The evidence API needs at least one of a nonempty query or an explicit kind; "
        "both are allowed. Business dates, addresses and provider credentials are not "
        "required by this search contract.",
        "For a known public evidence kind, use Browse available options to inspect "
        "current records before applying a text filter. Browse submits an empty query "
        "even when a filter is filled. Inspect returned fields to assess task "
        "constraints. When the kind is uncertain, use a query-only search rather than "
        "guessing a registry. The query_only_app descriptor can be included in "
        "workspace_artifact.tools; it requires keywords, not a kind inventory.",
        "Empty results are valid. Try at most one materially different discovery query; "
        "then show the evidence limitation instead of repeating the same search or "
        "inventing records.",
        "Ask only questions needed for the current plan. Filling a field does not submit "
        "a question.",
        "Phase-0 evidence is for inspection; selection requires a currently released "
        "public slot.",
    ],
}


def public_context(obs):
    phase = obs["phase"]
    schema = obs.get("submission_schema", {})
    scope = {
        **PUBLIC_SCOPE,
        "phase": phase,
        "current_goal": "Update the same plan using released information and submission slots."
        if phase
        else "Prepare an initial plan from current public information; inspect evidence if useful.",
        "submission_slots": schema.get("selections", []),
        "search_evidence": TOOL_CONTRACT["search_evidence"],
    }
    if schema.get("withdrawn_slots"):
        scope["withdrawn_slots"] = schema["withdrawn_slots"]
    return {
        "canonical_tool_contract": {
            **TOOL_CONTRACT,
            "episode_id": obs["episode_id"],
            "phase": phase,
        },
        "benchmark_public_observation": obs,
        "panels_public_scope": scope,
    }
