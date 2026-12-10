<p align="center">
  <img src="../assets/marketing/readme-header.png" alt="dev-disk-cleanup-pro: find the gigabytes your dev tools left behind. Audit first; nothing moves until you approve it." width="100%">
</p>

# Example: cleaning up a developer Mac

This walkthrough shows one full cleanup, from the first prompt to emptying the Trash. The machine, paths and sizes are a made-up example.

<p align="center">
  <img src="../assets/example-session.svg" alt="Example session in Claude Code" width="90%">
</p>

## 1. Ask

```text
> My disk is almost full. Clean up my dev machine, projects are in ~/Projects
```

The request is permission to audit, not to delete. Claude runs:

```bash
/usr/bin/python3 scripts/dev_disk_cleanup.py audit \
  --output-dir .dev-disk-cleanup-audit \
  --scan-root ~/Projects
```

## 2. The audit report

The audit writes `report.md` and `audit.json`. A shortened `report.md`:

```text
# Dev disk cleanup audit

No cleanup has been performed.

| ID                              | Category              | Risk        | Recoverable |
|---------------------------------|-----------------------|-------------|------------:|
| xcode:derived-orphan:OldApp-…   | Orphaned DerivedData  | regenerable |   18.40 GiB |
| xcode:devicesupport:16.4        | iOS DeviceSupport     | regenerable |    5.10 GiB |
| xcode:devicesupport:17.2        | iOS DeviceSupport     | regenerable |    4.60 GiB |
| js:node_modules:shop-web-3f2a   | Stale node_modules    | regenerable |    3.20 GiB |
| android:sysimg:android-33       | Android system image  | expensive   |    4.30 GiB |
| gradle:wrapper:7.6              | Gradle wrapper        | regenerable |    1.10 GiB |
| userdata:ai-tools:.claude       | User data (never swept) | userdata  |    0.40 GiB |
| userdata:models:ollama          | User data (never swept) | userdata  |    7.50 GiB |

Actionable candidate size: 36.70 GiB
Preserve/user-data size (never offered for mutation): 7.90 GiB
```

Each row in `audit.json` also has the evidence ("project folder no longer exists", "no connected device on 16.4") and the cost of getting it back.

## 3. The proposal

Claude groups the items by area, explains each one, and points out anything special:

- The **user data** rows (`~/.claude`, Ollama models) are listed so you know they're there, but they are never cleaned.
- The **expensive** Android image would need a large re-download.
- Approving a category such as "the Xcode items" covers exactly the items shown, nothing more.

## 4. Approve

```text
> Clean up everything except the Android images
```

Claude passes only those IDs:

```bash
/usr/bin/python3 scripts/dev_disk_cleanup.py apply \
  --audit-file .dev-disk-cleanup-audit/audit.json \
  --ids "xcode:derived-orphan:OldApp-…" "xcode:devicesupport:16.4" \
        "xcode:devicesupport:17.2" "js:node_modules:shop-web-3f2a" "gradle:wrapper:7.6" \
  --confirm I_APPROVED_THE_SELECTED_ITEMS \
  --output .dev-disk-cleanup-audit/cleanup-result.json
```

## 5. The result

`cleanup-result.json`, shortened:

```json
{
  "results": [
    {"id": "xcode:derived-orphan:OldApp-…", "result": "moved-to-trash"},
    {"id": "xcode:devicesupport:16.4",       "result": "moved-to-trash"},
    {"id": "xcode:devicesupport:17.2",       "result": "moved-to-trash"},
    {"id": "js:node_modules:shop-web-3f2a",  "result": "moved-to-trash"},
    {"id": "gradle:wrapper:7.6",             "result": "skipped",
     "reason": "blocking process(es): 812 java … GradleDaemon"}
  ]
}
```

The Gradle item was skipped because a Gradle daemon was running. The other four still went ahead. Claude reports the skip and suggests stopping the daemon (`./gradlew --stop`) and re-running only that ID.

## 6. Empty the Trash

Items in the Trash still take up space. Claude offers to empty it, and points out that this permanently deletes **everything** in the Trash, including things that were there before. It only does this after a separate yes.

```text
Free space on /:  41.2 GiB → 73.9 GiB
```

The space you get back can be less than the summed sizes. APFS shares blocks between clones and snapshots, and pnpm / yarn stores hardlink files, so `du` can overstate what's really freed.

## Protected folders

macOS won't let some folders, such as `~/Library/Logs`, be moved at all. When an approved item is one of those, the plugin moves what's inside it to the Trash and leaves the empty folder where it is. Before 1.0.1 this case crashed the whole batch; see [CHANGELOG.md](../CHANGELOG.md).
