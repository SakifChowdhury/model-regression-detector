"""The commands that compare runs, and show the reports."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from .alerts import alert_text, log_alert
from .compare import Comparison, Level, compare_runs, find_baseline, history
from .llm import make_model
from .prompts import load_prompt
from .report import save_report
from .settings import Settings
from .store import Store

PORT = 8001


def judge_change(store: Store, baseline_id: int, run_id: int, settings: Settings) -> Comparison:
    """Compare, then print the alert, log it and save the report."""
    result = compare_runs(store, baseline_id, run_id, settings)
    text = alert_text(result)
    print(text)
    trend = history(store, result.candidate)
    report = save_report(result, trend, settings.runs / "reports")
    print(f"  report: {report}")
    log_alert(text, settings.runs / "alerts.log")
    return result


def _compare(args: argparse.Namespace, settings: Settings) -> int:
    with Store(settings.database) as store:
        baseline_id = args.baseline
        if baseline_id is None:
            prompt = load_prompt(settings.baseline_prompt, settings.prompts)
            model = make_model(settings.baseline_model, settings.timeout_s)
            candidate = store.run(args.run_id)
            baseline_id = find_baseline(store, candidate, prompt.content_hash, model.name).id
        result = judge_change(store, baseline_id, args.run_id, settings)
    return 1 if result.level is Level.CRITICAL else 0


def _serve(args: argparse.Namespace, settings: Settings) -> int:
    folder = settings.runs / "reports"
    folder.mkdir(parents=True, exist_ok=True)
    handler = partial(SimpleHTTPRequestHandler, directory=str(folder))
    with ThreadingHTTPServer(("127.0.0.1", PORT), handler) as server:
        print(f"Reports are at http://127.0.0.1:{PORT} (Ctrl+C stops)", flush=True)
        server.serve_forever()
    return 0


def add_commands(commands: argparse._SubParsersAction) -> None:
    cmd = commands.add_parser(
        "compare",
        help="compare a run with the baseline and write a report",
        description="Exit code: 0 ok or warning, 1 critical, 2 could not compare.",
    )
    cmd.add_argument("run_id", type=int, help="the new run")
    cmd.add_argument(
        "--baseline", type=int, help="compare with this run instead of the latest baseline run"
    )
    cmd.set_defaults(run=_compare)

    cmd = commands.add_parser("serve", help=f"show the saved reports on port {PORT}")
    cmd.set_defaults(run=_serve)
