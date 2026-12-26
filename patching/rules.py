"""Rules for a patching estate, and the rollout arithmetic."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

from .inventory import Inventory, Instance

SEVERITIES = ("low", "medium", "high")
_RANK = {name: position for position, name in enumerate(SEVERITIES)}

RULES: dict[str, tuple[str, str]] = {
    "PAT001": ("instance has not checked in for days", "high"),
    "PAT002": ("critical updates are older than policy allows", "high"),
    "PAT003": ("a reboot has been pending too long", "medium"),
    "PAT004": ("lifecycle stage holds no instances", "low"),
    "PAT005": ("one stage holds too much of the estate", "medium"),
    "PAT007": ("group spans more than one stage", "medium"),
}


@dataclass(frozen=True)
class Policy:
    """What this team considers a patched estate."""

    max_checkin_days: float = 3.0
    max_critical_age_days: float = 7.0
    max_reboot_pending_days: float = 2.0
    max_stage_share: float = 0.5
    max_batch: int = 5
    window_minutes: int = 120
    reboot_minutes: int = 8

    @classmethod
    def from_file(cls, path: str | Path | None) -> "Policy":
        if not path:
            return cls()
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            raise ValueError("the policy must be a JSON object")
        policy = cls(
            max_checkin_days=float(payload.get("max_checkin_days", 3.0)),
            max_critical_age_days=float(payload.get("max_critical_age_days", 7.0)),
            max_reboot_pending_days=float(payload.get("max_reboot_pending_days", 2.0)),
            max_stage_share=float(payload.get("max_stage_share", 0.5)),
            max_batch=int(payload.get("max_batch", 5)),
            window_minutes=int(payload.get("window_minutes", 120)),
            reboot_minutes=int(payload.get("reboot_minutes", 8)),
        )
        if policy.max_batch < 1:
            raise ValueError("max_batch must be at least one")
        if policy.window_minutes < 15:
            raise ValueError("window_minutes must be at least 15")
        if policy.reboot_minutes < 1:
            raise ValueError("reboot_minutes must be at least one")
        if not 0 < policy.max_stage_share <= 1:
            raise ValueError("max_stage_share is a fraction above zero and at most one")
        return policy


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str
    subject: str
    message: str

    def as_row(self) -> dict:
        return {
            "code": self.code,
            "severity": self.severity,
            "subject": self.subject,
            "message": self.message,
        }


@dataclass(frozen=True)
class Rollout:
    """How many windows the estate needs, given the batch size and window."""

    instances: int
    batches: int
    batches_per_window: int
    windows: int
    window_minutes: int
    reboot_minutes: int

    def as_row(self) -> dict:
        return {
            "instances": self.instances,
            "batches": self.batches,
            "batches_per_window": self.batches_per_window,
            "windows": self.windows,
            "window_minutes": self.window_minutes,
            "reboot_minutes": self.reboot_minutes,
        }


@dataclass(frozen=True)
class Report:
    environment: str
    generated_at: str
    instances: int
    stages: int
    findings: tuple[Finding, ...]
    rollout: Rollout

    @property
    def counts(self) -> dict[str, int]:
        counts = {name: 0 for name in SEVERITIES}
        for finding in self.findings:
            counts[finding.severity] += 1
        return counts

    def at_or_above(self, severity: str) -> list[Finding]:
        floor = _RANK[severity]
        return [item for item in self.findings if _RANK[item.severity] >= floor]

    def as_dict(self) -> dict:
        return {
            "environment": self.environment,
            "generated_at": self.generated_at,
            "instances": self.instances,
            "stages": self.stages,
            "counts": self.counts,
            "rollout": self.rollout.as_row(),
            "findings": [finding.as_row() for finding in self.findings],
        }


def _finding(code: str, subject: str, message: str) -> Finding:
    return Finding(code=code, severity=RULES[code][1], subject=subject, message=message)


def plan_rollout(instances: int, policy: Policy) -> Rollout:
    """Batches of ``max_batch``, and how many windows those batches fill."""

    if instances < 0:
        raise ValueError("a rollout cannot cover a negative number of instances")
    if instances == 0:
        return Rollout(0, 0, 0, 0, policy.window_minutes, policy.reboot_minutes)
    batches = math.ceil(instances / policy.max_batch)
    batch_minutes = policy.max_batch * policy.reboot_minutes
    per_window = max(1, policy.window_minutes // batch_minutes)
    return Rollout(
        instances=instances,
        batches=batches,
        batches_per_window=per_window,
        windows=math.ceil(batches / per_window),
        window_minutes=policy.window_minutes,
        reboot_minutes=policy.reboot_minutes,
    )


def _check_instance(instance: Instance, policy: Policy) -> list[Finding]:
    findings: list[Finding] = []
    if instance.last_checkin_days > policy.max_checkin_days:
        findings.append(
            _finding(
                "PAT001",
                instance.name,
                f"the agent has not checked in for {instance.last_checkin_days:g} days, "
                f"so its patch state is a guess",
            )
        )
    if instance.critical_updates > 0 and instance.last_checkin_days > policy.max_critical_age_days:
        findings.append(
            _finding(
                "PAT002",
                instance.name,
                f"{instance.critical_updates} critical update(s) unapplied for "
                f"{instance.last_checkin_days:g} days",
            )
        )
    if instance.reboot_pending_days > policy.max_reboot_pending_days:
        findings.append(
            _finding(
                "PAT003",
                instance.name,
                f"a reboot has been pending for {instance.reboot_pending_days:g} days, "
                f"so the kernel it booted is still the old one",
            )
        )
    return findings


def lint(inventory: Inventory, policy: Policy | None = None) -> Report:
    policy = policy or Policy()
    findings: list[Finding] = []

    per_stage: dict[str, int] = {stage.name: 0 for stage in inventory.stages}
    for instance in inventory.instances:
        per_stage[instance.stage] = per_stage.get(instance.stage, 0) + 1
        findings.extend(_check_instance(instance, policy))

    for stage in inventory.stages:
        if per_stage.get(stage.name, 0) == 0:
            findings.append(
                _finding("PAT004", stage.name, f"stage rank {stage.rank} holds no instances")
            )
        share = per_stage.get(stage.name, 0) / inventory.instance_count
        if share > policy.max_stage_share:
            findings.append(
                _finding(
                    "PAT005",
                    stage.name,
                    f"{per_stage[stage.name]} of {inventory.instance_count} instances "
                    f"({share * 100:.0f}%) sit in one stage, so a bad patch lands on all of them",
                )
            )

    groups: dict[str, list[Instance]] = {}
    for instance in inventory.instances:
        groups.setdefault(instance.group, []).append(instance)
    for group, members in groups.items():
        ranks = {inventory.stage_rank(member.stage) for member in members}
        if len(ranks) > 1:
            findings.append(
                _finding(
                    "PAT007",
                    group,
                    f"the group spans stages {sorted(rank for rank in ranks if rank is not None)}, "
                    f"so its instances see different package versions",
                )
            )

    needing_work = [instance for instance in inventory.instances if instance.needs_work]
    findings.sort(key=lambda finding: (-_RANK[finding.severity], finding.subject, finding.code))
    return Report(
        environment=inventory.environment,
        generated_at=inventory.generated_at,
        instances=inventory.instance_count,
        stages=len(inventory.stages),
        findings=tuple(findings),
        rollout=plan_rollout(len(needing_work), policy),
    )
