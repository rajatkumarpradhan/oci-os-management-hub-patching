"""Command line entry point: audit the patching estate."""

from __future__ import annotations

import argparse
import json
import sys

from .inventory import InventoryError, load_inventory
from .rules import SEVERITIES, Policy, lint

EXIT_CLEAN = 0
EXIT_INPUT_ERROR = 1
EXIT_FINDINGS = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="patching",
        description="Audit an OS patching inventory and size the rollout.",
    )
    parser.add_argument("inventory", help="JSON inventory of stages and instances")
    parser.add_argument("--policy", help="JSON policy that tunes the thresholds")
    parser.add_argument(
        "--fail-on",
        choices=SEVERITIES,
        help="exit 2 when a finding at or above this severity exists",
    )
    parser.add_argument("--json", action="store_true", help="print JSON instead of a table")
    return parser


def render(report) -> str:
    rollout = report.rollout
    lines = [
        f"{report.environment}: {report.instances} instance(s) across {report.stages} stage(s), "
        f"inventory from {report.generated_at}",
        f"rollout: {rollout.instances} instance(s) need work, {rollout.batches} batch(es), "
        f"{rollout.batches_per_window} batch(es) per window, {rollout.windows} window(s) of "
        f"{rollout.window_minutes} minutes at {rollout.reboot_minutes} minutes a reboot",
        "",
    ]
    header = f"{'SUBJECT':18} {'SEVERITY':8} {'CODE':6} MESSAGE"
    lines.append(header)
    lines.append("-" * len(header))
    for finding in report.findings:
        lines.append(f"{finding.subject:18} {finding.severity:8} {finding.code:6} {finding.message}")
    counts = report.counts
    lines.append("")
    if not report.findings:
        lines.append("no findings: every stage is used, every agent checked in and no reboot is waiting")
        return "\n".join(lines)
    lines.append(
        f"{len(report.findings)} finding(s): {counts['high']} high, {counts['medium']} medium, {counts['low']} low"
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        inventory = load_inventory(args.inventory)
        policy = Policy.from_file(args.policy)
        report = lint(inventory, policy)
    except (InventoryError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_INPUT_ERROR

    if args.json:
        print(json.dumps(report.as_dict(), indent=2))
    else:
        print(render(report))

    if args.fail_on and report.at_or_above(args.fail_on):
        return EXIT_FINDINGS
    return EXIT_CLEAN


if __name__ == "__main__":
    raise SystemExit(main())
