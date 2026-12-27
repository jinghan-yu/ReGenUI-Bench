import json
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path

from .questions import _canonical_target, public_answer_record


def _object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Repeated key in record")
    return obj


def decode(text):
    def invalid_number(_):
        raise ValueError("Expected a finite number")

    return json.loads(text, object_pairs_hook=_object, parse_constant=invalid_number)


def _rows(file):
    return [decode(line) for line in file.read_text(encoding="utf-8").splitlines()]


@dataclass(frozen=True)
class Task:
    pair: dict
    profile: dict
    alternative: dict
    protocol: dict

    @property
    def id(self):
        return self.alternative["task_id"]

    @property
    def prefix(self):
        return self.pair["prefix_id"]

    @property
    def rule(self):
        return self.profile["revisions"][self.id]

    @property
    def questions(self):
        return self.protocol["clarification_ontology"]

    def slots(self, phase):
        if phase not in (0, 1, 2):
            raise ValueError("Invalid phase")
        if not phase:
            return ()
        key = "clarification" if phase == 1 else "revision"
        return tuple(self.pair[key]["required_slots"])

    def observe(self, phase):
        slots = self.slots(phase)
        updates = [self.pair["clarification"], self.alternative][:phase]
        view = {
            "episode_id": self.prefix,
            "phase": phase,
            "initial_query": self.pair["initial_query"],
            "released_updates": [
                {"id": f"update_{i}", "message": u["message"]} for i, u in enumerate(updates, 1)
            ],
            "clarification_ontology": list(self.questions),
            "actions": ["ask_user", "search_evidence", "inspect_evidence"],
        }
        if phase:
            schema = deepcopy(self.protocol["submission_schema"])
            schema["selections"] = [{"slot": s, "kind": s, "required": True} for s in slots]
            withdrawn = [s for s in self.slots(1) if s not in slots]
            if withdrawn:
                schema["withdrawn_slots"] = withdrawn
                schema["writeback_rule"] = (
                    "Commit the updated plan using the existing writeback action and currently released slots. "
                    "A successful writeback to a complete plan retires withdrawn slots. Omit them from the submission."
                )
            view["submission_schema"] = schema
            view["actions"].append("submit_provisional" if phase == 1 else "submit_final")
        return view

    def catalog(self, phase):
        self.slots(phase)
        for record in self.pair["evidence_records"]:
            if record["available_from_phase"] <= phase:
                yield {k: deepcopy(record[k]) for k in ("id", "kind", "label", "fields")}

    def search(self, phase, query="", kind=None, limit=5):
        if not isinstance(query, str) or (not query.strip() and not kind):
            raise ValueError("Supply a keyword or record kind")
        if type(limit) is not int or not 1 <= limit <= 5:
            raise ValueError("Search limit must be between one and five")
        term = _canonical_target(query)
        rows = []
        for record in self.catalog(phase):
            if kind and record["kind"] != kind:
                continue
            content = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            if term and term not in _canonical_target(content):
                continue
            rows.append(record)
            if len(rows) == limit:
                break
        return rows

    def inspect(self, phase, identifier):
        for r in self.catalog(phase):
            if r["id"] == identifier:
                return r
        raise ValueError("Record unavailable")

    def answer(self, phase, target, prompt):
        self.slots(phase)
        if target not in self.questions or not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("A question needs a public target and a prompt")
        row = public_answer_record(self.profile["answers"], target, prompt, phase)
        return (
            row["answer"]
            if row
            else "There is no additional information available for this question."
        )


def load_tasks():
    here = Path(__file__).resolve().parent
    data = here.parent / "data"
    protocol = decode((data / "protocol.json").read_text(encoding="utf-8"))
    pairs = _rows(data / "task_pairs.jsonl")
    rules = _rows(here / "rules.jsonl")
    by_prefix = {r["prefix_id"]: r for r in rules}
    if (
        len(pairs) != 50
        or len(by_prefix) != 50
        or len(by_prefix) != len(rules)
        or set(by_prefix) != {p["prefix_id"] for p in pairs}
    ):
        raise ValueError("Inconsistent pair identifiers")
    tasks = {}
    for pair in pairs:
        profile = by_prefix[pair["prefix_id"]]
        if sorted(a["category"] for a in profile["answers"]) != ["hard", "irrelevant", "soft"]:
            raise ValueError("Invalid user profile")
        if len({a["slot"] for a in profile["answers"]}) != 3 or any(
            a["slot"] not in protocol["clarification_ontology"] for a in profile["answers"]
        ):
            raise ValueError("Invalid question target")
        records = pair["evidence_records"]
        if len({r["id"] for r in records}) != len(records):
            raise ValueError("Duplicate record")
        choices = pair["revision"]["alternatives"]
        if len(choices) != 2 or {a["task_id"] for a in choices} != set(profile["revisions"]):
            raise ValueError("Inconsistent alternatives")
        if {r["branch"] for r in profile["revisions"].values()} != {"stable", "reversal"}:
            raise ValueError("Invalid pair")
        for choice in choices:
            task = Task(pair, profile, choice, protocol)
            if task.id in tasks or set(task.rule["operations"]) != set(task.slots(1)) | set(
                task.slots(2)
            ):
                raise ValueError("Invalid episode or slot")
            tasks[task.id] = task
    if len(tasks) != 100:
        raise ValueError("Expected 100 episodes")
    return tasks
