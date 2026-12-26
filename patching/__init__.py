"""Audit an OS patching inventory and size the rollout.

The package reads an inventory of managed instances and their lifecycle
stages, applies the rules in :mod:`patching.rules` and works out how many
maintenance windows the rollout needs. It never calls the OS Management Hub
API: the inventory is a JSON file.
"""

from .inventory import Instance, Inventory, InventoryError, Stage, load_inventory
from .rules import Finding, Policy, Report, Rollout, lint

__all__ = [
    "Finding",
    "Instance",
    "Inventory",
    "InventoryError",
    "Policy",
    "Report",
    "Rollout",
    "Stage",
    "lint",
    "load_inventory",
]
