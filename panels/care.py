from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from typing import (
    Any,
    Optional,
)

DEFAULT_DIMENSIONS = (
    "constraint_fit",
    "evidence_strength",
    "robustness",
    "reversibility",
    "safety",
)


def _clamp(value: Any, default: float = 0.5) -> float:
    try:
        return min(1.0, max(0.0, float(value)))
    except (TypeError, ValueError):
        return default


def _safe_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _safe_float(value: Any, default: float) -> float:
    try:
        number = float(value)
        return number if math.isfinite(number) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _safe_id(value: Any, fallback: str) -> str:
    text = str(value or "").strip().lower()
    normalized = "".join(char for char in text if char.isalnum() or char in "_-:.")
    return normalized or fallback


def _stable_digest(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]


def constraint_atom_id(value: Any) -> str:
    return f"constraint:{_stable_digest(str(value))}"


def _unique(values: Iterable[str]) -> list[str]:
    result: list[str] = []
    for value in values:
        if value and value not in result:
            result.append(value)
    return result


@dataclass
class InstitutionIR:
    id: str
    objectives: list[str] = field(default_factory=list)
    hard_constraints: list[str] = field(default_factory=list)
    preference_dimensions: dict[str, dict[str, Any]] = field(default_factory=dict)
    roles: list[dict[str, str]] = field(default_factory=list)
    evidence_types: list[str] = field(default_factory=list)
    tools: list[dict[str, str]] = field(default_factory=list)
    operators: list[str] = field(
        default_factory=lambda: [
            "propose",
            "retrieve",
            "verify",
            "criticize",
            "repair",
            "merge",
        ]
    )
    compute_budget: int = 12
    token_budget: int = 180_000
    tool_budget: int = 4
    latency_budget_ms: int = 3_600_000
    human_attention_budget: int = 2
    consensus_epsilon: float = 0.08
    archive_priority_threshold: float = 0.035
    min_gain_per_cost: float = 0.035
    intervention_threshold: float = 0.32
    decision_policy: str = "material_only"


@dataclass
class SpecificationAtom:
    id: str
    kind: str
    label: str
    value: Any
    generation: int = 1


@dataclass
class ProposalNode:
    id: str
    kind: str
    label: str
    branch_id: Optional[str] = None
    dependencies: list[str] = field(default_factory=list)
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class ProposalEdge:
    id: str
    source: str
    target: str
    kind: str


@dataclass
class ProposalBranch:
    id: str
    option_id: str
    label: str
    summary: str = ""
    status: str = "active"
    lower_bounds: dict[str, float] = field(default_factory=dict)
    upper_bounds: dict[str, float] = field(default_factory=dict)
    reliability: float = 0.5
    expand_cost: float = 1.0
    estimated_tokens: int = 1200
    estimated_latency_ms: int = 5000
    dependencies: list[str] = field(default_factory=list)
    supporting_agent_ids: list[str] = field(default_factory=list)
    semantic_key: str = ""
    option_value: float = 0.0
    priority: float = 0.0
    lower_utility: float = 0.0
    upper_utility: float = 0.0
    archive_certificate_id: Optional[str] = None
    merged_into: Optional[str] = None
    verification_requested: bool = False
    bound_source: dict[str, str] = field(default_factory=dict)
    bounds_verified: bool = False
    requirements: list[dict[str, Any]] = field(default_factory=list)
    expansion_count: int = 0
    needs_recompute: bool = False
    invalidated_dependencies: list[str] = field(default_factory=list)


@dataclass
class DeliberationCertificate:
    id: str
    kind: str
    branch_id: str
    reason: str
    dependencies: list[str] = field(default_factory=list)
    valid: bool = True


@dataclass
class CAREState:
    revision: int
    institution: InstitutionIR
    specification: dict[str, SpecificationAtom]
    nodes: dict[str, ProposalNode]
    edges: list[ProposalEdge]
    branches: dict[str, ProposalBranch]
    certificates: dict[str, DeliberationCertificate]
    frontier: list[str]
    archive: list[str]
    incumbent_id: Optional[str]
    operational_consensus: bool
    consensus_reason: str
    anytime_gap: float
    compute_remaining: int
    tool_calls_remaining: int
    human_attention_remaining: int
    latency_remaining_ms: int = 3_600_000
    tokens_remaining: int = 180_000
    bound_coverage: float = 0.0
    anytime_gap_certified: bool = False
    scheduler_decision: dict[str, Any] = field(default_factory=dict)
    last_update_plan: dict[str, Any] = field(default_factory=dict)
    lifetime_compute: dict[str, int] = field(default_factory=dict)

    def prompt_context(self):
        return {
            key: val
            for key, val in asdict(self).items()
            if key not in {"specification", "nodes", "edges", "certificates"}
        }


def compile_institution(task_spec: Mapping[str, Any]) -> InstitutionIR:
    raw = task_spec.get("institution")
    value = raw if isinstance(raw, Mapping) else {}
    task_title = str(task_spec.get("task_title") or "task")
    institution_id = "institution:" + _stable_digest(task_title)
    objectives = [str(item)[:240] for item in value.get("objectives", []) if str(item).strip()]
    if not objectives:
        objectives = [str(task_spec.get("task_summary") or task_title)[:240]]
    constraints = [
        str(item)[:500] for item in task_spec.get("constraints", []) if str(item).strip()
    ]
    defaults = {
        "constraint_fit": {
            "label": "Hard-constraint fit",
            "min_weight": 0.24,
            "max_weight": 0.42,
        },
        "evidence_strength": {
            "label": "Evidence strength",
            "min_weight": 0.12,
            "max_weight": 0.26,
        },
        "robustness": {"label": "Plan robustness", "min_weight": 0.1, "max_weight": 0.25},
        "reversibility": {"label": "Reversibility", "min_weight": 0.05, "max_weight": 0.2},
        "safety": {"label": "Risk control", "min_weight": 0.12, "max_weight": 0.3},
    }
    raw_dimensions = value.get("preference_dimensions")
    if isinstance(raw_dimensions, list):
        for index, item in enumerate(raw_dimensions[:12]):
            if not isinstance(item, Mapping):
                continue
            dimension_id = _safe_id(item.get("id"), f"dimension_{index + 1}")
            if dimension_id not in defaults:
                continue
            defaults[dimension_id] = {
                "label": str(item.get("label") or defaults[dimension_id]["label"])[:120],
                "min_weight": _clamp(item.get("min_weight"), defaults[dimension_id]["min_weight"]),
                "max_weight": _clamp(item.get("max_weight"), defaults[dimension_id]["max_weight"]),
            }
    for dimension in defaults.values():
        if dimension["min_weight"] > dimension["max_weight"]:
            dimension["min_weight"], dimension["max_weight"] = (
                dimension["max_weight"],
                dimension["min_weight"],
            )
    budget = value.get("budgets") if isinstance(value.get("budgets"), Mapping) else {}
    policy = task_spec.get("decision_policy")
    policy_mode = (
        str(policy.get("mode", "material_only")) if isinstance(policy, Mapping) else "material_only"
    )
    roles = [
        {
            "id": _safe_id(item.get("id"), f"role_{index + 1}"),
            "name": str(item.get("name") or f"Agent {index + 1}")[:120],
            "focus": str(item.get("focus") or "")[:500],
            "source_family": _safe_id(
                item.get("source_family"), _safe_id(item.get("id"), f"role_{index + 1}")
            ),
        }
        for index, item in enumerate(task_spec.get("agent_plan", []))
        if isinstance(item, Mapping)
    ]
    raw_evidence = value.get("evidence_types")
    evidence_types = (
        [str(item)[:120] for item in raw_evidence[:12] if str(item).strip()]
        if isinstance(raw_evidence, list)
        else ["agent_report", "tool_result", "user_commitment"]
    )
    raw_tools = value.get("tools")
    tools = (
        [dict(item) for item in raw_tools[:8] if isinstance(item, Mapping)]
        if isinstance(raw_tools, list)
        else []
    )
    return InstitutionIR(
        id=institution_id,
        objectives=objectives[:8],
        hard_constraints=constraints[:12],
        preference_dimensions=defaults,
        roles=roles,
        evidence_types=evidence_types,
        tools=tools,
        compute_budget=max(1, min(100, _safe_int(budget.get("compute"), 12))),
        token_budget=max(1000, min(1000000, _safe_int(budget.get("tokens"), 180_000))),
        tool_budget=max(0, min(50, _safe_int(budget.get("tool_calls"), 4))),
        latency_budget_ms=max(1000, min(3600000, _safe_int(budget.get("latency_ms"), 3_600_000))),
        human_attention_budget=max(0, min(20, _safe_int(budget.get("human_attention"), 2))),
        consensus_epsilon=_clamp(value.get("consensus_epsilon"), 0.08),
        archive_priority_threshold=_clamp(value.get("archive_priority_threshold"), 0.035),
        min_gain_per_cost=_clamp(
            value.get("min_gain_per_cost"),
            _clamp(value.get("archive_priority_threshold"), 0.035),
        ),
        intervention_threshold=max(
            0.01, min(2.0, _safe_float(value.get("intervention_threshold"), 0.32))
        ),
        decision_policy=policy_mode,
    )


def _preference_bounds(state: CAREState) -> dict[str, tuple[float, float]]:
    result: dict[str, tuple[float, float]] = {}
    for dimension_id, definition in state.institution.preference_dimensions.items():
        atom = state.specification.get(f"preference:{dimension_id}")
        value = atom.value if atom and isinstance(atom.value, Mapping) else definition
        lower = _clamp(value.get("min_weight"), float(definition["min_weight"]))
        upper = _clamp(value.get("max_weight"), float(definition["max_weight"]))
        result[dimension_id] = (min(lower, upper), max(lower, upper))
    return result


def _linear_extreme(
    coefficients: Mapping[str, float],
    bounds: Mapping[str, tuple[float, float]],
    *,
    maximize: bool,
) -> float:
    keys = list(bounds)
    if not keys:
        return 0.0
    lower = {key: max(0.0, bounds[key][0]) for key in keys}
    upper = {key: max(lower[key], bounds[key][1]) for key in keys}
    lower_total = sum(lower.values())
    if lower_total > 1.0:
        lower = {key: value / lower_total for key, value in lower.items()}
        upper = {key: max(lower[key], upper[key] / lower_total) for key in keys}
    upper_total = sum(upper.values())
    if upper_total < 1.0 and upper_total > 0:
        upper = {key: value / upper_total for key, value in upper.items()}
    weights = dict(lower)
    remaining = max(0.0, 1.0 - sum(weights.values()))
    order = sorted(keys, key=lambda key: (float(coefficients.get(key, 0.0)), key), reverse=maximize)
    for key in order:
        if remaining <= 1e-12:
            break
        capacity = max(0.0, upper[key] - weights[key])
        addition = min(capacity, remaining)
        weights[key] += addition
        remaining -= addition
    if remaining > 1e-09:
        share = remaining / len(keys)
        for key in keys:
            weights[key] += share
    return sum(weights[key] * float(coefficients.get(key, 0.0)) for key in keys)


def _candidate_from_option(
    option: Mapping[str, Any],
    reports: Mapping[str, Mapping[str, Any]],
    dependencies: Sequence[str],
) -> dict[str, Any]:
    option_id = _safe_id(option.get("id"), "option")
    evidence = _clamp(option.get("evidence_strength"), 0.5)
    base = {
        "constraint_fit": _clamp(option.get("constraint_fit"), 0.5),
        "evidence_strength": evidence,
        "robustness": _clamp(option.get("robustness"), 0.5),
        "reversibility": _clamp(option.get("reversibility"), 0.5),
        "safety": 1.0 - _clamp(option.get("risk_exposure"), 0.5),
    }
    uncertainty = 0.04 + 0.16 * (1.0 - evidence)
    support_ids = [
        str(agent_id)
        for agent_id in option.get("supporting_agent_ids", [])
        if str(agent_id) in reports
    ]
    evidence_dependencies = [f"evidence:agent:{agent_id}" for agent_id in support_ids]
    summary = str(option.get("summary") or option.get("overview") or "")[:1800]
    explicit_dependencies = option.get("dependency_ids")
    option_dependencies = (
        [str(item) for item in explicit_dependencies if str(item).strip()]
        if isinstance(explicit_dependencies, list) and explicit_dependencies
        else list(dependencies)
    )
    return {
        "id": f"branch:{option_id}",
        "option_id": option_id,
        "label": str(option.get("label") or option_id)[:160],
        "summary": summary,
        "lower_bounds": {key: max(0.0, value - uncertainty) for key, value in base.items()},
        "upper_bounds": {key: min(1.0, value + uncertainty) for key, value in base.items()},
        "reliability": evidence,
        "expand_cost": max(0.25, 1.25 - evidence),
        "dependencies": _unique([*option_dependencies, *evidence_dependencies]),
        "supporting_agent_ids": support_ids,
        "semantic_key": _safe_id(
            option.get("semantic_key"), _stable_digest([option.get("label"), summary])
        ),
        "bound_source": {key: "llm_option_assessment" for key in base},
        "bounds_verified": False,
        "requirements": [
            dict(item) for item in option.get("requirements", []) if isinstance(item, Mapping)
        ][:24],
    }


def _candidate_from_report(
    report: Mapping[str, Any], dependencies: Sequence[str]
) -> dict[str, Any]:
    agent_id = _safe_id(report.get("agent_id"), "agent")
    stale = str(report.get("artifact_status") or "").lower() == "stale"
    evidence = _clamp(report.get("evidence_strength"), 0.5)
    if stale:
        evidence *= 0.35
    base = {
        "constraint_fit": _clamp(report.get("constraint_coverage"), 0.5),
        "evidence_strength": evidence,
        "robustness": 1.0 - 0.5 * _clamp(report.get("uncertainty"), 0.5),
        "reversibility": 0.65,
        "safety": 0.55 + 0.35 * _clamp(report.get("confidence"), 0.5),
    }
    uncertainty = 0.05 + 0.18 * _clamp(report.get("uncertainty"), 0.5)
    if stale:
        uncertainty = max(0.25, uncertainty)
    summary = str(report.get("recommendation") or report.get("position") or "")[:1800]
    explicit_dependencies = report.get("dependency_ids")
    report_dependencies = (
        [str(item) for item in explicit_dependencies if str(item).strip()]
        if isinstance(explicit_dependencies, list) and explicit_dependencies
        else list(dependencies)
    )
    return {
        "id": f"branch:agent_{agent_id}",
        "option_id": f"agent_{agent_id}",
        "label": str(report.get("name") or agent_id)[:160],
        "summary": summary,
        "lower_bounds": {key: max(0.0, value - uncertainty) for key, value in base.items()},
        "upper_bounds": {key: min(1.0, value + uncertainty) for key, value in base.items()},
        "reliability": evidence,
        "expand_cost": max(0.25, 1.25 - evidence),
        "dependencies": _unique([*report_dependencies, f"evidence:agent:{agent_id}"]),
        "supporting_agent_ids": [agent_id],
        "semantic_key": _stable_digest([report.get("position"), summary]),
        "bound_source": {key: "llm_agent_assessment" for key in base},
        "bounds_verified": False,
        "stale": stale,
        "requirements": [
            dict(item) for item in report.get("requirements", []) if isinstance(item, Mapping)
        ][:24],
    }


class CAREEngine:
    def __init__(self, state: CAREState):
        self.state = state

    @classmethod
    def from_candidates(
        cls,
        task_spec: Mapping[str, Any],
        candidates: Sequence[Mapping[str, Any]],
    ) -> "CAREEngine":
        institution = compile_institution(task_spec)
        state = CAREState(
            revision=0,
            institution=institution,
            specification={},
            nodes={
                "proposal:root": ProposalNode(
                    id="proposal:root", kind="or", label="Alternative proposals"
                )
            },
            edges=[],
            branches={},
            certificates={},
            frontier=[],
            archive=[],
            incumbent_id=None,
            operational_consensus=False,
            consensus_reason="not_evaluated",
            anytime_gap=1.0,
            compute_remaining=institution.compute_budget,
            tool_calls_remaining=institution.tool_budget,
            human_attention_remaining=institution.human_attention_budget,
            latency_remaining_ms=institution.latency_budget_ms,
            tokens_remaining=institution.token_budget,
            lifetime_compute={"compute": 0, "tokens": 0, "latency_ms": 0, "tool_calls": 0},
        )
        engine = cls(state)
        engine._install_institution_atoms()
        for candidate in candidates:
            engine.add_or_update_branch(candidate)
        engine._consolidate_exact_duplicates()
        engine.evaluate()
        return engine

    @classmethod
    def from_live_context(
        cls,
        task_spec: Mapping[str, Any],
        reports: Sequence[Mapping[str, Any]],
        synthesis: Mapping[str, Any],
        *,
        prior_state: Optional[CAREState] = None,
        human_attention_remaining: int,
    ) -> "CAREEngine":
        if prior_state:
            engine = cls(deepcopy(prior_state))
            prior_institution = engine.state.institution
            current_institution = compile_institution(task_spec)
            for field_name in (
                "compute_budget",
                "token_budget",
                "tool_budget",
                "latency_budget_ms",
                "human_attention_budget",
                "consensus_epsilon",
                "archive_priority_threshold",
                "min_gain_per_cost",
                "intervention_threshold",
            ):
                setattr(current_institution, field_name, getattr(prior_institution, field_name))
            engine.state.institution = current_institution
        else:
            dependency_seed = cls._live_dependency_ids(task_spec)
            candidates = [_candidate_from_report(report, dependency_seed) for report in reports]
            engine = cls.from_candidates(task_spec, candidates)
        engine.sync_live_specification(task_spec, reports)
        engine.state.human_attention_remaining = human_attention_remaining
        engine.ingest_live_candidates(reports, synthesis)
        engine.evaluate()
        return engine

    @staticmethod
    def _live_dependency_ids(task_spec: Mapping[str, Any]) -> list[str]:
        result = [
            str(item.get("id"))
            for item in task_spec.get("specification_atoms", [])
            if isinstance(item, Mapping) and str(item.get("id") or "").strip()
        ]
        for constraint in task_spec.get("constraints", []):
            result.append(constraint_atom_id(constraint))
        result.extend(f"preference:{dimension}" for dimension in DEFAULT_DIMENSIONS)
        return _unique(result)

    def _install_institution_atoms(self) -> None:
        for constraint in self.state.institution.hard_constraints:
            atom_id = constraint_atom_id(constraint)
            self.state.specification[atom_id] = SpecificationAtom(
                id=atom_id, kind="hard_constraint", label=constraint, value=True
            )
            self._ensure_spec_node(self.state.specification[atom_id])
        for dimension_id, definition in self.state.institution.preference_dimensions.items():
            atom_id = f"preference:{dimension_id}"
            self.state.specification[atom_id] = SpecificationAtom(
                id=atom_id,
                kind="preference_region",
                label=str(definition["label"]),
                value={
                    "min_weight": float(definition["min_weight"]),
                    "max_weight": float(definition["max_weight"]),
                },
            )
            self._ensure_spec_node(self.state.specification[atom_id])

    def _ensure_spec_node(self, atom: SpecificationAtom) -> None:
        kind = (
            "preference"
            if atom.kind.startswith("preference")
            else "evidence"
            if atom.kind == "evidence"
            else "and"
        )
        self.state.nodes[atom.id] = ProposalNode(
            id=atom.id,
            kind=kind,
            label=atom.label,
            dependencies=[atom.id],
            payload={"atom_kind": atom.kind, "generation": atom.generation},
        )

    def _upsert_atom(self, atom: Mapping[str, Any], *, record_change: bool = True) -> list[str]:
        atom_id = _safe_id(atom.get("id"), f"atom:{_stable_digest(atom)}")
        existing = self.state.specification.get(atom_id)
        value = deepcopy(atom.get("value"))
        changed = existing is not None and existing.value != value
        if existing is None:
            self.state.specification[atom_id] = SpecificationAtom(
                id=atom_id,
                kind=str(atom.get("kind") or "evidence"),
                label=str(atom.get("label") or atom_id)[:500],
                value=value,
            )
        elif changed:
            existing.value = value
            existing.generation += 1
        self._ensure_spec_node(self.state.specification[atom_id])
        if changed and record_change:
            return self._invalidate_dependencies([atom_id])
        return []

    def sync_live_specification(
        self, task_spec: Mapping[str, Any], reports: Sequence[Mapping[str, Any]]
    ) -> list[str]:
        changed: list[str] = []
        for dimension_id, definition in self.state.institution.preference_dimensions.items():
            changed.extend(
                self._upsert_atom(
                    {
                        "id": f"preference:{dimension_id}",
                        "kind": "preference_region",
                        "label": str(definition["label"]),
                        "value": {
                            "min_weight": float(definition["min_weight"]),
                            "max_weight": float(definition["max_weight"]),
                        },
                    }
                )
            )
        current_constraints = set()
        for constraint in task_spec.get("constraints", []):
            atom_id = constraint_atom_id(constraint)
            current_constraints.add(atom_id)
            changed.extend(
                self._upsert_atom(
                    {
                        "id": atom_id,
                        "kind": "hard_constraint",
                        "label": str(constraint),
                        "value": True,
                    }
                )
            )
        for atom_id, atom in list(self.state.specification.items()):
            if (
                atom.kind == "hard_constraint"
                and atom_id not in current_constraints
                and (atom.value is True)
            ):
                changed.extend(
                    self.update_specification(
                        atom_id,
                        False,
                        label=atom.label,
                        kind=atom.kind,
                    )
                )
        runtime_atom_kinds = {
            "task_input",
            "information_status",
            "user_input",
            "app_evidence",
            "objective",
            "evidence_policy",
            "tool_policy",
            "budget",
            "institution_policy",
        }
        current_runtime_atoms = set()
        for raw_atom in task_spec.get("specification_atoms", []):
            if not isinstance(raw_atom, Mapping):
                continue
            atom_id = _safe_id(raw_atom.get("id"), "")
            kind = str(raw_atom.get("kind") or "")
            if not atom_id or kind not in runtime_atom_kinds:
                continue
            current_runtime_atoms.add(atom_id)
            changed.extend(
                self._upsert_atom(
                    {
                        "id": atom_id,
                        "kind": kind,
                        "label": str(raw_atom.get("label") or atom_id),
                        "value": deepcopy(raw_atom.get("value")),
                    }
                )
            )
        for atom_id, atom in list(self.state.specification.items()):
            if (
                atom.kind in runtime_atom_kinds
                and atom_id not in current_runtime_atoms
                and (atom.value is not None)
            ):
                changed.extend(
                    self.update_specification(
                        atom_id,
                        None,
                        label=atom.label,
                        kind=atom.kind,
                    )
                )
        for report in reports:
            agent_id = _safe_id(report.get("agent_id"), "agent")
            atom_id = f"evidence:agent:{agent_id}"
            evidence_value = {
                "position": str(report.get("position") or ""),
                "recommendation": str(report.get("recommendation") or ""),
                "findings": list(report.get("findings") or []),
                "reliability": _clamp(report.get("evidence_strength"), 0.5),
                "source_family": str(report.get("source_family") or agent_id),
                "artifact_status": "stale"
                if str(report.get("artifact_status") or "").lower() == "stale"
                else "current",
            }
            changed.extend(
                self._upsert_atom(
                    {
                        "id": atom_id,
                        "kind": "evidence",
                        "label": f"{report.get('name') or agent_id} independent report",
                        "value": evidence_value,
                    }
                )
            )
        self.evaluate()
        return _unique(changed)

    def add_or_update_branch(self, candidate: Mapping[str, Any]) -> ProposalBranch:
        branch_id = _safe_id(candidate.get("id"), f"branch:{len(self.state.branches) + 1}")
        if not branch_id.startswith("branch:"):
            branch_id = f"branch:{branch_id}"
        lower = {
            str(key): _clamp(value)
            for key, value in dict(candidate.get("lower_bounds") or {}).items()
        }
        upper = {
            str(key): _clamp(value)
            for key, value in dict(candidate.get("upper_bounds") or {}).items()
        }
        for dimension in DEFAULT_DIMENSIONS:
            lower.setdefault(dimension, 0.35)
            upper.setdefault(dimension, 0.75)
            if lower[dimension] > upper[dimension]:
                lower[dimension], upper[dimension] = (upper[dimension], lower[dimension])
        existing = self.state.branches.get(branch_id)
        if existing:
            existing.label = str(candidate.get("label") or existing.label)[:160]
            existing.summary = str(candidate.get("summary") or existing.summary)[:1800]
            existing.lower_bounds = lower
            existing.upper_bounds = upper
            existing.reliability = _clamp(candidate.get("reliability"), existing.reliability)
            existing.expand_cost = max(
                0.05, float(candidate.get("expand_cost", existing.expand_cost))
            )
            existing.dependencies = _unique(
                [
                    *existing.dependencies,
                    *[str(item) for item in candidate.get("dependencies", [])],
                ]
            )
            existing.supporting_agent_ids = _unique(
                [
                    *existing.supporting_agent_ids,
                    *[str(item) for item in candidate.get("supporting_agent_ids", [])],
                ]
            )
            raw_source = candidate.get("bound_source")
            if isinstance(raw_source, Mapping):
                existing.bound_source.update(
                    {str(key): str(value) for key, value in raw_source.items()}
                )
            existing.bounds_verified = bool(candidate.get("bounds_verified", False))
            candidate_stale = bool(candidate.get("stale", False))
            existing.needs_recompute = candidate_stale
            if not candidate_stale:
                existing.invalidated_dependencies = []
            raw_requirements = candidate.get("requirements")
            if isinstance(raw_requirements, list) and raw_requirements:
                existing.requirements = [
                    dict(item) for item in raw_requirements if isinstance(item, Mapping)
                ][:24]
            branch = existing
        else:
            branch = ProposalBranch(
                id=branch_id,
                option_id=_safe_id(candidate.get("option_id"), branch_id.removeprefix("branch:")),
                label=str(candidate.get("label") or branch_id)[:160],
                summary=str(candidate.get("summary") or "")[:1800],
                lower_bounds=lower,
                upper_bounds=upper,
                reliability=_clamp(candidate.get("reliability"), 0.5),
                expand_cost=max(0.05, float(candidate.get("expand_cost", 1.0))),
                dependencies=_unique(str(item) for item in candidate.get("dependencies", [])),
                supporting_agent_ids=_unique(
                    str(item) for item in candidate.get("supporting_agent_ids", [])
                ),
                semantic_key=str(candidate.get("semantic_key") or _stable_digest(candidate)),
                bound_source={
                    str(key): str(value)
                    for key, value in dict(candidate.get("bound_source") or {}).items()
                },
                bounds_verified=bool(candidate.get("bounds_verified", False)),
                needs_recompute=bool(candidate.get("stale", False)),
                requirements=[
                    dict(item)
                    for item in candidate.get("requirements", [])
                    if isinstance(item, Mapping)
                ][:24],
            )
            self.state.branches[branch_id] = branch
            self.state.frontier.append(branch_id)
        self._materialize_branch_graph(branch)
        return branch

    def _materialize_branch_graph(self, branch: ProposalBranch) -> None:
        proposal_id = f"proposal:{branch.id.removeprefix('branch:')}"
        requirement_id = f"requirements:{branch.id.removeprefix('branch:')}"
        self.state.nodes[proposal_id] = ProposalNode(
            id=proposal_id,
            kind="proposal",
            label=branch.label,
            branch_id=branch.id,
            dependencies=list(branch.dependencies),
            payload={"summary": branch.summary, "option_id": branch.option_id},
        )
        self.state.nodes[requirement_id] = ProposalNode(
            id=requirement_id,
            kind="and",
            label=f"Requirements for {branch.label}",
            branch_id=branch.id,
            dependencies=list(branch.dependencies),
        )
        self._ensure_edge("proposal:root", proposal_id, "alternative")
        self._ensure_edge(proposal_id, requirement_id, "requires_all")
        for index, requirement in enumerate(branch.requirements):
            if isinstance(requirement, Mapping):
                self._materialize_requirement(
                    requirement,
                    parent_id=requirement_id,
                    branch_id=branch.id,
                    fallback=f"{branch.id}:{index + 1}",
                    seen=set(),
                )
        for dependency in branch.dependencies:
            if dependency in self.state.nodes:
                self._ensure_edge(requirement_id, dependency, "depends_on")

    def _materialize_requirement(
        self,
        requirement: Mapping[str, Any],
        *,
        parent_id: str,
        branch_id: str,
        fallback: str,
        seen: set[str],
    ) -> None:
        raw_id = _safe_id(requirement.get("id"), _stable_digest(requirement))
        node_id = raw_id if raw_id.startswith("subproblem:") else f"subproblem:{raw_id}"
        kind = str(requirement.get("kind") or "and").lower()
        if kind not in {"and", "or", "evidence", "constraint", "subproblem"}:
            kind = "subproblem"
        dependencies = _unique(
            str(item) for item in requirement.get("dependencies", []) if str(item).strip()
        )
        existing = self.state.nodes.get(node_id)
        if existing is None:
            self.state.nodes[node_id] = ProposalNode(
                id=node_id,
                kind=kind,
                label=str(requirement.get("label") or raw_id)[:500],
                branch_id=None if requirement.get("shared", True) else branch_id,
                dependencies=dependencies,
                payload={"shared": bool(requirement.get("shared", True))},
            )
        else:
            existing.dependencies = _unique([*existing.dependencies, *dependencies])
        self._ensure_edge(parent_id, node_id, "requires_all" if kind != "or" else "allows_any")
        for dependency in dependencies:
            if dependency in self.state.nodes:
                self._ensure_edge(node_id, dependency, "depends_on")
        if node_id in seen or len(seen) >= 32:
            return
        next_seen = {*seen, node_id}
        children = requirement.get("children")
        if isinstance(children, list):
            for index, child in enumerate(children[:24]):
                if isinstance(child, Mapping):
                    self._materialize_requirement(
                        child,
                        parent_id=node_id,
                        branch_id=branch_id,
                        fallback=f"{fallback}:{index + 1}",
                        seen=next_seen,
                    )

    def _ensure_edge(self, source: str, target: str, kind: str) -> None:
        edge_id = f"{kind}:{source}:{target}"
        if any(edge.id == edge_id for edge in self.state.edges):
            return
        self.state.edges.append(ProposalEdge(id=edge_id, source=source, target=target, kind=kind))

    def ingest_live_candidates(
        self, reports: Sequence[Mapping[str, Any]], synthesis: Mapping[str, Any]
    ) -> None:
        report_map = {
            str(report.get("agent_id")): report
            for report in reports
            if str(report.get("agent_id", "")).strip()
        }
        dependencies = self._live_dependency_ids(
            {"constraints": self.state.institution.hard_constraints}
        )
        request = synthesis.get("decision_request")
        options = request.get("options") if isinstance(request, Mapping) else []
        if isinstance(options, list) and len(options) >= 2:
            for option in options:
                if isinstance(option, Mapping):
                    self.add_or_update_branch(
                        _candidate_from_option(option, report_map, dependencies)
                    )
            for branch_id in list(self.state.frontier):
                branch = self.state.branches[branch_id]
                if branch_id.startswith("branch:agent_") and branch.status == "active":
                    self.archive_branch(
                        branch_id, reason="superseded by explicit synthesized alternatives"
                    )
        elif not self.state.branches:
            for report in reports:
                if isinstance(report, Mapping):
                    self.add_or_update_branch(_candidate_from_report(report, dependencies))
        self._consolidate_exact_duplicates()

    def _consolidate_exact_duplicates(self) -> None:
        by_key: dict[str, str] = {}
        for branch_id in list(self.state.frontier):
            branch = self.state.branches[branch_id]
            if not branch.semantic_key:
                continue
            if branch.semantic_key in by_key:
                self.merge_equivalent(branch_id, by_key[branch.semantic_key])
            else:
                by_key[branch.semantic_key] = branch_id

    def _utility_bounds(self, branch: ProposalBranch) -> tuple[float, float]:
        bounds = _preference_bounds(self.state)
        lower = _linear_extreme(branch.lower_bounds, bounds, maximize=False)
        upper = _linear_extreme(branch.upper_bounds, bounds, maximize=True)
        return (max(0.0, lower), min(1.0, upper))

    def _option_value(self, branch: ProposalBranch, incumbent: ProposalBranch) -> float:
        if branch.id == incumbent.id:
            return 0.0
        coefficients = {
            dimension: branch.upper_bounds.get(dimension, 0.5)
            - incumbent.lower_bounds.get(dimension, 0.5)
            for dimension in self.state.institution.preference_dimensions
        }
        return max(
            0.0, _linear_extreme(coefficients, _preference_bounds(self.state), maximize=True)
        )

    def evaluate(self) -> None:
        candidates = [
            branch for branch in self.state.branches.values() if branch.status != "merged"
        ]
        if not candidates:
            self.state.incumbent_id = None
            self.state.anytime_gap = 0.0
            self.state.operational_consensus = False
            self.state.consensus_reason = "no_surviving_proposal"
            return
        for branch in candidates:
            branch.lower_utility, branch.upper_utility = self._utility_bounds(branch)
        incumbent = max(
            candidates, key=lambda branch: (branch.lower_utility, branch.reliability, branch.id)
        )
        self.state.incumbent_id = incumbent.id
        for branch in candidates:
            branch.option_value = self._option_value(branch, incumbent)
            potential = (
                max(0.0, branch.upper_utility - branch.lower_utility)
                if branch.id == incumbent.id
                else branch.option_value
            )
            boost = 1.35 if branch.verification_requested else 1.0
            branch.priority = (
                potential * max(0.05, branch.reliability) * boost / max(0.05, branch.expand_cost)
            )
        active = [
            self.state.branches[item] for item in self.state.frontier if item in self.state.branches
        ]
        self.state.bound_coverage = (
            sum(1 for branch in active if branch.bounds_verified) / len(active) if active else 0.0
        )
        self.state.anytime_gap_certified = bool(
            active and all(branch.bounds_verified for branch in active)
        )
        self.state.anytime_gap = max(
            [max(0.0, branch.upper_utility - incumbent.lower_utility) for branch in active] or [0.0]
        )
        alternatives = [branch for branch in candidates if branch.id != incumbent.id]
        max_option = max([branch.option_value for branch in alternatives] or [0.0])
        if max_option <= self.state.institution.consensus_epsilon:
            self.state.operational_consensus = True
            self.state.consensus_reason = "surviving_option_value_below_epsilon"
        elif self.state.compute_remaining <= 0:
            self.state.operational_consensus = False
            self.state.consensus_reason = "budget_exhausted_with_unresolved_gap"
        elif self.state.tokens_remaining <= 0:
            self.state.operational_consensus = False
            self.state.consensus_reason = "token_budget_exhausted_with_unresolved_gap"
        elif self.state.latency_remaining_ms <= 0:
            self.state.operational_consensus = False
            self.state.consensus_reason = "latency_exhausted_with_unresolved_gap"
        else:
            self.state.operational_consensus = False
            self.state.consensus_reason = "valuable_dissent_survives"

    def _operator_for_branch(self, branch: ProposalBranch) -> str:
        if branch.verification_requested:
            return "verify"
        if branch.needs_recompute:
            return "repair"
        if branch.expansion_count == 0:
            return "criticize"
        if branch.lower_bounds.get("constraint_fit", 0.5) < 0.45:
            return "repair"
        if (self.state.tool_calls_remaining > 0) and any(
            bool(tool.get("runtime_verified")) for tool in self.state.institution.tools
        ):
            return "retrieve"
        return "propose"

    def _operation_estimate(self, branch: ProposalBranch, operator: str) -> dict[str, int]:
        return {
            "compute": max(1, int(math.ceil(branch.expand_cost))),
            "tokens": max(0, int(branch.estimated_tokens)),
            "latency_ms": max(0, int(branch.estimated_latency_ms)),
            "tool_calls": 1 if operator == "retrieve" else 0,
        }

    def _normalize_reserve(self, reserve: Optional[Mapping[str, Any]]) -> dict[str, int]:
        raw = reserve if isinstance(reserve, Mapping) else {}
        return {
            "compute": max(0, _safe_int(raw.get("compute"), 0)),
            "tokens": max(0, _safe_int(raw.get("tokens"), 0)),
            "latency_ms": max(0, _safe_int(raw.get("latency_ms"), 0)),
            "tool_calls": max(0, _safe_int(raw.get("tool_calls"), 0)),
        }

    def _budget_after_reserve(self, reserve: Mapping[str, int]) -> dict[str, int]:
        return {
            "compute": max(0, self.state.compute_remaining - reserve["compute"]),
            "tokens": max(0, self.state.tokens_remaining - reserve["tokens"]),
            "latency_ms": max(0, self.state.latency_remaining_ms - reserve["latency_ms"]),
            "tool_calls": max(0, self.state.tool_calls_remaining - reserve["tool_calls"]),
        }

    @staticmethod
    def _fits_budget(estimated: Mapping[str, int], available: Mapping[str, int]) -> bool:
        return all(
            int(estimated.get(name, 0)) <= int(available.get(name, 0))
            for name in ("compute", "tokens", "latency_ms", "tool_calls")
        )

    def _normalized_operation_cost(self, costs: Mapping[str, int]) -> float:
        institution = self.state.institution
        return max(
            1e-06,
            float(costs["compute"]) / max(1, institution.compute_budget)
            + float(costs["tokens"]) / max(1, institution.token_budget)
            + float(costs["latency_ms"]) / max(1, institution.latency_budget_ms)
            + float(costs["tool_calls"]) / max(1, institution.tool_budget),
        )

    def _branch_gain(self, branch: ProposalBranch) -> float:
        potential = (
            max(0.0, branch.upper_utility - branch.lower_utility)
            if branch.id == self.state.incumbent_id
            else branch.option_value
        )
        return potential * max(0.05, branch.reliability)

    def record_compute_cost(
        self,
        *,
        compute: int = 0,
        tokens: int = 0,
        latency_ms: int = 0,
        tool_calls: int = 0,
    ) -> None:
        actual = {
            "compute": max(0, int(compute)),
            "tokens": max(0, int(tokens)),
            "latency_ms": max(0, int(latency_ms)),
            "tool_calls": max(0, int(tool_calls)),
        }
        for name, amount in actual.items():
            self.state.lifetime_compute[name] += amount
        self.state.compute_remaining = max(0, self.state.compute_remaining - actual["compute"])
        self.state.tokens_remaining = max(0, self.state.tokens_remaining - actual["tokens"])
        self.state.latency_remaining_ms = max(
            0, self.state.latency_remaining_ms - actual["latency_ms"]
        )
        self.state.tool_calls_remaining = max(
            0, self.state.tool_calls_remaining - actual["tool_calls"]
        )

    def budget_status(self) -> dict[str, Any]:
        institution = self.state.institution
        remaining = {
            "compute": self.state.compute_remaining,
            "tokens": self.state.tokens_remaining,
            "latency_ms": self.state.latency_remaining_ms,
            "tool_calls": self.state.tool_calls_remaining,
        }
        limits = {
            "compute": institution.compute_budget,
            "tokens": institution.token_budget,
            "latency_ms": institution.latency_budget_ms,
            "tool_calls": institution.tool_budget,
        }
        lifetime = {name: max(0, int(self.state.lifetime_compute.get(name, 0))) for name in limits}
        return {
            "used": lifetime,
            "remaining": remaining,
            "limits": limits,
            "overrun": {name: max(0, lifetime[name] - limits[name]) for name in limits},
        }

    def plan_next_operation(
        self,
        *,
        excluded_operators: Sequence[str] = (),
        reserve: Optional[Mapping[str, Any]] = None,
        cost_estimator: Callable[[ProposalBranch, str], Mapping[str, Any]],
    ) -> Optional[dict[str, Any]]:
        self.evaluate()
        normalized_reserve = self._normalize_reserve(reserve)
        available = self._budget_after_reserve(normalized_reserve)
        if self.state.operational_consensus:
            self.state.scheduler_decision = {
                "action": "stop",
                "reason": self.state.consensus_reason,
                "reserve": normalized_reserve,
                "available_after_reserve": available,
            }
            return None
        active = [
            self.state.branches[branch_id]
            for branch_id in self.state.frontier
            if branch_id in self.state.branches
            and self.state.branches[branch_id].status == "active"
        ]
        affected = [branch for branch in active if branch.needs_recompute]
        if affected:
            active = affected
        if not active:
            self.state.scheduler_decision = {
                "action": "stop",
                "reason": "no_active_branch",
                "reserve": normalized_reserve,
                "available_after_reserve": available,
            }
            return None
        ranked: list[tuple[float, str, ProposalBranch, str, dict[str, int], float]] = []
        blocked_by_budget: list[dict[str, Any]] = []
        excluded = []
        for branch in active:
            operator = self._operator_for_branch(branch)
            estimated = self._operation_estimate(branch, operator)
            for resource, cost in cost_estimator(branch, operator).items():
                estimated[resource] = max(estimated[resource], cost)
            if not self._fits_budget(estimated, available):
                blocked_by_budget.append(
                    {"branch_id": branch.id, "operator": operator, "estimated_cost": estimated}
                )
                continue
            expected_gain = self._branch_gain(branch)
            normalized_cost = self._normalized_operation_cost(estimated)
            gain_per_cost = expected_gain / normalized_cost
            if operator in excluded_operators and (
                gain_per_cost >= self.state.institution.min_gain_per_cost
            ):
                excluded.append({"branch_id": branch.id, "operator": operator})
                continue
            ranked.append((gain_per_cost, branch.id, branch, operator, estimated, expected_gain))
        if excluded and (not ranked) and (not blocked_by_budget):
            self.state.scheduler_decision = {
                "action": "stop",
                "reason": "eligible_operators_excluded",
                "excluded_operations": excluded,
                "reserve": normalized_reserve,
                "available_after_reserve": available,
            }
            return None
        if not ranked:
            self.state.scheduler_decision = {
                "action": "stop",
                "reason": "no_operation_fits_after_synthesis_reserve",
                "reserve": normalized_reserve,
                "available_after_reserve": available,
                "blocked_operations": sorted(blocked_by_budget, key=lambda item: item["branch_id"]),
                "cost_estimate_source": "runtime_prompt_projection",
            }
            return None
        gain_per_cost, _, branch, operator, estimated, expected_gain = max(
            ranked, key=lambda item: (item[0], item[1])
        )
        threshold = self.state.institution.min_gain_per_cost
        if gain_per_cost < threshold:
            if branch.id == self.state.incumbent_id:
                self.state.scheduler_decision = {
                    "action": "stop",
                    "reason": "marginal_gain_per_cost_below_threshold",
                    "branch_id": branch.id,
                    "expected_gain": round(expected_gain, 6),
                    "estimated_cost": estimated,
                    "gain_per_cost": round(gain_per_cost, 6),
                    "threshold": threshold,
                    "reserve": normalized_reserve,
                    "available_after_reserve": available,
                }
                return None
            decision = {
                "action": "archive",
                "reason": "marginal_gain_per_cost_below_threshold",
                "branch_id": branch.id,
                "expected_gain": round(expected_gain, 6),
                "estimated_cost": {"compute": 0, "tokens": 0, "latency_ms": 0, "tool_calls": 0},
                "gain_per_cost": round(gain_per_cost, 6),
                "threshold": threshold,
                "reserve": normalized_reserve,
                "available_after_reserve": available,
            }
            self.state.scheduler_decision = decision
            return {
                "operator": "archive",
                "branch_id": branch.id,
                "uses_tool": False,
                "reason": "marginal gain per estimated cost below institutional threshold",
                "schedule": deepcopy(decision),
            }
        decision = {
            "action": "deliberate",
            "reason": "highest marginal gain per estimated cost",
            "branch_id": branch.id,
            "operator": operator,
            "expected_gain": round(expected_gain, 6),
            "estimated_cost": estimated,
            "cost_estimate_source": "runtime_prompt_projection",
            "gain_per_cost": round(gain_per_cost, 6),
            "threshold": threshold,
            "reserve": normalized_reserve,
            "available_after_reserve": available,
        }
        self.state.scheduler_decision = decision
        return {
            "operator": operator,
            "branch_id": branch.id,
            "uses_tool": operator == "retrieve",
            "reason": "highest marginal gain per estimated cost",
            "dependencies": list(branch.dependencies),
            "requirements": deepcopy(branch.requirements),
            "schedule": deepcopy(decision),
        }

    def apply_operator_observation(
        self,
        operation: Mapping[str, Any],
        observation: Mapping[str, Any],
        *,
        source_type: str = "agent_observation",
        elapsed_ms: int = 0,
        token_cost: int = 0,
        compute_cost: int = 1,
    ) -> dict[str, Any]:
        operator = str(operation.get("operator") or "")
        branch_id = str(operation.get("branch_id") or "")
        if operator not in self.state.institution.operators and operator != "archive":
            raise ValueError(f"operator is not allowed by the institution: {operator}")
        if branch_id not in self.state.branches:
            raise ValueError(f"unknown branch: {branch_id}")
        if operator == "archive":
            self.archive_branch(
                branch_id,
                reason=str(operation.get("reason") or "reversible low-priority archive"),
            )
            record = {
                "operator": operator,
                "branch_id": branch_id,
                "archived": True,
                "schedule": deepcopy(operation.get("schedule") or {}),
            }
            return record
        normalized_compute_cost = max(1, int(compute_cost))
        normalized_token_cost = max(0, int(token_cost))
        normalized_elapsed_ms = max(0, int(elapsed_ms))
        uses_tool = bool(operation.get("uses_tool"))
        actual_cost = {
            "compute": normalized_compute_cost,
            "tokens": normalized_token_cost,
            "latency_ms": normalized_elapsed_ms,
            "tool_calls": 1 if uses_tool else 0,
        }
        reserve = self._normalize_reserve(
            (operation.get("schedule") or {}).get("reserve")
            if isinstance(operation.get("schedule"), Mapping)
            else None
        )
        available = self._budget_after_reserve(reserve)
        remaining_before = {
            "compute": self.state.compute_remaining,
            "tokens": self.state.tokens_remaining,
            "latency_ms": self.state.latency_remaining_ms,
            "tool_calls": self.state.tool_calls_remaining,
        }
        schedule = (
            operation.get("schedule") if isinstance(operation.get("schedule"), Mapping) else {}
        )
        raw_estimated_cost = (
            schedule.get("estimated_cost")
            if isinstance(schedule.get("estimated_cost"), Mapping)
            else {}
        )
        estimated_cost = {
            name: max(0, int(raw_estimated_cost.get(name, actual_cost[name])))
            for name in actual_cost
        }
        cost_overrun = {
            "estimate": {
                name: max(0, actual_cost[name] - estimated_cost[name]) for name in actual_cost
            },
            "synthesis_reserve": {
                name: max(0, actual_cost[name] - available[name]) for name in actual_cost
            },
            "total_budget": {
                name: max(0, actual_cost[name] - remaining_before[name]) for name in actual_cost
            },
        }
        self.record_compute_cost(
            compute=normalized_compute_cost,
            tokens=normalized_token_cost,
            latency_ms=normalized_elapsed_ms,
            tool_calls=1 if uses_tool else 0,
        )
        branch = self.state.branches[branch_id]
        was_incremental_recompute = branch.needs_recompute
        branch.expansion_count += 1
        branch.verification_requested = False
        branch.needs_recompute = False
        branch.invalidated_dependencies = []
        if was_incremental_recompute:
            recomputed = self.state.last_update_plan.setdefault("recomputed_branch_ids", [])
            if branch_id not in recomputed:
                recomputed.append(branch_id)
        branch.expand_cost = float(normalized_compute_cost)
        if normalized_token_cost > 0:
            branch.estimated_tokens = normalized_token_cost
        if normalized_elapsed_ms > 0:
            branch.estimated_latency_ms = normalized_elapsed_ms
        assessments = observation.get("assessments")
        if isinstance(assessments, Mapping):
            for dimension, raw in assessments.items():
                if dimension not in self.state.institution.preference_dimensions:
                    continue
                value = raw if isinstance(raw, Mapping) else {}
                lower = _clamp(value.get("lower"), branch.lower_bounds.get(dimension, 0.35))
                upper = _clamp(value.get("upper"), branch.upper_bounds.get(dimension, 0.75))
                branch.lower_bounds[dimension] = min(lower, upper)
                branch.upper_bounds[dimension] = max(lower, upper)
                branch.bound_source[dimension] = source_type
            branch.bounds_verified = False
        evidence_ids: list[str] = []
        raw_evidence = observation.get("evidence")
        if isinstance(raw_evidence, list):
            for index, item in enumerate(raw_evidence[:16]):
                if not isinstance(item, Mapping):
                    continue
                evidence_id = _safe_id(
                    item.get("id"),
                    f"evidence:operator:{_stable_digest([branch_id, operator, index, item])}",
                )
                if not evidence_id.startswith("evidence:"):
                    evidence_id = f"evidence:{evidence_id}"
                self._upsert_atom(
                    {
                        "id": evidence_id,
                        "kind": "evidence",
                        "label": str(item.get("label") or f"{operator} observation")[:500],
                        "value": deepcopy(item.get("value", item.get("summary", True))),
                    },
                    record_change=False,
                )
                evidence_ids.append(evidence_id)
                branch.dependencies = _unique([*branch.dependencies, evidence_id])
        proposed = observation.get("proposed_branches")
        added: list[str] = []
        if isinstance(proposed, list):
            for item in proposed[:4]:
                if not isinstance(item, Mapping):
                    continue
                candidate = dict(item)
                candidate.setdefault("dependencies", list(branch.dependencies))
                candidate.setdefault(
                    "bound_source", {dimension: source_type for dimension in DEFAULT_DIMENSIONS}
                )
                candidate["bounds_verified"] = False
                added.append(self.add_or_update_branch(candidate).id)
        self._materialize_branch_graph(branch)
        record = {
            "revision": self.state.revision + 1,
            "operator": operator,
            "branch_id": branch_id,
            "source_type": source_type,
            "trusted": False,
            "elapsed_ms": max(0, int(elapsed_ms)),
            "token_cost": max(0, int(token_cost)),
            "compute_cost": normalized_compute_cost,
            "actual_cost": actual_cost,
            "estimated_cost": estimated_cost,
            "cost_overrun": cost_overrun,
            "actual_within_estimate": not any(cost_overrun["estimate"].values()),
            "lifetime_compute": deepcopy(self.state.lifetime_compute),
            "schedule": deepcopy(operation.get("schedule") or {}),
            "budget_after": self.budget_status(),
            "summary": str(observation.get("summary") or "")[:1000],
            "evidence_ids": evidence_ids,
            "added_branches": added,
        }
        self.state.revision += 1
        self.evaluate()
        return record

    def archive_branch(self, branch_id: str, *, reason: str) -> DeliberationCertificate:
        branch = self.state.branches[branch_id]
        if branch.status == "merged":
            raise ValueError(f"a {branch.status} branch cannot be heuristically archived")
        dependency_ids = _unique(branch.dependencies)
        certificate = DeliberationCertificate(
            id=f"certificate:archive:{branch_id.removeprefix('branch:')}:{self.state.revision + 1}",
            kind="heuristic_archive",
            branch_id=branch_id,
            reason=reason,
            dependencies=dependency_ids,
        )
        self.state.certificates[certificate.id] = certificate
        branch.archive_certificate_id = certificate.id
        self.state.revision += 1
        self._move_branch(branch_id, "archived")
        self.evaluate()
        return certificate

    def merge_equivalent(self, branch_id: str, target_id: str) -> DeliberationCertificate:
        branch = self.state.branches[branch_id]
        target = self.state.branches[target_id]
        exact = bool(branch.semantic_key and branch.semantic_key == target.semantic_key)
        certificate = DeliberationCertificate(
            id=f"certificate:merge:{branch_id.removeprefix('branch:')}:{self.state.revision + 1}",
            kind="structural_merge",
            branch_id=branch_id,
            reason="exact semantic key and shared structured outcome",
            dependencies=_unique([*branch.dependencies, *target.dependencies]),
        )
        self.state.certificates[certificate.id] = certificate
        self.state.revision += 1
        if exact:
            branch.merged_into = target_id
            target.supporting_agent_ids = _unique(
                [*target.supporting_agent_ids, *branch.supporting_agent_ids]
            )
            target.dependencies = _unique([*target.dependencies, *branch.dependencies])
            self._move_branch(branch_id, "merged")
        self.evaluate()
        return certificate

    def _move_branch(self, branch_id: str, status: str) -> None:
        branch = self.state.branches[branch_id]
        branch.status = status
        self.state.frontier = [item for item in self.state.frontier if item != branch_id]
        self.state.archive = [item for item in self.state.archive if item != branch_id]
        if status == "active":
            self.state.frontier.append(branch_id)
        elif status == "archived":
            self.state.archive.append(branch_id)
        self.state.frontier = _unique(self.state.frontier)
        self.state.archive = _unique(self.state.archive)

    def update_specification(
        self,
        atom_id: str,
        value: Any,
        *,
        label: Optional[str] = None,
        kind: str = "evidence",
    ) -> list[str]:
        normalized_id = _safe_id(atom_id, f"atom:{_stable_digest([label, value])}")
        atom = self.state.specification.get(normalized_id)
        if atom and atom.value == value:
            return []
        if atom is None:
            atom = SpecificationAtom(
                id=normalized_id,
                kind=kind,
                label=str(label or normalized_id)[:500],
                value=deepcopy(value),
            )
            self.state.specification[normalized_id] = atom
        else:
            atom.value = deepcopy(value)
            atom.generation += 1
        self._ensure_spec_node(atom)
        self.state.revision += 1
        reopened = self._invalidate_dependencies([normalized_id])
        self.evaluate()
        return reopened

    def _invalidate_dependencies(self, changed_atom_ids: Sequence[str]) -> list[str]:
        impacted = set(str(item) for item in changed_atom_ids)
        changed = True
        while changed:
            changed = False
            for edge in self.state.edges:
                if edge.target in impacted and (edge.source not in impacted):
                    impacted.add(edge.source)
                    changed = True
            for node in self.state.nodes.values():
                if set(node.dependencies).intersection(impacted) and node.id not in impacted:
                    impacted.add(node.id)
                    changed = True
        affected_branch_ids = sorted(
            {
                node.branch_id
                for node in self.state.nodes.values()
                if node.id in impacted and node.branch_id in self.state.branches
            }
            | {
                branch.id
                for branch in self.state.branches.values()
                if set(branch.dependencies).intersection(impacted)
            }
        )
        reusable_branch_ids = sorted(
            branch.id
            for branch in self.state.branches.values()
            if branch.status != "merged" and branch.id not in affected_branch_ids
        )
        for branch_id in affected_branch_ids:
            branch = self.state.branches[branch_id]
            branch.needs_recompute = True
            branch.invalidated_dependencies = sorted(
                set(branch.dependencies).intersection(impacted)
            )
        reopened: list[str] = []
        progress = True
        while progress:
            progress = False
            for certificate in self.state.certificates.values():
                dependency_hits = impacted.intersection(certificate.dependencies)
                if not certificate.valid or not dependency_hits:
                    continue
                certificate.valid = False
                branch = self.state.branches.get(certificate.branch_id)
                recoverable_statuses = {"archived", "merged"}
                if branch and branch.status in recoverable_statuses:
                    branch.archive_certificate_id = None
                    branch.merged_into = None
                    self._move_branch(branch.id, "active")
                    reopened.append(branch.id)
                    proposal_id = f"proposal:{branch.id.removeprefix('branch:')}"
                    if proposal_id not in impacted:
                        impacted.add(proposal_id)
                        progress = True
        if reopened:
            self.state.operational_consensus = False
            self.state.consensus_reason = "dependency_change_reopened_dissent"
        self.state.last_update_plan = {
            "changed_dependencies": sorted(str(item) for item in changed_atom_ids),
            "affected_branch_ids": affected_branch_ids,
            "reused_branch_ids": reusable_branch_ids,
            "reopened_branch_ids": _unique(reopened),
            "recomputed_branch_ids": [],
        }
        return _unique(reopened)


def validate_care_state(state: CAREState) -> list[str]:
    errors: list[str] = []
    known = set(state.branches)
    for collection_name, values in (
        ("frontier", state.frontier),
        ("archive", state.archive),
    ):
        unknown = set(values).difference(known)
        if unknown:
            errors.append(f"{collection_name} contains unknown branches: {sorted(unknown)}")
        if len(values) != len(set(values)):
            errors.append(f"{collection_name} contains duplicate branches")
    if set(state.frontier).intersection(state.archive):
        errors.append("frontier and archive overlap")
    for branch_id, branch in state.branches.items():
        memberships = {
            "frontier": branch_id in state.frontier,
            "archive": branch_id in state.archive,
        }
        if branch.status == "active" and (not memberships["frontier"]):
            errors.append(f"{branch.status} branch is absent from frontier: {branch_id}")
        if branch.status == "archived" and (not memberships["archive"]):
            errors.append(f"archived branch is absent from archive: {branch_id}")
        if branch.status == "merged" and any(memberships.values()):
            errors.append(f"merged branch remains in an active collection: {branch_id}")
    for branch_id in state.archive:
        branch = state.branches[branch_id]
        certificate = state.certificates.get(branch.archive_certificate_id or "")
        if not certificate or certificate.kind != "heuristic_archive" or (not certificate.valid):
            errors.append(f"archived branch lacks a valid reversible certificate: {branch_id}")
    for edge in state.edges:
        if edge.source not in state.nodes or edge.target not in state.nodes:
            errors.append(f"dangling proposal edge: {edge.id}")
    if (
        state.compute_remaining < 0
        or state.tool_calls_remaining < 0
        or state.human_attention_remaining < 0
        or (state.latency_remaining_ms < 0)
        or (state.tokens_remaining < 0)
    ):
        errors.append("budgets cannot be negative")
    if any(
        _safe_int(state.lifetime_compute.get(name), 0) < 0
        for name in ("compute", "tokens", "latency_ms", "tool_calls")
    ):
        errors.append("lifetime compute ledger cannot be negative")
    if state.anytime_gap_certified and any(
        not state.branches[branch_id].bounds_verified
        for branch_id in state.frontier
        if branch_id in state.branches
    ):
        errors.append("certified anytime gap contains unverified branch bounds")
    if state.incumbent_id and state.incumbent_id not in state.branches:
        errors.append("incumbent is absent from branch registry")
    return errors
