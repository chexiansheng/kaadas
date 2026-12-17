<p align="center">
  <img src="custom_components/kaadas/brand/icon.png" width="104" alt="Kaadas smart lock">
</p>

<h1 align="center">Kaadas Smart Locks for Home Assistant</h1>

<p align="center">
  <a href="README.md">简体中文</a> · <strong>English</strong>
</p>

<p align="center">
  <a href="RELEASE_NOTES.md"><img src="https://img.shields.io/badge/Version-v2.1.3-2563eb?style=flat-square" alt="Version v2.1.3"></a>
  <img src="https://img.shields.io/badge/IoT_Class-Cloud_Polling-0891b2?style=flat-square" alt="Cloud Polling">
  <img src="https://img.shields.io/badge/Access-Read--Only-16a34a?style=flat-square" alt="Read-Only">
  <a href="https://github.com/chexiansheng/kaadas/issues"><img src="https://img.shields.io/badge/Support-GitHub_Issues-4b5563?style=flat-square" alt="GitHub Issues"></a>
</p>

<p align="center">
  <a href="https://github.com/chexiansheng/kaadas/archive/refs/heads/main.zip">Download ZIP</a> ·
  <a href="RELEASE_NOTES.md">Release notes (Chinese)</a> ·
  <a href="#-installation">Installation</a> ·
  <a href="#-getting-started">Getting started</a> ·
  <a href="#-automations">Automations</a> ·
  <a href="#-diagnostics--troubleshooting">Troubleshooting</a>
</p>

---

Bring Kaadas Wi-Fi smart locks into Home Assistant to see **who unlocked the door, when, and by which method**, distinguish **household arrivals from inside-handle exits**, receive **tamper/jam/door-ajar alerts** with **Apple Home (HomeKit)** support, and manage multiple locks, doorbell visitors, and snapshots independently.

> [!IMPORTANT]
> **Before you install**
> - This is an **unofficial community integration** that polls the Kaadas cloud API and requires internet access.
> - It is **strictly read-only**: it cannot remotely lock, unlock, or change settings on your lock.
> - Arming or disarming the **local alarm panel** only controls alerts inside Home Assistant and never sends commands to the lock hardware.

---

## ✨ Key Features

| Area | Highlights |
| --- | --- |
| **Multi-lock hub** | Connect multiple Wi-Fi locks under one account, each with its own alias, member rules, polling intervals, time zone, battery threshold, snapshot rotation, and alarm parameters |
| **Unlock & arrival tracking** | Track latest operations, last successful unlock method (palm/finger vein, face, fingerprint, PIN, card, Bluetooth, remote, etc.), timestamp, daily counts, and inside-handle exit detection |
| **Built-in sidebar member editor** | Admin-only **Kaadas Members** sidebar panel (`/kaadas-members`) to switch locks and bulk-edit cloud-nickname rules (exact or partial match), per-member feedback entities, and notifications |
| **Visitors, doorbell & snapshots** | Detect doorbell rings, visitor messages, loitering, and parcels; fetch visitor/alert thumbnails on demand through HA's native `image` platform (never exposed in `www/`) with 0°/90°/180°/270° rotation |
| **Smart alerts & HomeKit** | Classify 14 alert categories, extract actionable guidance (`advice`), deduplicate/extend continuous alarms, and expose a local `alarm_control_panel` ready for HomeKit Bridge |
| **Observation-driven entities** | Entities are created dynamically from observed cloud fields—including multi-channel batteries/charge cycles, Wi-Fi RSSI, door contact, deadbolt, and firmware/module versions |
| **Security & privacy first** | Passwords are RSA-encrypted once for sign-in and never persisted; duress/SOS records are silently suppressed; image fetches enforce public HTTPS with SSRF checks; diagnostics are strictly redacted |

---

## 🚪 Supported Devices & Lock State

### Prerequisites

Verify that your Wi-Fi lock appears in the official **Kaadas app** under the account you plan to use. The integration creates entities based on the device list and records returned for that account; **shared accounts** may have restricted access (especially for alerts).

### Model Recognition

Built-in model recognition covers 50+ models across major Kaadas families (including dual-camera, AI, and V2 variants):

- **Flagship & popular series**: `K70` / `K70 SE` / `K70 Dual` / `K70 Pro Max`, `P30` / `P30 Lite` / `P30 Pro` / `P30 Pro Max` (including dual-camera & AI variants), `Q20` / `Q20 VP` / `Q20F` / `Q20F Pro` / `Q20F Pro V2`
- **Additional recognized series**: `K20` family (Pro / Max / V / F / W), `Q2` / `Q3` / `Q5` / `Q7` / `Q9` series, `K9` / `V9` / `K30V` / `S110` / `P11ZF` / `K200` / `K7` / `K8`

> [!NOTE]
> Model recognition only hints at camera/doorbell capability and **does not mean every hardware model has been physically tested**. Unlisted Kaadas Wi-Fi locks can still work if their records are visible in the app. Actual entities depend on firmware, account role, and observed history.

### Interpreting the Two Lock State Entities

Inferred state and device-reported snapshots are intentionally kept separate:

| Entity | Source | Behavior & Caveats |
| --- | --- | --- |
| **Inferred lock state** | Latest recognized `unlock` / `lock` operation | Updates quickly (follows operation polling, default 5 s) and includes last unlock source and entry/exit direction; not a physical door contact |
| **Reported lock state (snapshot)** | Device inventory snapshot | Refreshes with device inventory (default 600 s) and may lag; becomes `unknown` if the device timestamp is stale (older than 2× inventory interval, minimum 120 s) |

> Neither entity guarantees the real-time physical state of the lock.

---

## 🔧 Installation

> [!NOTE]
> **Home Assistant 2026.11 introduced the built-in Marketplace, replacing HACS.**
> HACS cannot be installed on 2026.11 or later. Existing HACS installations are automatically taken over by Marketplace after upgrading—no reinstall needed.

### Method 1 — Marketplace (Home Assistant 2026.11+, recommended)

[![Open in Marketplace](https://raw.githubusercontent.com/chexiansheng/image/main/hacs.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=chexiansheng&repository=kaadas&category=integration)

1. Open **Settings > Marketplace** as an administrator and acknowledge the community content notice on first use.
2. Select **⋮ > Add repository by URL** and enter `https://github.com/chexiansheng/kaadas` (or search for `凯迪仕门锁`).
3. Click **Install** and restart Home Assistant if prompted.
4. Go to **Settings > Devices & services > Add integration**, then search for and select **凯迪仕门锁** (`Kaadas`).

### Method 2 — HACS (Home Assistant 2026.10 and earlier)

1. Open **HACS > Integrations > ⋮ > Custom repositories**.
2. Add `https://github.com/chexiansheng/kaadas` with category **Integration**.
3. Search for **凯迪仕门锁**, install it, and restart Home Assistant.
4. Go to **Settings > Devices & services > Add integration** and select **凯迪仕门锁**.

### Method 3 — Manual Installation (all versions)

1. Download and extract the [main branch ZIP](https://github.com/chexiansheng/kaadas/archive/refs/heads/main.zip).
2. Copy `custom_components/kaadas` into your Home Assistant config directory under `custom_components/`, ensuring `/config/custom_components/kaadas/manifest.json` exists.
3. Restart Home Assistant and add **凯迪仕门锁** under **Settings > Devices & services**.

<details>
<summary><strong>📦 Upgrades, V1 Migration & Rollback (click to expand)</strong></summary>

- **Upgrading**: Back up Home Assistant first. For manual upgrades, move the old `custom_components/kaadas` directory outside your config folder as a backup before copying the new one. Keep your existing integration entry and member rules, restart, and verify entities.
- **Automatic V1 migration**: Upgrading from V1 automatically migrates your entry to V2 while preserving single-lock entity unique IDs, member rules, and enabling legacy event compatibility (`compat`).
- **v2.1.3 note**: The primary states of the device-inventory read time sensor and last-skipped-alert sensor now store the last incident summary (`无异常记录` when healthy) to keep the HA logbook clean. If your templates read their primary state, switch to the `last_success` and `skip_reason` attributes (see [Release notes](RELEASE_NOTES.md)).
- **Rollback**: If the integration fails to load, save the error log, restore the backed-up folder and configuration, and restart. **Do not delete the original integration entry while troubleshooting.**

</details>

---

## 🚀 Getting Started

### 1. Sign-In Methods (Account Login / Packet Capture)

When adding the integration (or reauthenticating), choose either sign-in method:

#### Option A — Sign In with Your Account (Recommended, No Sniffing)

Best for most users—complete sign-in directly in Home Assistant:

1. Select **Sign in with your account** in the setup wizard.
2. Enter your Kaadas app **account/phone** and **password** (encrypted once with the server's RSA public key and never persisted).
3. **Optional settings**:
   - **Request an image challenge first**: Off by default; enable if direct sign-in fails and you want to go straight to the captcha flow.
   - **Prefix mainland mobile numbers with 86 for the challenge**: On by default; automatically prepends `86` for 11-digit mainland China numbers during captcha verification.
   - **Client version**: Defaults to `6.21.0.7`; usually no change is needed.
4. If the server requests verification, enter the characters from the **image challenge** (valid for 4 minutes; tick **Get another image** to refresh).

#### Option B — Packet Capture (Use an Existing Session)

If account login hits cloud risk-control limits or you prefer reusing an already-authorized session from your own device, capture the session parameters and choose **Use an existing session**:

1. Set up an HTTPS packet capture tool on your phone (e.g., Stream, Reqable, Charles, or mitmproxy with HTTPS decryption enabled), then open the official **Kaadas app** and refresh the lock list.
2. Filter traffic to `https://app.kaadas.com:34000` and locate the device list request:
   - `POST /app/user/findAllBindDevice` (you can also verify headers on sign-in or `record/operation/*` requests).
3. Extract the 4 parameters below, then select **Use an existing session** in Home Assistant and fill them in:

| Form Field | Where to Find It in Packet Capture | Notes / Example |
| --- | --- | --- |
| **User ID (`uid`)** | **Request Body (JSON)** of `findAllBindDevice`, or `data.uid` in sign-in response | e.g., `uid` in `{"uid": "YOUR_UID", "modelSearchType": 2}` |
| **Session token (`token`)** | **Request Headers** (`token`), or `data.token` in sign-in response | Required; active authorization token for your account |
| **Client name (`phoneName`)** | **Request Headers** (`phoneName`) | Defaults to `iPhone`; match your captured header |
| **User-Agent (`User-Agent`)** | **Request Headers** (`User-Agent`) | Defaults to `KaadasLock/6.21.0 (iPhone)`; match your captured header |

> [!TIP]
> - If a specific feed (such as `record/operation/alarm`) requires a separate `ver` header or token, you can configure per-feed overrides later under **Configure > Name and connection > Advanced request settings** (validated via a read-only probe before saving).
> - Only capture sessions for **accounts you are authorized to use**. Never expose `uid` or `token` in screenshots or GitHub issues.

### 2. Select Locks & Reauthentication

- **Select locks**: Choose one or more Wi-Fi locks on the account. Identical lock names are distinguished by the last 5 characters of their local identifier. Deselecting a lock during Reconfigure removes it from HA without affecting the lock itself.
- **Reauthentication**: Switching accounts in the mobile app does not alter the HA session. If the token expires, use HA's reauthentication prompt or **Sign in again** in Options (supporting both account login and existing session) to restore access for the **original account** while preserving your locks and member table.

### 3. Inside Handle & Member Matching

Open **Configure** on the integration entry (choose a lock first if you have several):

1. **Inside handle**: Open **Inside handle** and confirm the cloud nickname used for indoor handle exits (defaults to `编号106`; clear to disable). Matching records are marked as `exit` rather than household entry.
2. **Member table** (choose either interface):
   - **Sidebar table (recommended)**: Open **凯迪仕成员** in the HA sidebar (`/kaadas-members`, admin only) to switch locks and bulk-edit rules in a native table view.
   - **Per-member flow**: Go to **Configure > Member matches > Add, edit or remove individually**.

**Example rules:**

| HA Display Name | Cloud Nickname | Match Mode | Feedback Entity | Unlock Notification | Result |
| --- | --- | --- | :---: | :---: | --- |
| Dad | `编号001` | Exact | On | On | Creates a feedback binary sensor and sends a persistent notification on unlock |
| Mom | `编号002` | Exact | On | Off | Creates a feedback entity for automations without default notifications |
| Cleaner | `Cleaner` | Partial | Off | Off | Resolves the display name in “last unlock source” without creating a feedback entity |

> [!TIP]
> Prefer **exact matches** to prevent ambiguous partial overlaps (when multiple partial rules match one record, no member is assigned). Member feedback entities reset automatically when the lock locks again and do not alter the overall inferred lock state.

### 4. Connection Diagnostics & Advanced Headers

- Under **Name and connection > Connection status & checks**, inspect live health, account role (Admin / Non-admin), and failure counts for all four feeds (inventory, operations, visitors, alerts), and run **read-only probes** without triggering notifications.
- **Advanced request settings**: The account session is shared by default—**most users do not need overrides**. If a specific feed needs custom headers or a separate token, configure account-wide or per-lock overrides. Every change is probe-tested before saving; failed checks never overwrite working settings.

---

## 📊 Entities Overview

The integration provides five platforms: `sensor`, `binary_sensor`, `event`, `image`, and `alarm_control_panel`. Diagnostic and event entities are **hidden by default** in the HA entity registry while remaining usable in automations.

| Platform | Key Entities | Notes |
| --- | --- | --- |
| **Binary sensors**<br>`binary_sensor` | Inferred lock state, per-member feedback, low battery, online status, reported lock state / door contact / inside deadbolt / defense mode snapshots | Dynamically created when observed; also includes DND, PIR motion, watch mode, package detection, camera/face/palm-vein enabled, privacy mode, LED, charging, and admin role |
| **Sensors**<br>`sensor` | Latest operation, last unlock method/time/source, latest warning, warning title/category/time, daily counts (action/unlock/warning), battery | Dynamically created when observed: visitor log, daily visitors, last ring time, daily rings, last door-contact edge, total open count, multi-cell battery levels & charge cycles, volume, brightness, PIR stay time |
| **Alarm panel**<br>`alarm_control_panel` | Local anomaly monitor | HA-only local alert control (`armed_away`, `disarmed`, `triggered`); ready for HomeKit Bridge |
| **Images**<br>`image` | Visitor snapshot, warning snapshot | Created dynamically when snapshots are enabled and a valid thumbnail URL is observed |
| **Events (hidden)**<br>`event` | Lock operation, warning, visitor, doorbell ring | Visitor and ring event entities appear after the first corresponding record is observed |
| **Diagnostics (hidden)**<br>`sensor` | Sync health, inventory read time, alert received time/delay/result/skip reason, per-feed link statuses, discovered field count, firmware/module versions, Wi-Fi RSSI | Useful for auditing polling health, alert latency, skip reasons, and hardware capabilities |

---

## ⏱️ Polling, Alerts & HomeKit

### Default Settings

| Setting | Default | Range / Behavior | Location |
| --- | ---: | --- | --- |
| Device inventory interval | `600 s` | 1 – 86400 s (shared across all locks on the account) | Inventory interval / Polling and time zone |
| Operation interval | `5 s` | 1 – 86400 s (per lock) | Polling and time zone |
| Visitor interval | `10 s` | 1 – 86400 s; in `auto` mode, backs off to ≥ 90 s when no camera/doorbell hints or history exist | Polling and time zone |
| Alert interval | `5 s` | 1 – 86400 s (per lock) | Polling and time zone |
| Alarm duration | `60 s` | 1 – 86400 s (per lock) | Alerts, battery and photos |
| Maximum alarm age | `600 s` | 1 – 86400 s (per lock) | Alerts, battery and photos |
| Low battery threshold | `20 %` | 1 – 95 % (+5% hysteresis; persistent notification off by default) | Alerts, battery and photos |
| Snapshot rotation | `90°` | 0° / 90° / 180° / 270° (counterclockwise) | Alerts, battery and photos |
| Event time zone | `Asia/Shanghai` | Any valid IANA time zone | Polling and time zone |

### Alert Behavior

- **Silent baseline**: Initial setup and reloads build a deduplication baseline without firing historical alerts.
- **Arming & age window**: While armed, qualifying new alerts within the maximum alarm age trigger immediately. Alerts received while disarmed are logged without replaying when rearmed.
- **Deduplication & re-triggering**: Each lock deduplicates by timestamp and event ID (falling back to content when ID is absent). Distinct IDs within the same second can notify separately; new alerts reset the alarm countdown while repeated polls do not extend it.
- **Actionable advice**: Recognized remediation tips are separated into the `advice` attribute on the latest warning and warning title sensors.

### Apple Home (HomeKit)

1. Include the lock's **local alarm panel** (`alarm_control_panel`) in your existing HA **HomeKit Bridge** configuration (this integration never alters your bridge config).
2. Arm the panel in **Away** mode in Home Assistant.
3. While the panel remains triggered during consecutive alerts, Apple Home may only notify once—check HA persistent notifications for every individual alert.

---

## 🤖 Automations

### Event Bus Reference

Even when using the Chinese UI, automation events always emit stable English raw values:

| Event Type | `kind` Values | Key Payload Fields |
| --- | --- | --- |
| `menji_action` | `unlock`, `lock`, `contact_open`, `contact_closed`, `other` | `device_key`, `time`, `kind`, `method` (on unlock); adds `member_id`, `member_name`, `direction` when a feedback-enabled member matches |
| `menji_visitor` | `ring`, `message`, `guest`, `loiter`, `parcel`, `other` | `device_key`, `time`, `kind`, `event_key` |
| `menji_warning` | `tamper`, `jam`, `ajar`, `contact_error`, `denied`, `parcel`, `intrusion`, `loiter`, `battery`, `offline`, `mechanical`, `armed`, `reset`, `other` | `device_key`, `time`, `kind`, `title`, `text_content`, `advice`, `received_at` |

> [!TIP]
> To target a single lock in a multi-lock setup, add its actual `device_key` under `event_data`. When legacy compatibility (`compat`) is enabled, `kaadas_member_return`, `kaadas_alarm`, and `kaadas_abnormal_event` are also fired—avoid subscribing to both new and legacy events for the same alert.

### Example 1 — Lock Fault Notification

```yaml
alias: Lock fault notification
triggers:
  - trigger: event
    event_type: menji_warning
    event_data:
      kind: jam
actions:
  - action: persistent_notification.create
    data:
      title: "{{ trigger.event.data.title | default('Lock fault') }}"
      message: "{{ trigger.event.data.text_content }}"
mode: queued
```

### Example 2 — Member Arrival Automation

```yaml
alias: Welcome home automation
triggers:
  - trigger: event
    event_type: menji_action
    event_data:
      kind: unlock
      member_name: Dad
      direction: entry
actions:
  - action: persistent_notification.create
    data:
      title: Welcome home
      message: "{{ trigger.event.data.member_name }} unlocked the door ({{ trigger.event.data.method }})"
mode: queued
```

---

## 🔒 Security & Privacy

- **Credential hygiene**: Passwords are encrypted once with the server's RSA public key during sign-in and immediately cleared from memory. Verification challenge images expire after 4 minutes with `Cache-Control: no-store`.
- **Silent duress protection**: Records flagged as duress/SOS are silently suppressed—no plaintext summary is stored, no notification or event is emitted, and no snapshot is fetched.
- **Safe snapshot fetching**: Thumbnails are served exclusively through HA's authenticated `image` platform (never written to `www/`), restricted to public HTTPS (port 443) without redirects, DNS-validated against private/loopback ranges (SSRF protection), and fetched without Kaadas session tokens or cookies.
- **Redacted diagnostics**: Downloaded HA diagnostics contain only model profiles, field types, service names, and status summaries—never raw payloads, account credentials, serial numbers, Wi-Fi SSIDs, member names, or URLs.

> [!WARNING]
> Protect your Home Assistant configuration and backups, as they may contain session tokens, member rules, and lock history. Before opening a GitHub issue, redact phone numbers, tokens, serial numbers, member nicknames, household snapshots, and full backups.

---

## 🔍 Diagnostics & Troubleshooting

| Symptom | What to Check |
| --- | --- |
| **Latest warning has text, but the alert event is `unknown`** | Initial history populates the sensor without firing new events. Verify arming state, alert processing result, and maximum alarm age. |
| **Shared account shows no alerts** | Compare the Kaadas app alert history with **Name and connection > Connection status & checks** for the alert feed, distinguishing an empty list from a `403` access denial. |
| **No logbook entry on every refresh** | Since v2.1.3, healthy polls no longer spam the activity log. Inspect `last_success` on the inventory read time sensor and `skip_reason` on the last skipped alert sensor. |
| **Diagnostic sensor still displays a past issue** | The primary state retains the last incident for review. Check `current_issue` (`null` means healthy now) and `last_issue_at`. |
| **Missing doorbell events or snapshots** | Confirm lock hardware support, account permissions, observed records, visitor discovery mode (not `off`), and the snapshot toggle. |
| **Rotated or upside-down snapshots** | Adjust **Counterclockwise rotation** (`0° / 90° / 180° / 270°`, default `90°`) under **Alerts, battery and photos**. |

When filing an issue at [GitHub Issues](https://github.com/chexiansheng/kaadas/issues), please include your **Home Assistant version, integration version, lock model, account role, steps to reproduce, and redacted logs or diagnostics**.

---

## 🤝 Maintenance & Acknowledgments

- **Maintainer**: **CH.e**
- **Repository**: [chexiansheng/kaadas](https://github.com/chexiansheng/kaadas)

Thanks to **@starxxxw** on Hassbian for the initial idea, [MF-142/kaadas](https://github.com/MF-142/kaadas) for the early codebase, and the [Hassbian community tutorial](https://bbs.hassbian.com/thread-24121-1-1.html) for sharing the integration approach.

Copyright © 2026 CH.e. Third-party contributions and brand marks belong to their respective owners.
