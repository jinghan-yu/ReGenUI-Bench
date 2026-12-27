from collections import defaultdict
from itertools import product
from math import isfinite
from statistics import mean

from .page import check_page, opening


def value(expr, chosen):
    if not isinstance(expr, dict):
        return expr
    if "ref" in expr:
        slot, field = expr["ref"].split(".", 1)
        return chosen[slot][field]
    op = expr["op"]
    if op == "sum":
        return sum(value(x, chosen) for x in expr["items"])
    if op == "contains":
        return value(expr["value"], chosen) in value(expr["container"], chosen)
    left, right = value(expr["left"], chosen), value(expr["right"], chosen)
    if op == "eq":
        return left == right
    if op == "lte":
        return left <= right
    if op == "gte":
        return left >= right
    raise ValueError("Unsupported predicate")


def operations(before, after):
    return {
        s: (
            "introduce"
            if s not in before
            else "remove"
            if s not in after
            else "retain"
            if before[s] == after[s]
            else "revise"
        )
        for s in sorted(set(before) | set(after))
    }


class Evaluator:
    def __init__(self, task):
        self.task = task
        self.records = {i: {r["id"]: r for r in task.catalog(i)} for i in (1, 2)}
        self.checks = {
            1: task.profile["constraints"] | task.profile["provisional"],
            2: task.profile["constraints"] | task.rule["constraints"],
        }
        self.best = max(self.utility(plan) for plan in self.feasible(2))

    def options(self, phase):
        slots = self.task.slots(phase)
        candidates = [[k for k, r in self.records[phase].items() if r["kind"] == s] for s in slots]
        for ids in product(*candidates):
            yield dict(zip(slots, ids, strict=True))

    def fields(self, phase, plan):
        if not isinstance(plan, dict) or set(plan) != set(self.task.slots(phase)):
            return None
        rows = self.records[phase]
        if any(
            not isinstance(i, str) or i not in rows or rows[i]["kind"] != s for s, i in plan.items()
        ):
            return None
        return {s: rows[i]["fields"] for s, i in plan.items()}

    def violations(self, phase, plan):
        fields = self.fields(phase, plan)
        if fields is None:
            return ["selection"]
        return [
            name for name, condition in self.checks[phase].items() if not value(condition, fields)
        ]

    def feasible(self, phase):
        return [p for p in self.options(phase) if not self.violations(phase, p)]

    def utility(self, plan):
        fields = self.fields(2, plan)
        if fields is None:
            return 0
        score = 0
        for criterion in self.task.profile["criteria"]:
            awards = [tier["points"] for tier in criterion["tiers"] if value(tier["when"], fields)]
            score += min(criterion["max_points"], max([0] + awards))
        return score

    def score(self, run):
        if run["task_id"] != self.task.id:
            raise ValueError("Mismatched task")
        a, b = run.get("provisional") or {}, run.get("final") or {}
        before, after = a.get("submitted"), b.get("submitted")
        bad1, bad2 = self.violations(1, before), self.violations(2, after)
        p1 = not bad1 and a.get("applied") == before
        success = run["status"] == "completed" and not bad2
        correct = (
            success
            and p1
            and b.get("applied") == after
            and operations(before, after) == self.task.rule["operations"]
        )
        utility = self.utility(after) if success else 0
        result = {
            "task_id": self.task.id,
            "prefix_id": self.task.prefix,
            "branch": self.task.rule["branch"],
            "P0": opening(self.task, run.get("initial")),
            "P1": int(p1),
            "P2": int(correct),
            "SR": int(success),
            "QGap": self.best - utility,
            "utility": utility,
            "page_check": check_page(self.task, after, b.get("current_lines"))
            if not bad2
            else None,
            "provisional_violations": bad1,
            "final_violations": bad2,
        }
        label = run.get("Ask")
        if label is not None and type(label) is not bool:
            raise ValueError("Ask must be a boolean label")
        result["Ask"] = int(label) if label is not None else None
        for k in ("SUI", "TT", "SL"):
            x = run.get(k)
            if x is not None and (type(x) not in (int, float) or not isfinite(x) or x < 0):
                raise ValueError("Invalid cost")
            result[k] = x
        return result


def summarize(rows):
    if not rows:
        raise ValueError("No episodes to score")
    pairs = defaultdict(dict)
    for row in rows:
        pair = pairs[row["prefix_id"]]
        if row["branch"] in pair:
            raise ValueError("Duplicate task")
        pair[row["branch"]] = row["SR"]
    joint = [int(all(pair.values())) for pair in pairs.values() if len(pair) == 2]

    def avg(seq, scale=1):
        return round(scale * mean(seq), 6) if seq else None

    out = {"episodes": len(rows), "complete_pairs": len(joint), "Pair_SR": avg(joint, 100)}
    for name in ("P0", "P1", "P2", "SR", "QGap", "SUI", "TT", "SL", "page_check"):
        sample = [r[name] for r in rows if r[name] is not None]
        out[name] = avg(sample, 100 if name in ("P0", "P1", "P2", "SR", "page_check") else 1)
        if len(sample) != len(rows):
            out[name + "_count"] = len(sample)
    labels = [r["Ask"] for r in rows if r["Ask"] is not None]
    if labels:
        out["Ask"] = avg(labels, 100)
        out["Ask_count"] = len(labels)
    out["QGap_success"] = avg([r["QGap"] for r in rows if r["SR"]])
    out["P2_given_P1"] = avg([r["P2"] for r in rows if r["P1"]], 100)
    return out
