from copy import deepcopy

from panels.evidence_retrieval import join_searches


def public_row(record):
    return {
        **record["fields"],
        "id": record["id"],
        "label": record["label"],
        "evidence_type": record["kind"],
    }


class Episode:
    def __init__(self, task):
        self._task = task
        self.phase = 0
        self.revision = 1
        self.turns = 0
        self.selections = {}
        self.applied = {}
        self.promotions = []
        self.answers = []
        self.tools = {}
        self.workspace = {}
        self.interaction = {}
        self.dirty = True
        self.result = {"task_id": task.id, "status": "running", "questions": []}

    @property
    def observation(self):
        return self._task.observe(self.phase)

    @property
    def slots(self):
        return self._task.slots(self.phase)

    @property
    def question(self):
        decision = self.workspace.get("decision_request", {})
        fields = decision.get("information_request", {}).get("fields", [])
        if fields:
            return {"question_target": fields[0]["id"], "prompt": fields[0]["prompt"]}

    def answer(self, target, prompt):
        if (
            not self.question
            or target != self.question["question_target"]
            or prompt != self.question["prompt"]
        ):
            raise ValueError("Inactive question")
        if target not in self._task.questions:
            return "There is no additional information available for this question."
        return self._task.answer(self.phase, target, prompt)

    def search(self, kind, query):
        if (self.phase and kind not in self.slots) or (not self.phase and kind):
            raise ValueError("Inactive selection slot")
        term, limit = query.get("query", ""), query.get("limit", 5)
        records = self._task.search(self.phase, term, kind, limit)
        key = kind or "discovery"
        return {
            "id": key,
            "kind": kind,
            "source": "catalog",
            "query": {
                "phase": self.phase,
                "episode_id": self._task.prefix,
                "selection_slot": kind,
                "query": term,
                "limit": limit,
            },
            "status": "ready",
            "selection_eligible": bool(kind),
            "benchmark_selection_slot": kind,
            "evidence_kind": kind,
            "results": [public_row(r) for r in records],
        }

    def inspect(self, identifier):
        return public_row(self._task.inspect(self.phase, identifier))

    def _browse(self):
        previous = self.tools
        self.tools = {}
        for slot in self.slots:
            tool = self.search(slot, {})
            rows = {r["id"]: r for r in tool["results"]}
            prior = previous.get(slot, previous.get("discovery", {}))
            for r in prior.get("results", []):
                if r["evidence_type"] != slot:
                    continue
                rows[r["id"]] = self.inspect(r["id"])
            tool["results"] = list(rows.values())
            self.tools[slot] = tool

    def _app(self):
        return deepcopy(
            {"tools": self.tools, "selections": self.selections, "promotions": self.promotions}
        )

    def render(self, agent):
        if not self.dirty:
            return
        spec = {
            "submitted_answers": deepcopy(self.answers),
            "app_evidence_receipts": [deepcopy(r) for r in self.applied.values()],
        }
        workspace, tools = agent.render(
            self.observation,
            self._app(),
            spec,
            self.search,
            self.revision,
            self._task.pair["domain"],
            deepcopy(self.interaction),
        )
        for key, tool in tools.items():
            if key not in self.tools or self.tools[key]["query"] != tool["query"]:
                raise ValueError("Unknown evidence source")
            for row in tool["results"]:
                if row != self.inspect(row["id"]) or (self.phase and row["evidence_type"] != key):
                    raise ValueError("Invalid evidence")
        self.workspace = deepcopy(workspace)
        self.tools = deepcopy(tools)
        if self.question:
            self.result["questions"].append(
                {
                    "phase": self.phase,
                    "target": self.question["question_target"],
                    "prompt": self.question["prompt"],
                }
            )
        self.interaction = {}
        self.dirty = False

    def session(self):
        schema = self.observation.get("submission_schema", {})
        scope = {
            "phase": self.phase,
            "submission_slots": schema.get("selections", []),
            "withdrawn_slots": schema.get("withdrawn_slots", []),
        }
        return {
            "panels_public_scope": scope,
            "workspace": deepcopy(self.workspace),
            "app_state": self._app(),
        }

    def _selection(self, item):
        slot, identifier = item["tool_id"], item["result_id"]
        if slot not in self.slots or identifier not in {
            r["id"] for r in self.tools[slot]["results"]
        }:
            raise ValueError("Select a reviewed record for the active slot")
        return slot, identifier

    def _writeback(self, items):
        chosen = dict(self._selection(i) for i in items)
        if not self.slots or len(items) != len(self.slots) or set(chosen) != set(self.slots):
            raise ValueError("One selection per active slot is required")
        if any(self.selections.get(k) != v for k, v in chosen.items()):
            raise ValueError("Pending choices differ")
        receipts = {}
        for slot, identifier in chosen.items():
            row = self.inspect(identifier)
            receipts[slot] = {
                "tool_id": slot,
                "result_id": identifier,
                "title": row["label"],
                "server_resolved": True,
                "task_revision": self.revision,
            }
        self.applied = receipts
        self.promotions.extend(receipts.values())
        self.selections = chosen

    def _advance(self):
        self.dirty = True
        self.revision += 1

    @property
    def ready(self):
        return (
            not self.dirty
            and self.result["status"] == "running"
            and not self.workspace.get("decision_request", {}).get("required")
            and (
                not self.phase
                or (
                    set(self.applied) == set(self.slots)
                    and self.selections == {key: r["result_id"] for key, r in self.applied.items()}
                )
            )
        )

    def confirm(self, current_lines):
        if not self.ready:
            raise ValueError("Apply the reviewed choices before confirmation")
        if self.phase:
            key = "provisional" if self.phase == 1 else "final"
            record = {
                "applied": {s: r["result_id"] for s, r in self.applied.items()},
                "submitted": dict(self.selections),
            }
            if self.phase == 2:
                record["current_lines"] = list(current_lines)
            self.result[key] = record
        if self.phase == 2:
            self.result["status"] = "completed"
        else:
            self.phase += 1
            self._browse()
        self._advance()

    def dispatch(self, revision, action, body):
        if self.dirty or revision != self.revision or self.result["status"] != "running":
            raise ValueError("Inactive page")
        if action == "state":
            return self.session()
        if action == "search_evidence":
            tool = self.search(body["kind"], body["query"])
            key = tool["id"]
            if self.phase:
                self.tools[key] = join_searches(self.tools[key], tool, initiated_by="user")
            else:
                self.tools[key] = tool
                self.result.setdefault("initial", {"controls": [], "lines": [], "actions": []})[
                    "actions"
                ].append({"phase": 0, "typed_effects": True})
            return {"tool": tool, "session": self.session()}
        if action == "inspect_evidence":
            return self.inspect(body["result_id"])
        decision = self.workspace["decision_request"]
        if action in {"select_evidence", "writeback"} and decision.get("required"):
            raise ValueError("Resolve the active decision first")
        if action == "select_evidence":
            slot, identifier = self._selection(body)
            self.selections[slot] = identifier
            return
        if action == "writeback":
            self._writeback(body["selections"])
            self.interaction = {
                "type": "app_receipt_promotion",
                "message": "Update the plan with the selected evidence.",
            }
        elif action == "provide_information" and self.question:
            target = self.question["question_target"]
            label = self.question["prompt"]
            value = self.answer(target, label)
            if body["answers"] != [{"field_id": target, "value": value}]:
                raise ValueError("Unexpected answer")
            self.answers.append({"field_id": target, "label": label, "value": value})
            self.interaction = {"type": "submitted_answers", "message": f"{label} {value}"}
            self.turns += 1
        elif action == "resolve" and decision.get("required"):
            options = decision.get("options", [])
            selected = next((o for o in options if o["id"] == body.get("option")), None)
            if selected is None:
                raise ValueError("Unknown decision")
            self.interaction = {"type": "decision", "message": "I choose " + selected["label"]}
            self.turns += 1
        elif action == "continue" and (decision.get("required") or decision.get("optional_fit")):
            message = (
                "Continue autonomously with assumptions."
                if decision.get("required")
                else "Skip the optional preference question and continue with the information already provided."
            )
            self.interaction = {"type": "assumptions", "message": message}
            self.turns += 1
        else:
            raise ValueError("Unavailable action")
        self._advance()
