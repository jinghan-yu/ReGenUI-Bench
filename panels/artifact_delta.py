from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from copy import deepcopy
from typing import Any, Optional

SCHEMA = "artifact-delta"
_LIMITS = {"metrics": 6, "timeline": 31, "sections": 10, "items": 16}
_FIELDS = {
    "metrics": {"label": 80, "value": 120, "detail": 320, "tone": 20},
    "timeline": {
        "label": 40,
        "title": 160,
        "summary": 700,
        "fallback": 700,
        "image_query": 180,
    },
    "sections": {"title": 160, "summary": 900},
    "items": {"title": 160, "content": 1200},
}
_ACTIVITY_FIELDS = {
    "time",
    "title",
    "location",
    "transport",
    "walk_minutes",
    "rest",
    "cost",
    "note",
}
_REQUIRED = {"metrics": ("value",), "timeline": ("title",), "sections": ("title",)}
_SYNTHESIS_FIELDS = {
    "answer",
    "executive_summary",
    "decisions",
    "open_questions",
    "workspace_updates",
    "coordination",
    "decision_request",
}


DELTA_INSTRUCTION = (
    "\nFor payload.artifact_delta_contract only, this is a typed transition in the same task. "
    "Revalidate ALL current task_spec constraints, current independent_agent_reports (including "
    "updated or stale reports), evidence and cross-tool interactions; retained presentation is not a "
    "certificate of feasibility. Return the normal answer, executive_summary, decisions, "
    "open_questions, workspace_updates, coordination and a COMPLETE current decision_request. Instead "
    "of repeating workspace_artifact, you may return workspace_artifact_delta with schema_version, "
    "base_revision, base_artifact_sha256, artifact_fields and changes. Copy the three binding fields "
    "exactly from the contract. artifact_fields may change only title, summary, navigation_label, "
    "provisional or assumptions. changes is an array of at most 64 objects: {collection,id,fields}, "
    "with collection metrics/timeline/sections, or {collection:'items',section_id,id,fields}. Use "
    "canonical lowercase ASCII IDs. Existing IDs update only supplied fields; omitted fields/items "
    "remain unchanged. New IDs must include a value (metric), title (timeline/section), or "
    "title/content (item). Add a section before its new items. Use the allowed fields in the "
    "contract; no deletion/reordering, kind change, tools/verification/media edits, "
    "task_spec/budget/evidence/confirmation edits or arbitrary JSON paths. Always revise affected "
    "content and explicitly list changed or reused content in workspace_updates. Never reuse an "
    "obsolete conclusion merely because an item ID is stable. If deletion, reordering, lodging/tool "
    "changes, extensive reconstruction or unsupported structure is needed, return the original "
    "complete workspace_artifact instead, WITHOUT a delta. Keep the normal JSON types, stable IDs, "
    "concrete deliverable and required conflict/information checks."
)


def artifact_digest(artifact: Mapping[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(artifact, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _identity(value: Any, limit: int = 120) -> bool:
    return isinstance(value, str) and bool(re.fullmatch("[a-z0-9_-]{1," + str(limit) + "}", value))


def _base_supported(artifact: Mapping[str, Any]) -> bool:
    if not isinstance(artifact.get("title"), str) or not artifact["title"].strip():
        return False
    for collection in ("metrics", "timeline", "sections"):
        rows = artifact.get(collection)
        if not isinstance(rows, list) or len(rows) > _LIMITS[collection]:
            return False
        if not all((isinstance(r, Mapping) for r in rows)):
            return False
        ids = [r.get("id") for r in rows]
        identified = [x for x in ids if x is not None]
        prospective = [x if x is not None else f"metric_{index + 1}" for index, x in enumerate(ids)]
        if (
            not all((_identity(x, 80) for x in identified))
            or len(set(prospective)) != len(prospective)
            or len(set(identified)) != len(identified)
            or (collection != "metrics" and len(identified) != len(ids))
        ):
            return False
        if collection == "sections":
            for section in rows:
                items = section.get("items")
                if not isinstance(items, list) or len(items) > _LIMITS["items"]:
                    return False
                item_ids = [r.get("id") if isinstance(r, Mapping) else None for r in items]
                if not all((_identity(x) for x in item_ids)) or len(set(item_ids)) != len(item_ids):
                    return False
    return bool(
        artifact["metrics"]
        or artifact["timeline"]
        or any((s["items"] for s in artifact["sections"]))
    )


def build_delta_contract(
    prior_workspace: Mapping[str, Any],
    *,
    revision: int,
    profile_id: str,
    artifact_kind: str,
    transition: Optional[str],
) -> Optional[dict]:
    if transition not in {"app_receipt_promotion", "submitted_answers"}:
        return None
    old_task = prior_workspace.get("task_spec")
    artifact = prior_workspace.get("workspace_artifact")
    if not isinstance(old_task, Mapping) or not isinstance(artifact, Mapping):
        return None
    old_profile = old_task.get("scenario_profile") or {}
    old_profile_id = old_profile.get("id") if isinstance(old_profile, Mapping) else None
    if (old_profile_id or old_task.get("scenario_id")) != profile_id:
        return None
    if artifact.get("kind") != artifact_kind or not _base_supported(artifact):
        return None
    return {
        "schema_version": SCHEMA,
        "base_revision": revision,
        "base_artifact_sha256": artifact_digest(artifact),
        "transition": transition,
        "kind": artifact_kind,
        "allowed_fields": {
            k: list(v)
            + (["meta"] if k in {"timeline", "items"} else [])
            + (["morning", "afternoon", "evening"] if k == "timeline" else [])
            for k, v in _FIELDS.items()
        },
        "activity_fields": sorted(_ACTIVITY_FIELDS),
        "unchanged_items_are_retained": True,
        "deletion_requires_full_artifact": True,
    }


def _field_values(collection: str, fields: Any) -> dict:
    if not isinstance(fields, Mapping) or not fields:
        raise ValueError("artifact delta fields must be a nonempty object")
    permitted = set(_FIELDS[collection])
    if collection in {"timeline", "items"}:
        permitted.add("meta")
    if collection == "timeline":
        permitted.update(("morning", "afternoon", "evening"))
    if set(fields) - permitted:
        raise ValueError("artifact delta contains protected or unsupported item fields")
    for key, value in fields.items():
        if key == "meta":
            if (
                not isinstance(value, list)
                or len(value) > 6
                or (not all((isinstance(x, str) for x in value)))
            ):
                raise ValueError("artifact delta meta must be a bounded string array")
        elif key in {"morning", "afternoon", "evening"}:
            if isinstance(value, str) and len(value) <= 700:
                continue
            if (
                not isinstance(value, Mapping)
                or set(value) - _ACTIVITY_FIELDS
                or (not all((isinstance(x, str) and len(x) <= 180 for x in value.values())))
            ):
                raise ValueError("artifact delta activity is unsupported")
        elif not isinstance(value, str) or len(value) > _FIELDS[collection][key]:
            raise ValueError("artifact delta item field has an invalid type or size")
    if (
        collection == "metrics"
        and "tone" in fields
        and (fields["tone"] not in {"neutral", "good", "warn", "danger"})
    ):
        raise ValueError("artifact delta metric tone is invalid")
    return deepcopy(dict(fields))


def merge_artifact_delta(
    raw: Mapping[str, Any],
    contract: Optional[Mapping[str, Any]],
    prior_artifact: Mapping[str, Any],
) -> dict:
    if "workspace_artifact_delta" not in raw:
        return deepcopy(dict(raw))
    if contract is None:
        raise ValueError("artifact delta is not enabled for this transition")
    required = _SYNTHESIS_FIELDS | {"workspace_artifact_delta"}
    if set(raw) != required:
        raise ValueError(
            "artifact delta requires complete synthesis fields and no protected fields"
        )
    if not isinstance(raw["coordination"], Mapping) or not isinstance(
        raw["decision_request"], Mapping
    ):
        raise ValueError("artifact delta must include current coordination and decision validation")
    request = raw["decision_request"]
    if (
        type(request.get("required")) is not bool
        or not isinstance(request.get("options"), list)
        or (not isinstance(request.get("information_request"), Mapping))
    ):
        raise ValueError("artifact delta must include complete decision validation")
    fields = request["information_request"].get("fields")
    if (
        not isinstance(fields, list)
        or not all((isinstance(x, Mapping) for x in fields))
        or (not all((isinstance(x, Mapping) for x in request["options"])))
    ):
        raise ValueError("artifact delta decision choices and fields must be typed arrays")
    if request["required"]:
        if not isinstance(request.get("conflict_key"), str) or not request["conflict_key"].strip():
            raise ValueError("artifact delta pending conflict needs an identity")
        has_options = any(
            (isinstance(x.get("label"), str) and x["label"].strip() for x in request["options"])
        )
        has_required_fields = any(
            (
                x.get("required", True) is True
                and isinstance(x.get("id"), str)
                and x["id"].strip()
                and isinstance(x.get("prompt") or x.get("label"), str)
                and (x.get("prompt") or x.get("label")).strip()
                for x in fields
            )
        )
        if not (has_options or has_required_fields):
            raise ValueError("artifact delta pending gate has no valid choices or required fields")
    delta = raw["workspace_artifact_delta"]
    if not isinstance(delta, Mapping) or set(delta) != {
        "schema_version",
        "base_revision",
        "base_artifact_sha256",
        "artifact_fields",
        "changes",
    }:
        raise ValueError("artifact delta schema is unsupported")
    for key in ("schema_version", "base_revision", "base_artifact_sha256"):
        if delta.get(key) != contract.get(key) or (
            key == "base_revision" and type(delta.get(key)) is not int
        ):
            raise ValueError("artifact delta base revision or digest is stale")
    if artifact_digest(prior_artifact) != contract["base_artifact_sha256"]:
        raise ValueError("artifact delta server base changed")
    headers = delta["artifact_fields"]
    if not isinstance(headers, Mapping) or set(headers) - {
        "title",
        "summary",
        "navigation_label",
        "provisional",
        "assumptions",
    }:
        raise ValueError("artifact delta contains protected artifact fields")
    for key, value in headers.items():
        if key == "provisional":
            valid = type(value) is bool
        elif key == "assumptions":
            valid = (
                isinstance(value, list)
                and len(value) <= 12
                and all((isinstance(x, str) for x in value))
            )
        else:
            valid = (
                isinstance(value, str)
                and len(value) <= {"title": 180, "summary": 1800, "navigation_label": 40}[key]
            )
            if key in {"title", "navigation_label"}:
                valid = valid and bool(value.strip())
        if not valid:
            raise ValueError("artifact delta header is invalid")
    changes = delta["changes"]
    if not isinstance(changes, list) or len(changes) > 64:
        raise ValueError("artifact delta changes must be a bounded array")
    artifact = deepcopy(dict(prior_artifact))
    artifact["verification"] = {
        "status": "not_required",
        "label": "",
        "message": "",
        "missing_field_ids": [],
        "pricing_evidence": "unavailable",
    }
    artifact.update(deepcopy(dict(headers)))
    seen = set()
    for change in changes:
        if not isinstance(change, Mapping):
            raise ValueError("artifact delta change must be an object")
        collection = change.get("collection")
        expected = {"collection", "id", "fields"} | (
            {"section_id"} if collection == "items" else set()
        )
        if (
            not isinstance(collection, str)
            or collection not in _FIELDS
            or set(change) != expected
            or (not _identity(change.get("id"), 120 if collection == "items" else 80))
        ):
            raise ValueError("artifact delta change identity or schema is invalid")
        section_id = change.get("section_id")
        if collection == "items":
            section = next((s for s in artifact["sections"] if s["id"] == section_id), None)
            if section is None:
                raise ValueError("artifact delta item references an unknown section")
            rows = section["items"]
        else:
            rows = artifact[collection]
        identity = (collection, section_id, change["id"])
        if identity in seen:
            raise ValueError("artifact delta repeats an ambiguous item update")
        seen.add(identity)
        fields = _field_values(collection, change["fields"])
        existing = next((item for item in rows if item.get("id") == change["id"]), None)
        if collection == "metrics" and any(
            (
                item.get("id") is None and change["id"] == f"metric_{index + 1}"
                for index, item in enumerate(rows)
            )
        ):
            raise ValueError("artifact delta cannot target an unbound server metric")
        if existing is None:
            if len(rows) >= _LIMITS[collection]:
                raise ValueError("artifact delta exceeds the original artifact collection limit")
            existing = {"id": change["id"]}
            if collection == "sections":
                existing["items"] = []
            rows.append(existing)
        existing.update(fields)
        required = _REQUIRED.get(collection, ())
        if any((not isinstance(existing.get(k), str) or not existing[k].strip() for k in required)):
            raise ValueError("artifact delta drops a mandatory artifact value")
        if collection == "items" and (
            not (existing.get("title", "").strip() or existing.get("content", "").strip())
        ):
            raise ValueError("artifact delta drops a mandatory item value")
    result = deepcopy(dict(raw))
    result.pop("workspace_artifact_delta")
    result["workspace_artifact"] = artifact
    return result
