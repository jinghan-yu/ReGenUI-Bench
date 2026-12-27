import argparse
import json
from getpass import getpass

from playwright.sync_api import Error, sync_playwright

from benchmark.browser import run_episode
from benchmark.model import Chat
from benchmark.tasks import load_tasks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--auth", action="store_true")
    parser.add_argument("--simulator-model", required=True)
    parser.add_argument("--simulator-endpoint")
    parser.add_argument("--simulator-auth", action="store_true")
    parser.add_argument("--browser", choices=("chromium", "chrome"), default="chromium")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--task")
    group.add_argument("--pair")
    group.add_argument("--all", action="store_true")
    args = parser.parse_args()
    tasks = [
        t for t in load_tasks().values() if args.all or t.id == args.task or t.prefix == args.pair
    ]
    if not tasks:
        parser.error("Unknown identifier")
    try:
        credential = getpass("Agent credential ") if args.auth else ""
        actor = Chat(args.endpoint, args.model, credential)
        user_credential = credential if not args.simulator_endpoint else ""
        if args.simulator_auth:
            user_credential = getpass("Simulator credential ")
        user = Chat(args.simulator_endpoint or args.endpoint, args.simulator_model, user_credential)
    except ValueError as exc:
        parser.error(str(exc))
    with sync_playwright() as automation:
        try:
            browser = automation.chromium.launch(
                channel=None if args.browser == "chromium" else args.browser
            )
        except Error:
            parser.error("Could not launch the selected browser")
        try:
            for task in tasks:
                print(
                    json.dumps(run_episode(browser, task, actor, user), ensure_ascii=False),
                    flush=True,
                )
        finally:
            browser.close()


if __name__ == "__main__":
    main()
