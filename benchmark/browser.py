import json
from collections import Counter
from importlib.resources import files

from playwright.sync_api import Error as BrowserError

from panels.agent import PANELS

from .episode import Episode
from .model import ProviderError
from .simulator import Simulator, target_of

SHELL = (
    '<!doctype html><html lang="en"><head><meta charset="utf-8">'
    '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
    "style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'\">"
    "<style>body{font:16px system-ui;margin:1.5rem auto;max-width:76rem;padding:0 1rem}"
    "footer>button{font:inherit;padding:.7rem 1.2rem}</style></head>"
    '<body><main id="page"></main><footer><button disabled></button></footer></body></html>'
)

LABELS = ("Acknowledge initial plan", "Confirm updated plan", "Confirm final plan")


class Workspace:
    def __init__(self, context, episode):
        self.episode = episode
        self.page = context.new_page()
        self.page.set_default_timeout(5000)
        self.page.expose_function("dispatchAction", self.dispatch)
        self.page.set_content(SHELL)
        for package, resource in (("panels", "workspace.js"), ("benchmark", "browser.js")):
            self.page.evaluate(files(package).joinpath(resource).read_text(encoding="utf-8"))
        self.failed = False

    def dispatch(self, revision, action, body):
        try:
            return self.episode.dispatch(revision, action, body)
        except (ValueError, KeyError, TypeError):
            self.failed = True
            raise ValueError("Action rejected") from None

    def show(self):
        page = self.episode.workspace["generated_presentation"]
        self.page.evaluate(
            "window.showWorkspace", {"html": page["html"], "revision": self.episode.revision}
        )

    def snapshot(self):
        data = self.page.evaluate(
            "window.snapshot",
            {"ready": self.episode.ready, "label": LABELS[self.episode.phase]},
        )
        if not any(c["generated_ui"] and c["enabled"] for c in data["controls"]):
            raise ValueError("No usable workspace controls")
        data["applied"] = {k: r["result_id"] for k, r in self.episode.applied.items()}
        return data

    def act(self, control, value):
        node = self.page.locator("button,input,summary").nth(control["index"])
        if control["role"] == "textbox":
            node.fill(value)
        else:
            node.click()
        self.page.wait_for_function(
            "() => !document.querySelector('panels-evidence-workspace').busy"
        )
        if self.failed:
            raise ValueError("Action rejected")
        return self.page.evaluate("window.confirmed")


def interact(context, episode, agent, simulator, max_actions_per_phase):
    ui = Workspace(context, episode)
    repeats = Counter()
    history = []
    phase_actions = 0
    while phase_actions < max_actions_per_phase:
        if episode.dirty:
            episode.render(agent)
            ui.show()
        view = ui.snapshot()
        if "initial" not in episode.result:
            episode.result["initial"] = {
                "lines": view["lines"],
                "controls": view["controls"],
                "actions": [],
            }
        tree = ui.page.locator("body").aria_snapshot()
        choice = simulator.choose(
            episode.observation, view, tree, history, max_actions_per_phase - phase_actions
        )
        phase_actions += 1
        if choice is None:
            return "stopped"
        target, value = choice
        if target.get("question_target"):
            value = episode.answer(target["question_target"], target["name"])
        action = {
            "action": "fill" if target["role"] == "textbox" else "click",
            "target": target_of(target),
        }
        state = [
            episode.phase,
            episode.selections,
            episode.applied,
            episode.answers,
            {k: [r["id"] for r in t["results"]] for k, t in episode.tools.items()},
            target["name"],
            target.get("tool_slot"),
            target.get("tool_result_id"),
            target.get("value"),
            value,
        ]
        key = json.dumps(state, sort_keys=True)
        repeats[key] += 1
        if repeats[key] >= 3:
            return "loop"
        if ui.act(target, value):
            episode.confirm(view["current_lines"])
            if episode.result["status"] == "completed":
                return "completed"
            history.clear()
            phase_actions = 0
            continue
        result = {"ok": True}
        if target.get("writeback_slots"):
            result["typed_operations"] = [
                {"action_type": "writeback", "ok": True, "selections": dict(episode.selections)}
            ]
        history.append(
            {
                "action": action,
                "result": result,
                "workspace": {
                    "revision": episode.revision,
                    "selections": {s: r["result_id"] for s, r in episode.applied.items()},
                    "workspace_ready": episode.ready,
                },
            }
        )
    return "action_limit"


def run_episode(browser, task, model, user_model, max_actions_per_phase=96):
    episode = Episode(task)
    agent = PANELS(model)
    simulator = Simulator(user_model, task)
    context = browser.new_context(locale=task.protocol["locale"], service_workers="block")
    try:
        context.route("**/*", lambda route: route.abort())
        status = interact(context, episode, agent, simulator, max_actions_per_phase)
    except ProviderError:
        status = "model_error"
    except BrowserError:
        status = "browser_error"
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        status = "invalid_action"
    finally:
        context.close()
    episode.result.setdefault("initial", {"lines": [], "controls": [], "actions": []})
    return dict(
        episode.result,
        status=status,
        SUI=episode.turns,
        TT=agent.tokens if agent.metered else None,
        SL=round(agent.seconds, 4),
    )
