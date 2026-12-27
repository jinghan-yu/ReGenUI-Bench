from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Optional

ARTIFACT_STATUSES = frozenset({"active", "frozen", "stale"})


def _clamp(value: Any, default: float = 0.0) -> float:
    try:
        return min(1.0, max(0.0, float(value)))
    except (TypeError, ValueError):
        return default


def _string_tuple(values: Optional[Iterable[Any]]) -> tuple[str, ...]:
    if not values:
        return ()
    return tuple(sorted({str(value).strip() for value in values if str(value).strip()}))


@dataclass(frozen=True)
class AgentArtifact:
    agent_id: str
    generation: int
    revision: int
    status: str = "active"
    role: str = ""
    source_family: str = ""
    payload: Mapping[str, Any] = field(default_factory=dict)
    evidence_ids: tuple[str, ...] = ()
    covered_constraints: tuple[str, ...] = ()
    supported_branches: tuple[str, ...] = ()
    preference_dimensions: tuple[str, ...] = ()
    dependencies: tuple[str, ...] = ()
    compute_cost: float = 0.0

    def __post_init__(self) -> None:
        if not self.agent_id.strip():
            raise ValueError("agent artifact requires agent_id")
        if self.status not in ARTIFACT_STATUSES:
            raise ValueError("unsupported agent artifact status: %s" % self.status)
        if int(self.generation) < 1:
            raise ValueError("agent artifact generation must be >= 1")
        if float(self.compute_cost) < 0:
            raise ValueError("agent artifact compute_cost must be non-negative")
        object.__setattr__(self, "agent_id", self.agent_id.strip())
        object.__setattr__(self, "generation", int(self.generation))
        object.__setattr__(self, "revision", int(self.revision))
        object.__setattr__(self, "role", str(self.role))
        object.__setattr__(self, "source_family", str(self.source_family or self.agent_id))
        object.__setattr__(self, "payload", deepcopy(dict(self.payload)))
        object.__setattr__(self, "evidence_ids", _string_tuple(self.evidence_ids))
        object.__setattr__(self, "covered_constraints", _string_tuple(self.covered_constraints))
        object.__setattr__(self, "supported_branches", _string_tuple(self.supported_branches))
        object.__setattr__(self, "preference_dimensions", _string_tuple(self.preference_dimensions))
        object.__setattr__(self, "dependencies", _string_tuple(self.dependencies))
        object.__setattr__(self, "compute_cost", float(self.compute_cost))


def score_marginal_agent_value(
    artifact: AgentArtifact,
    peers: Sequence[AgentArtifact],
    *,
    constraints: Sequence[str] = (),
    preferences: Mapping[str, float],
) -> float:
    other_artifacts = [item for item in peers if item.agent_id != artifact.agent_id]
    other_evidence = {item for peer in other_artifacts for item in peer.evidence_ids}
    unique_evidence_ids = tuple(sorted(set(artifact.evidence_ids) - other_evidence))
    evidence_denominator = max(1, len(set(artifact.evidence_ids)))
    unique_evidence = len(unique_evidence_ids) / evidence_denominator
    target_constraints = set(_string_tuple(constraints))
    if not target_constraints:
        target_constraints = {
            item
            for candidate in [artifact] + other_artifacts
            for item in candidate.covered_constraints
        }
    other_constraints = {item for peer in other_artifacts for item in peer.covered_constraints}
    uniquely_covered = tuple(
        sorted((set(artifact.covered_constraints) & target_constraints) - other_constraints)
    )
    constraint_coverage = len(uniquely_covered) / max(1, len(target_constraints))
    branch_counts: dict[str, int] = {}
    for peer in other_artifacts:
        for branch in peer.supported_branches:
            branch_counts[branch] = branch_counts.get(branch, 0) + 1
    branch_values = [
        1.0 / (1.0 + branch_counts.get(branch, 0)) for branch in artifact.supported_branches
    ]
    minority_branch = sum(branch_values) / len(branch_values) if branch_values else 0.0
    total = sum(preferences.values())
    relevant = sum(preferences.get(key, 0) for key in artifact.preference_dimensions)
    preference_relevance = relevant / total if total else 0.0
    same_family_count = 1 + sum(
        1 for peer in other_artifacts if peer.source_family == artifact.source_family
    )
    family_discount = 1.0 / math.sqrt(same_family_count)
    own_evidence = set(artifact.evidence_ids)
    maximum_overlap = 0.0
    if own_evidence:
        for peer in other_artifacts:
            peer_evidence = set(peer.evidence_ids)
            union = own_evidence | peer_evidence
            overlap = len(own_evidence & peer_evidence) / len(union) if union else 0.0
            maximum_overlap = max(maximum_overlap, overlap)
    correlation_discount = family_discount * (1.0 - 0.5 * maximum_overlap)
    cost_penalty = artifact.compute_cost / (1.0 + artifact.compute_cost)
    gross_value = (
        0.3 * unique_evidence
        + 0.25 * constraint_coverage
        + 0.15 * minority_branch
        + 0.3 * preference_relevance
    )
    score = _clamp(gross_value * correlation_discount - 0.1 * cost_penalty)
    return round(score, 6)


@dataclass(frozen=True)
class SpecificationDelta:
    revision: int
    changed_keys: tuple[str, ...] = ()
    previous_revision: int = 0
    before: Mapping[str, Any] = field(default_factory=dict)
    after: Mapping[str, Any] = field(default_factory=dict)
    preference_dimensions: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "revision", int(self.revision))
        object.__setattr__(self, "previous_revision", int(self.previous_revision))
        object.__setattr__(self, "changed_keys", _string_tuple(self.changed_keys))
        object.__setattr__(self, "preference_dimensions", _string_tuple(self.preference_dimensions))
        object.__setattr__(self, "before", deepcopy(dict(self.before)))
        object.__setattr__(self, "after", deepcopy(dict(self.after)))

    def to_dict(self) -> dict[str, Any]:
        return {
            "previous_revision": self.previous_revision,
            "revision": self.revision,
            "changed_keys": list(self.changed_keys),
            "before": deepcopy(dict(self.before)),
            "after": deepcopy(dict(self.after)),
            "preference_dimensions": list(self.preference_dimensions),
        }


def _flatten_specification(value: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(value, Mapping):
        if not value and prefix:
            return {prefix: {}}
        flattened: dict[str, Any] = {}
        for key in sorted(value, key=lambda item: str(item)):
            path = "%s.%s" % (prefix, key) if prefix else str(key)
            flattened.update(_flatten_specification(value[key], path))
        return flattened
    if isinstance(value, (list, tuple)):
        if not value and prefix:
            return {prefix: []}
        flattened = {}
        for index, item in enumerate(value):
            path = "%s[%d]" % (prefix, index)
            flattened.update(_flatten_specification(item, path))
        return flattened
    return {prefix: deepcopy(value)}


def compute_specification_delta(
    previous: Mapping[str, Any],
    current: Mapping[str, Any],
    *,
    previous_revision: int = 0,
    revision: int = 1,
) -> SpecificationDelta:
    before_flat = _flatten_specification(previous)
    after_flat = _flatten_specification(current)
    changed = tuple(
        sorted(
            key
            for key in set(before_flat) | set(after_flat)
            if before_flat.get(key) != after_flat.get(key)
        )
    )
    preference_dimensions = set()
    for path in changed:
        normalized = path.replace("[", ".").replace("]", "")
        parts = normalized.split(".")
        if len(parts) >= 2 and parts[0] in {"preference", "preferences"}:
            preference_dimensions.add(parts[1])
    return SpecificationDelta(
        previous_revision=previous_revision,
        revision=revision,
        changed_keys=changed,
        before={key: deepcopy(before_flat.get(key)) for key in changed},
        after={key: deepcopy(after_flat.get(key)) for key in changed},
        preference_dimensions=tuple(sorted(preference_dimensions)),
    )


def _paths_overlap(dependency: str, changed_key: str) -> bool:
    left = dependency.replace("[", ".").replace("]", "").strip(".")
    right = changed_key.replace("[", ".").replace("]", "").strip(".")
    return left == right or left.startswith(right + ".") or right.startswith(left + ".")


def needs_refresh(artifact: AgentArtifact, delta: SpecificationDelta) -> bool:
    return (
        artifact.status == "stale"
        or bool(set(delta.preference_dimensions).intersection(artifact.preference_dimensions))
        or any(
            not artifact.dependencies
            or any(_paths_overlap(dep, key) for dep in artifact.dependencies)
            for key in delta.changed_keys
        )
    )
