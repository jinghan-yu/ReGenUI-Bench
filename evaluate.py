import argparse
import json
import sys
from collections import Counter

from benchmark.scoring import Evaluator, operations, summarize
from benchmark.tasks import decode, load_tasks


def audit(tasks):
    counts = Counter()
    prefixes = {}
    for task in tasks.values():
        history = [task.observe(phase) for phase in (0, 1)]
        if history != prefixes.setdefault(task.prefix, history):
            raise ValueError("Unmatched prefix")
        for phase in (0, 1, 2):
            for row in task.catalog(phase):
                if row not in task.search(phase, row["label"]):
                    raise ValueError("Unreachable evidence")
        verifier = Evaluator(task)
        first, final = verifier.feasible(1), verifier.feasible(2)
        if not first or not final:
            raise ValueError("Unsolvable task")
        counts.update(episodes=1, provisional=len(first), final=len(final), best=verifier.best)
        for before in first:
            paths = [p for p in final if operations(before, p) == task.rule["operations"]]
            if not paths or not verifier.violations(2, before):
                raise ValueError("Invalid revision")
            counts["transitions"] += len(paths)
    counts["pairs"] = len(prefixes)
    counts["mean_best"] = counts.pop("best") / len(tasks)
    return dict(counts)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--details", action="store_true")
    args = cli.parse_args()
    tasks = load_tasks()
    if args.check:
        print(json.dumps(audit(tasks)))
        return
    rows = []
    for index, line in enumerate(sys.stdin, 1):
        if not line.strip():
            continue
        try:
            run = decode(line)
            rows.append(Evaluator(tasks[run["task_id"]]).score(run))
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
            cli.error(f"Invalid episode on line {index}")
    try:
        result = summarize(rows)
    except ValueError as exc:
        cli.error(str(exc))
    if args.details:
        result["scores"] = rows
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
