# oci-os-management-hub-patching

Audits a patching estate and says how many maintenance windows the rollout needs.

An estate can look patched and still be wrong: an agent that stopped checking in nine days ago reports the patches it knew about then, a stage nobody ever moved instances into, one group split across two promotion stages, a reboot that has been pending since last week. This tool reads an inventory of managed instances and lifecycle stages, reports those, and sizes the rollout in batches and windows. It does not call the OS Management Hub API; the inventory is a JSON file.

## What it reports

```
$ python -m patching.cli samples/inventory.json --policy samples/policy.json --fail-on high
prod-linux: 11 instance(s) across 4 stage(s), inventory from 2026-12-26T22:00:00Z
rollout: 6 instance(s) need work, 2 batch(es), 3 batch(es) per window, 1 window(s) of 120 minutes at 8 minutes a reboot

SUBJECT            SEVERITY CODE   MESSAGE
------------------------------------------
app-03             high     PAT001 the agent has not checked in for 9 days, so its patch state is a guess
app-03             high     PAT002 1 critical update(s) unapplied for 9 days
web-05             high     PAT001 the agent has not checked in for 12.5 days, so its patch state is a guess
web-05             high     PAT002 3 critical update(s) unapplied for 12.5 days
app                medium   PAT007 the group spans stages [2, 3], so its instances see different package versions
app-03             medium   PAT003 a reboot has been pending for 3 days, so the kernel it booted is still the old one
db                 medium   PAT007 the group spans stages [2, 3], so its instances see different package versions
web                medium   PAT007 the group spans stages [1, 2, 3], so its instances see different package versions
web-05             medium   PAT003 a reboot has been pending for 4 days, so the kernel it booted is still the old one
retired            low      PAT004 stage rank 4 holds no instances

10 finding(s): 4 high, 5 medium, 1 low
```

Exit codes: `0` nothing at or above `--fail-on`, `2` something is, `1` the inventory could not be read.

## Rules

| Code | Severity | What it catches |
| --- | --- | --- |
| PAT001 | high | The agent has not checked in for longer than the policy allows, so the patch state is a guess |
| PAT002 | high | Critical updates unapplied for longer than the policy allows |
| PAT003 | medium | A reboot pending longer than the policy allows, so the old kernel is still running |
| PAT004 | low | A lifecycle stage with no instances, which is either dead or an untested gate |
| PAT005 | medium | One stage holds more than the policy share of the estate, so one bad patch lands everywhere |
| PAT007 | medium | A group split across stages, so its members run different package versions |

Thresholds live in `--policy`: `max_checkin_days`, `max_critical_age_days`, `max_reboot_pending_days`, `max_stage_share`, plus the rollout arithmetic (`max_batch`, `window_minutes`, `reboot_minutes`).

## The rollout arithmetic

Only instances that need work are counted: those with critical updates or a pending reboot. They are split into batches of `max_batch`, and a window holds as many batches as fit at `reboot_minutes` each:

```
batches          = ceil(instances / max_batch)
batches_per_window = max(1, window_minutes / (max_batch * reboot_minutes))
windows          = ceil(batches / batches_per_window)
```

It is arithmetic, not scheduling: it says how many windows the work takes, not which night. A rollout that needs four windows is a plan somebody has to agree to before the first reboot.

## The inventory

```json
{
  "generated_at": "2026-12-26T22:00:00Z",
  "environment": "prod-linux",
  "stages": [{"rank": 1, "name": "canary"}, {"rank": 2, "name": "wave-1"}],
  "instances": [
    {"name": "web-01", "group": "web", "stage": "canary", "last_checkin_days": 0.2, "critical_updates": 0, "reboot_pending_days": 0}
  ]
}
```

The reader refuses an instance in a stage that does not exist, duplicate ranks or names, a duplicate instance, a negative day count, or an estate with no stages or no instances.

## Terraform

`terraform/` creates the promotion path the audit assumes: a lifecycle environment with stages in order, and a managed instance group attached to a vendor software source.

```
cd terraform
terraform init -backend=false
terraform validate
terraform test
```

`terraform test` runs nine cases against a mocked provider: the three-stage environment, a single-stage path, and seven refusals (duplicate ranks, duplicate names, a rank of zero, six stages, an unknown architecture, an unsupported OS family, a software source that is not an OCID).

## Deployment status

**Not deployed.** No lifecycle environment and no managed instance group in `terraform/` has been applied to a tenancy. CI plans against a mocked provider only, so there are no credentials and no OCI account involved. The inventory in `samples/` describes a fictional estate.

## Limits

- The audit trusts the inventory. If the export is stale, the report is stale, and PAT001 exists because that is the failure mode worth catching first.
- `last_checkin_days` doubles as the age of the critical updates, because the inventory does not carry a per-update date. An export that does carry one would let PAT002 be exact instead of inferred.
- The rollout ignores canary gating: it counts batches, not the pause after the first one while somebody watches the graphs.
- Nothing here checks whether a package is actually installable, or whether a reboot would come back up. Those are the parts a maintenance window is for.
