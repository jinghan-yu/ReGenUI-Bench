import json
import re
from dataclasses import asdict, replace
from datetime import datetime, timezone
from time import monotonic

from benchmark.model import ModelCall, ProviderError

from .artifact_delta import build_delta_contract, merge_artifact_delta
from .care import CAREEngine, validate_care_state
from .evidence_guidance import evidence_guidance
from .evidence_retrieval import (
    extend_evidence,
    rare_public_terms,
    supported_queries,
)
from .fit_topics import question_target
from .memory import (
    AgentArtifact,
    compute_specification_delta,
    needs_refresh,
    score_marginal_agent_value,
)
from .presentation import (
    normalize_presentation,
    presentation_call,
    presentation_recovery_call,
)
from .profiles import PROFILES, public_context
from .prompts import (
    CARE_OPERATOR_SYSTEM_PROMPT,
    INDEPENDENT_AGENT_SYSTEM_PROMPT,
    LANGUAGE,
    planner_prompt,
    synthesis_prompt,
)


def strings(seq):
    return [s for s in seq if isinstance(s, str) and s.strip()] if isinstance(seq, list) else []


BUDGETS = {
    "compute": 12,
    "tokens": 180_000,
    "tool_calls": 4,
    "latency_ms": 3_600_000,
    "human_attention": 2,
}
JSON_RETRY_CEILING = 24_576
JSON_RETRY_INSTRUCTION = (
    "\n\nThe previous output could not be parsed as complete JSON. "
    "Generate a more compact, complete JSON object. Do not use "
    "Markdown code fences, do not include unescaped double quotes "
    "inside strings, do not omit closing brackets or braces, and "
    "shorten explanatory text first so the response finishes within "
    "the output limit. Restart the JSON object from scratch; never "
    "serialize the input payload, current workspace, reports, or a "
    "previous JSON object inside an output string. Preserve required "
    "keys, value types, stable identifiers, facts, and all mandatory "
    "schema items. Keep optional explanatory strings below 160 "
    "characters and optional narrative arrays to at most six "
    "distinct items; omit duplicate explanations rather than "
    "repeating source material. Budget space for the remaining "
    "fields and closing delimiters before writing each text field."
)


def objects(values):
    return [item for item in values if isinstance(item, dict)] if isinstance(values, list) else []


def identifier(value, default):
    return re.sub("[^a-z0-9_-]", "", str(value or "").lower())[:80] or default


def roles_for(plan, profile):
    roles = {}
    for index, role in enumerate(objects(plan.get("agent_plan"))[:4], 1):
        if not role.get("name") or not role.get("focus"):
            continue
        key = identifier(role.get("id"), f"agent_{index}")
        roles[key] = {
            "id": key,
            "name": str(role["name"]),
            "focus": str(role["focus"]),
            "source_family": identifier(role.get("source_family"), key),
            "depends_on": strings(role.get("depends_on")),
        }
    if len(roles) < 2:
        return {r["id"]: dict(r, depends_on=[]) for r in profile["agent_roles"]}
    return roles


def clarification(spec, initial):
    readiness = spec.get("analysis_readiness") or {}
    missing = [
        r
        for r in spec["required_information"]
        if r.get("necessity") == "blocking" and r.get("status") != "provided"
    ]
    ids = sorted({str(r["id"]) for r in missing if r.get("id")})
    active = bool(
        initial
        and ids
        and all(r.get("reason") for r in missing)
        and spec["risk_level"] < 0.8
        and readiness.get("status") == "needs_user_input"
        and readiness.get("independent_work_available") is False
        and set(strings(readiness.get("blocked_requirement_ids"))) == set(ids)
    )
    return {
        "active": active,
        "reason": "awaiting_required_user_input" if active else "independent_analysis_retained",
        "missing_requirement_ids": ids if active else [],
        "deferred_agent_ids": sorted(r["id"] for r in spec["agent_plan"]) if active else [],
    }


def estimate(system, payload, output):
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    return (len(encoded) + len(system.strip().encode()) + 2) // 3 + output + 256


def request_for(synthesis):
    raw = synthesis.get("decision_request")
    raw = raw if isinstance(raw, dict) else {}
    info = raw.get("information_request")
    options = [
        dict(
            o,
            id=identifier(o.get("id"), f"option_{i}"),
            supporting_agent_ids=strings(o.get("supporting_agent_ids")),
            requirements=objects(o.get("requirements")),
        )
        for i, o in enumerate(objects(raw.get("options"))[:4], 1)
        if o.get("label")
    ]
    fields = objects(info.get("fields")) if isinstance(info, dict) else []
    return {
        **raw,
        "required": raw.get("required") is True,
        "options": options,
        "information_request": {"fields": fields[:8]},
    }


def specification(observation, evidence):
    atoms = {"request": observation["initial_query"]}
    atoms.update({u["id"]: u["message"] for u in observation["released_updates"]})
    for slot, detail in evidence["slots"].items():
        atoms["records." + slot] = detail["options"]
        atoms["applied." + slot] = detail["applied_id"]
    for answer in evidence["answered_questions"]:
        atoms["preferences." + answer["field_id"]] = answer["value"]
    return atoms


def atom_kind(key):
    if key.startswith("preferences."):
        return "user_input"
    return "app_evidence" if "." in key else "task_input"


def dependent_roles(roles, affected):
    affected = set(affected) & roles.keys()
    while True:
        expanded = affected | {
            k for k, r in roles.items() if affected.intersection(r["depends_on"])
        }
        if affected == expanded:
            return affected
        affected = expanded


class PANELS:
    def __init__(self, model):
        self.model = model
        self.artifacts = {}
        self.roles = {}
        self.atoms = {}
        self.care = None
        self.workspace = {}
        self.previous_spec = {}
        self.context = {}
        self.handled = set()
        self.history = []
        self.attention = BUDGETS["human_attention"]
        self.offered = False
        self.calls = 0
        self.tokens = 0
        self.metered = True
        self.seconds = 0.0

    def complete(self, call):
        if self.calls >= 128 or self.tokens >= 2_500_000:
            raise ProviderError("Agent budget exhausted")
        self.calls += 1
        try:
            result = self.model(replace(call, payload={**call.payload, **self.context}))
        except ProviderError:
            self.metered = False
            raise
        if result.tokens is None:
            self.metered = False
        self.tokens += result.tokens or 0
        return result

    def complete_json(self, call):
        result = self.complete(call)
        tokens = result.tokens or 0
        try:
            return result.json(), tokens
        except ProviderError:
            ceiling = max(call.max_tokens, JSON_RETRY_CEILING)
            next_tokens = (
                ceiling
                if result.truncated
                else min(max(call.max_tokens + 1024, call.max_tokens * 2), ceiling)
            )
            retry = self.complete(
                replace(
                    call,
                    system=call.system + JSON_RETRY_INSTRUCTION,
                    max_tokens=next_tokens,
                )
            )
            return retry.json(), tokens + (retry.tokens or 0)

    def _analyze(self, spec, atoms, revision, shared, route):
        roles = {r["id"]: r for r in spec["agent_plan"]}
        delta = compute_specification_delta(
            self.atoms, atoms, previous_revision=revision - 1, revision=revision
        )
        answers = {r["field_id"]: 1.0 for r in spec["submitted_answers"]}
        current = [v for k, v in self.artifacts.items() if k in roles]
        touched = {v.agent_id for v in current if needs_refresh(v, delta)}
        touched.update(k for k in roles if self.roles.get(k) != roles[k] or k not in self.artifacts)
        if any(not k.startswith("applied.") for k in delta.changed_keys):
            touched.update(spec["affected_agent_ids"])
        affected = dependent_roles(roles, touched)
        ranks = {
            v.agent_id: score_marginal_agent_value(
                v, current, constraints=spec["constraints"], preferences=answers
            )
            for v in current
            if v.agent_id in affected
        }
        priority = sorted(affected, key=lambda k: (-ranks.get(k, 1), k))
        available = (self.care.compute_remaining if self.care else BUDGETS["compute"]) - 2
        remaining = self.care.tokens_remaining if self.care else BUDGETS["tokens"]
        remaining -= BUDGETS["tokens"] // 4
        refresh = set()
        if not route["active"]:
            for k in priority:
                cost = estimate(
                    INDEPENDENT_AGENT_SYSTEM_PROMPT,
                    {**shared, "agent": roles[k], "task_spec": spec},
                    8192,
                )
                if len(refresh) < available and cost <= remaining:
                    refresh.add(k)
                    remaining -= cost
        next_artifacts = {}
        for key, role in roles.items():
            previous = self.artifacts.get(key)
            if key not in refresh:
                if previous:
                    next_artifacts[key] = replace(
                        previous, status="stale" if key in affected else "frozen"
                    )
                continue
            payload = {
                **shared,
                "agent": role,
                "task_spec": spec,
                "specification_delta": delta.to_dict(),
                "previous_agent_artifact": asdict(previous) if previous else None,
            }
            report, _ = self.complete_json(
                ModelCall(
                    INDEPENDENT_AGENT_SYSTEM_PROMPT + LANGUAGE,
                    payload,
                    f"independent_agent:{key}",
                    temperature=0.35,
                    max_tokens=8192,
                )
            )
            report.update(agent_id=key, name=role["name"], source_family=role["source_family"])
            report["findings"] = strings(report.get("findings"))
            report["requirements"] = objects(report.get("requirements"))
            dependencies = [k for k in strings(report.get("dependency_ids")) if k in atoms] or list(
                atoms
            )
            report["dependency_ids"] = dependencies
            mentioned = json.dumps(report)
            cited = tuple(
                row["id"]
                for k, v in atoms.items()
                if k.startswith("records.")
                for row in v
                if row["id"] in mentioned or row["label"] in mentioned
            )
            next_artifacts[key] = AgentArtifact(
                agent_id=key,
                generation=previous.generation + 1 if previous else 1,
                revision=revision,
                role=role["name"],
                source_family=role["source_family"],
                payload=report,
                evidence_ids=cited,
                covered_constraints=tuple(s for s in spec["constraints"] if s in mentioned),
                supported_branches=(str(report.get("recommendation") or key),),
                preference_dimensions=tuple(
                    k for k in sorted(answers) if "preferences." + k in dependencies
                ),
                dependencies=tuple(dependencies),
                compute_cost=1,
            )
        self.roles, self.artifacts, self.atoms = roles, next_artifacts, atoms
        reports = [dict(v.payload, artifact_status=v.status) for v in next_artifacts.values()]
        schedule = {
            "updated_agent_ids": sorted(refresh),
            "deferred_agent_ids": sorted(affected - refresh),
            "frozen_agent_ids": sorted(roles.keys() - affected),
        }
        return reports, schedule

    def _deliberate(self, spec, reports, calls, tokens, searches, start):
        engine = CAREEngine.from_live_context(
            spec, reports, {}, prior_state=self.care, human_attention_remaining=self.attention
        )
        engine.record_compute_cost(
            compute=self.calls - calls,
            tokens=self.tokens - tokens,
            tool_calls=searches,
            latency_ms=round((monotonic() - start) * 1000),
        )
        engine.evaluate()

        def payload(branch, operation):
            return {
                "operation": operation,
                "selected_branch": {
                    k: getattr(branch, k)
                    for k in (
                        "id",
                        "label",
                        "summary",
                        "lower_bounds",
                        "upper_bounds",
                        "dependencies",
                        "requirements",
                    )
                },
                "task_spec": spec,
                "independent_agent_reports": reports,
                "care_frontier": engine.state.prompt_context(),
            }

        def cost(branch, operator):
            projected = payload(
                branch,
                {
                    "operator": operator,
                    "branch_id": branch.id,
                    "uses_tool": operator == "retrieve",
                    "dependencies": branch.dependencies,
                    "requirements": branch.requirements,
                },
            )
            return {
                "tokens": estimate(CARE_OPERATOR_SYSTEM_PROMPT, projected, 8192) + 512,
                "latency_ms": 30_000 if not branch.expansion_count else 0,
            }

        operation = engine.plan_next_operation(
            reserve={
                "compute": 1,
                "tokens": BUDGETS["tokens"] // 4,
                "latency_ms": BUDGETS["latency_ms"] // 6,
            },
            cost_estimator=cost,
            excluded_operators=("propose", "retrieve"),
        )
        trace = []
        if operation:
            op = operation["operator"]
            if op == "archive":
                trace.append(engine.apply_operator_observation(operation, {}))
            else:
                branch = engine.state.branches[operation["branch_id"]]
                before = monotonic()
                observation, token_cost = self.complete_json(
                    ModelCall(
                        CARE_OPERATOR_SYSTEM_PROMPT + LANGUAGE,
                        payload(branch, operation),
                        f"care_operator:{op}:{branch.id}",
                        max_tokens=8192,
                    )
                )
                trace.append(
                    engine.apply_operator_observation(
                        operation,
                        observation,
                        token_cost=token_cost,
                        elapsed_ms=round((monotonic() - before) * 1000),
                        source_type="agent_verifier" if op == "verify" else "agent_operator",
                    )
                )
        engine.evaluate()
        return engine, trace

    def _synthesize(self, profile, payload, transition):
        contract = build_delta_contract(
            {**self.workspace, "task_spec": self.previous_spec},
            revision=payload["workspace_revision"],
            profile_id=profile["id"],
            artifact_kind=profile["artifact_kind"],
            transition=transition,
        )

        def call(delta):
            data = dict(payload, artifact_delta_contract=delta) if delta else payload
            system = synthesis_prompt(profile, payload["initial_clarification"], delta)
            parsed, _ = self.complete_json(
                ModelCall(system, data, "final_orchestrator", temperature=0.2, max_tokens=16384)
            )
            return parsed

        result = call(contract)
        if "workspace_artifact_delta" in result:
            try:
                result = merge_artifact_delta(
                    result, contract, self.workspace.get("workspace_artifact", {})
                )
            except ValueError:
                if not contract:
                    raise
                result = call(None)
                if "workspace_artifact_delta" in result:
                    raise ProviderError("Expected full workspace")
        result["decision_request"] = request_for(result)
        return result

    def _decision(self, request, spec, topics):
        if (
            not self.attention
            or not request["required"]
            or spec["decision_policy"].get("mode") == "autonomous"
        ):
            return {"required": False}
        fields = request["information_request"]["fields"]
        answered = {r["field_id"] for r in spec["submitted_answers"]}
        for field in fields:
            prompt = str(field.get("prompt") or field.get("label") or "").strip()[:500]
            if not prompt:
                continue
            target = question_target(field, topics)
            key = target if target in topics else prompt
            if key in self.handled or key in answered:
                continue
            self.handled.add(key)
            return {
                "required": True,
                "information_request": {
                    "fields": [{"id": target, "prompt": prompt, "required": True}]
                },
            }
        conflict = str(request.get("conflict_key") or request.get("question") or "")
        if (
            not fields
            and len(request["options"]) >= 2
            and conflict
            and conflict not in self.handled
        ):
            self.handled.add(conflict)
            return {
                "required": True,
                "question": str(request.get("question") or "Choose a direction"),
                "options": [{"id": o["id"], "label": str(o["label"])} for o in request["options"]],
            }
        return {"required": False}

    def _present(self, obs, spec, evidence, revision, message, synthesis):
        evidence["clarification_topics"] = obs["clarification_ontology"]
        decision = self._decision(
            synthesis["decision_request"], spec, obs["clarification_ontology"]
        )
        if (
            not decision["required"]
            and self.attention
            and not self.offered
            and not evidence["answered_questions"]
            and any(len(s["options"]) >= 2 for s in evidence["slots"].values())
        ):
            evidence["allow_optional_question"] = True
        self.workspace = {
            "title": spec["task_title"],
            "summary": str(synthesis.get("executive_summary") or synthesis.get("answer") or ""),
            "constraints": spec["constraints"],
            "last_answer": synthesis.get("answer", ""),
            "coordination": synthesis.get("coordination", {}),
            "decision_request": decision,
            "workspace_artifact": synthesis.get("workspace_artifact", {}),
        }
        workspace = {
            **self.workspace,
            "task_spec": {k: spec[k] for k in ("submitted_answers", "app_evidence_receipts")},
        }
        call = presentation_call(
            workspace=workspace, message=message, revision=revision, evidence=evidence
        )
        result = self.complete(call)
        try:
            page = normalize_presentation(result, revision=revision, evidence=evidence)
        except ProviderError:
            page = normalize_presentation(
                self.complete(presentation_recovery_call(call)),
                revision=revision,
                evidence=evidence,
            )
        workspace["generated_presentation"] = page
        question = page["evidence_workspace"].get("optional_question")
        if question:
            self.offered = True
            self.handled.add(question["question_target"])
            field = {
                "id": question["question_target"],
                "prompt": question["prompt"],
                "required": False,
            }
            workspace["decision_request"] = {
                "optional_fit": True,
                "information_request": {"fields": [field]},
            }
        return workspace

    def render(self, obs, app, submitted, search, revision, domain, interaction):
        start = monotonic()
        calls, tokens = self.calls, self.tokens
        try:
            self.context = public_context(obs)
            profile = PROFILES[domain]
            settings = {
                k: v
                for k, v in profile.items()
                if k not in {"planner_guidance", "orchestrator_guidance"}
            }
            answers = submitted["submitted_answers"]
            transition = interaction.get("type")
            if transition in {"submitted_answers", "assumptions", "decision"}:
                self.attention = max(0, self.attention - 1)
            message = interaction.get("message") or (
                obs["released_updates"][-1]["message"] if obs["phase"] else obs["initial_query"]
            )
            shared = {
                "user_request": message,
                "workspace_revision": revision - 1,
                "current_workspace": self.workspace,
                "recent_conversation": self.history[-8:],
                "locale_transition": {
                    "required": False,
                    "translation_only": False,
                    "to": "en-US",
                },
            }
            planner = {
                **shared,
                "current_workspace": {**self.workspace, "task_spec": self.previous_spec}
                if self.workspace
                else {},
                "date_reference": {
                    "reference_date": datetime.now(timezone.utc).date().isoformat(),
                    "timezone": "UTC",
                    "utc_offset": "+00:00",
                    "source": "server_clock",
                    "missing_year_policy": "next_occurrence_assumption",
                },
                "scenario_profile": settings,
                "runtime_tool_capabilities": {
                    "enabled": True,
                    "mode": "frozen_benchmark",
                    "profile_id": profile["id"],
                },
                "selected_public_evidence": submitted["app_evidence_receipts"],
            }
            released = bool(self.context["panels_public_scope"]["submission_slots"])
            if released:
                planner["evidence_queries_schema"] = {
                    "type": "array",
                    "items": {"slot": "released slot name", "query": "verbatim source phrase"},
                }
            plan, _ = self.complete_json(
                ModelCall(
                    planner_prompt(profile, released),
                    planner,
                    "task_planner",
                    temperature=0.2,
                    max_tokens=8192,
                )
            )
            queries = supported_queries(plan.get("evidence_queries"), obs, answers)
            tools = list(app["tools"].values())
            searches = extend_evidence(
                search, tools, queries, coverage_terms=rare_public_terms(tools, obs, answers)
            )
            app["tools"] = {t["id"]: t for t in tools}
            shared["realtime_tool_results"] = tools
            evidence = evidence_guidance(obs, app, {"task_spec": submitted})
            atoms = specification(obs, evidence)
            if transition in {"assumptions", "decision"}:
                atoms["decision"] = message
            elif "decision" in self.atoms:
                atoms["decision"] = self.atoms["decision"]
            institution = plan.get("institution")
            institution = dict(institution) if isinstance(institution, dict) else {}
            institution["objectives"] = strings(institution.get("objectives"))
            institution["budgets"] = dict(BUDGETS)
            risk = plan.get("risk_level")
            spec = {
                **submitted,
                "task_title": str(plan.get("task_title") or settings["default_title"]),
                "task_summary": str(plan.get("task_summary") or obs["initial_query"]),
                "scenario_id": profile["id"],
                "scenario_profile": settings,
                "constraints": strings(plan.get("constraints")),
                "agent_plan": list(roles_for(plan, profile).values()),
                "required_information": objects(plan.get("required_information")),
                "workspace_panels": objects(plan.get("workspace_panels"))
                or settings["workspace_panels"],
                "risk_level": risk if isinstance(risk, (float, int)) else 0.5,
                "affected_agent_ids": []
                if transition == "app_receipt_promotion"
                else strings(plan.get("affected_agent_ids")),
                "specification_atoms": [
                    {"id": k, "kind": atom_kind(k), "value": v} for k, v in atoms.items()
                ],
                "institution": institution,
                "coordination_policy": plan.get("coordination_policy", ""),
            }
            for k in ("scenario_inputs", "analysis_readiness", "decision_policy"):
                spec[k] = plan[k] if isinstance(plan.get(k), dict) else {}
            route = clarification(spec, not self.workspace and not tools)
            reports, schedule = self._analyze(spec, atoms, revision, shared, route)
            engine, trace = self._deliberate(spec, reports, calls, tokens, searches, start)
            calls, tokens, tick = self.calls, self.tokens, monotonic()
            synthesis = self._synthesize(
                profile,
                {
                    **shared,
                    "task_spec": spec,
                    "independent_agent_reports": reports,
                    "agent_update_schedule": schedule,
                    "initial_clarification": route,
                    "care_deliberation_state": engine.state.prompt_context(),
                    "care_operation_trace": trace,
                },
                transition,
            )
            engine = CAREEngine.from_live_context(
                spec,
                reports,
                synthesis,
                prior_state=engine.state,
                human_attention_remaining=self.attention,
            )
            engine.record_compute_cost(
                compute=self.calls - calls,
                tokens=self.tokens - tokens,
                latency_ms=round((monotonic() - tick) * 1000),
            )
            engine.evaluate()
            if validate_care_state(engine.state):
                raise ValueError("Inconsistent proposal state")
            self.care = engine.state
            self.previous_spec = spec
            self.history.extend(
                [
                    {"role": "user", "content": message},
                    {"role": "assistant", "content": synthesis.get("answer", "")},
                ]
            )
            workspace = self._present(obs, spec, evidence, revision, message, synthesis)
            return workspace, app["tools"]
        finally:
            self.seconds += monotonic() - start
