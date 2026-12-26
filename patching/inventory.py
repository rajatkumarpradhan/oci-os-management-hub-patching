"""Read a patching inventory and refuse anything it cannot trust."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


class InventoryError(ValueError):
    """Raised when the inventory cannot be read as a patching estate."""


@dataclass(frozen=True)
class Stage:
    rank: int
    name: str


@dataclass(frozen=True)
class Instance:
    name: str
    group: str
    stage: str
    last_checkin_days: float
    critical_updates: int
    reboot_pending_days: float
    os_family: str

    @property
    def needs_work(self) -> bool:
        return self.critical_updates > 0 or self.reboot_pending_days > 0


@dataclass(frozen=True)
class Inventory:
    generated_at: str
    environment: str
    stages: tuple[Stage, ...]
    instances: tuple[Instance, ...]

    def stage_rank(self, name: str) -> int | None:
        for stage in self.stages:
            if stage.name == name:
                return stage.rank
        return None

    @property
    def instance_count(self) -> int:
        return len(self.instances)


def _require(payload: dict, key: str, where: str):
    if key not in payload:
        raise InventoryError(f"{where} is missing {key}")
    return payload[key]


def _number(value, where: str, minimum: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise InventoryError(f"{where} is not a number") from exc
    if number < minimum:
        raise InventoryError(f"{where} is below {minimum}")
    return number


def load_inventory(path: str | Path) -> Inventory:
    with open(path, encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise InventoryError("the inventory must be a JSON object")
    generated = str(_require(payload, "generated_at", "the inventory"))
    environment = str(_require(payload, "environment", "the inventory"))
    raw_stages = _require(payload, "stages", "the inventory")
    if not isinstance(raw_stages, list) or not raw_stages:
        raise InventoryError("the inventory has no lifecycle stages")
    stages: list[Stage] = []
    ranks: set[int] = set()
    names: set[str] = set()
    for entry in raw_stages:
        if not isinstance(entry, dict):
            raise InventoryError("a lifecycle stage is not an object")
        rank = int(_require(entry, "rank", "a lifecycle stage"))
        name = str(_require(entry, "name", "a lifecycle stage")).strip()
        if not name:
            raise InventoryError("a lifecycle stage has no name")
        if rank in ranks:
            raise InventoryError(f"two lifecycle stages share rank {rank}")
        if name in names:
            raise InventoryError(f"lifecycle stage {name} appears twice")
        ranks.add(rank)
        names.add(name)
        stages.append(Stage(rank=rank, name=name))
    stages.sort(key=lambda stage: stage.rank)

    raw_instances = _require(payload, "instances", "the inventory")
    if not isinstance(raw_instances, list):
        raise InventoryError("instances must be a list")
    instances: list[Instance] = []
    seen: set[str] = set()
    for entry in raw_instances:
        if not isinstance(entry, dict):
            raise InventoryError("an instance is not an object")
        name = str(_require(entry, "name", "an instance")).strip()
        if not name:
            raise InventoryError("an instance has no name")
        if name in seen:
            raise InventoryError(f"instance {name} appears twice")
        seen.add(name)
        stage = str(_require(entry, "stage", f"instance {name}")).strip()
        if stage not in names:
            raise InventoryError(f"instance {name} sits in unknown stage {stage}")
        instances.append(
            Instance(
                name=name,
                group=str(entry.get("group", "default")),
                stage=stage,
                last_checkin_days=_number(entry.get("last_checkin_days", 0), f"instance {name} last_checkin_days"),
                critical_updates=int(entry.get("critical_updates", 0)),
                reboot_pending_days=_number(entry.get("reboot_pending_days", 0), f"instance {name} reboot_pending_days"),
                os_family=str(entry.get("os_family", "ORACLE_LINUX_9")),
            )
        )
    if not instances:
        raise InventoryError("the inventory has no instances")
    return Inventory(
        generated_at=generated,
        environment=environment,
        stages=tuple(stages),
        instances=tuple(instances),
    )
