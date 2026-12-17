<p align="center">
  <img src="custom_components/kaadas/brand/icon.png" width="104" alt="Kaadas smart lock">
</p>

# Kaadas smart locks for Home Assistant

[简体中文](README.md) · **English**

**V2.1.3** · [Download](https://github.com/chexiansheng/kaadas/archive/refs/heads/main.zip) · [Release notes (Chinese)](RELEASE_NOTES.md) · [Report an issue](https://github.com/chexiansheng/kaadas/issues)

See when someone unlocked a door, which method they used and, when a member matches, who opened it. Receive alerts about lock faults and configure member matching, notifications and snapshots separately for each lock.

This unofficial community integration polls the Kaadas cloud and requires internet access. It cannot remotely lock or unlock a door. Arming or disarming the local alarm panel affects only Home Assistant alerts.

## Devices and features

Check that the Wi-Fi lock appears in the Kaadas app under the account you plan to use. The integration creates entities based on the device list and data it receives. Shared accounts may have limited access.

| Feature | Available information and controls |
| --- | --- |
| Multiple locks | Select several devices on one account and configure names, members and alarms independently |
| Activity | Latest operation, last successful unlock method, time, source and daily counts |
| Household members | Match cloud nicknames, identify the inside handle and configure feedback and notifications per person |
| Device information | Battery level, low battery, connectivity, firmware, bolt and door contact reports when available |
| Visitors and doorbell | Visitor activity, button presses and snapshots when the corresponding records are available |
| Alerts | Latest message, title, category, time, suggested action and a local alarm panel |

Model recognition includes K70 Pro Max, P30 Pro Max, Q20, Q20 VP, Q20F, Q20F Pro and Q20F Pro V2. Not every model has been tested on hardware. Firmware, account permissions and available history affect which entities appear.

**Interpreting lock state** — The inferred state comes from the latest recognized operation. The reported snapshot comes from device data and may lag. Neither guarantees the current physical state of the lock.

## 🔧 Installation

> **Home Assistant 2026.11 introduced the built-in Marketplace, replacing HACS.**
> HACS cannot be installed on 2026.11 or later. Marketplace takes over existing HACS installations after the upgrade without requiring a reinstall.

### Method 1 — Marketplace (Home Assistant 2026.11 and later, recommended)

[![Open in Marketplace](https://raw.githubusercontent.com/chexiansheng/image/main/hacs.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=chexiansheng&repository=kaadas&category=integration)

1. Open **Settings > Marketplace** as an administrator. Acknowledge the community content notice on first use.
2. Select **⋮ > Add repository by URL** and enter `https://github.com/chexiansheng/kaadas`. If listed in the catalog, you can also search for `凯迪仕门锁`.
3. Select **Install**. Restart Home Assistant if prompted.
4. Open **Settings > Devices & services > Add integration** and select `凯迪仕门锁`.

### Method 2 — HACS (Home Assistant 2026.10 and earlier)

1. Open **HACS > Integrations > ⋮ > Custom repositories**.
2. Add `https://github.com/chexiansheng/kaadas` and choose **Integration**.
3. Search for `凯迪仕门锁` and install it.
4. Restart Home Assistant.
5. Open **Settings > Devices & services > Add integration** and select `凯迪仕门锁`.

### Method 3 — Manual installation (all versions)

1. Download the [main branch ZIP](https://github.com/chexiansheng/kaadas/archive/refs/heads/main.zip).
2. Extract the archive and copy the `kaadas` folder from `custom_components/` into your Home Assistant configuration directory under `custom_components/`.
3. Restart Home Assistant.
4. Open **Settings > Devices & services > Add integration** and search for `凯迪仕门锁`.

### Upgrades and rollback

Back up Home Assistant before upgrading. For manual upgrades, move the old component directory outside the configuration folder before copying the new one. Check that the manifest is at `/config/custom_components/kaadas/manifest.json`. Keep your existing integration entry and member table. Restart and verify the version and entities.

If the integration fails to load, save the error log, restore the component and configuration from your backup and restart. Keep the original integration entry while troubleshooting.

## Connect your locks

- Sign in with your account and complete the image challenge if requested. You can also supply an existing session you are authorized to use.
- Select your locks. The last five characters of the device identifier distinguish devices with the same name. Deselecting a lock removes it from the integration.
- Open **Configure** on the integration entry. Select a lock first if you have several. Switching accounts in the mobile app does not change the HA session. Reauthentication restores access for the same account.
- The account session is the default. Configure individual request headers only if you need overrides. Test before saving and check whether changes apply to one lock or the whole account.

### Member matching

Check the cloud nickname for the inside handle. The default is `编号106`. In the member table, enter the cloud nickname as the matching value and choose a separate HA display name. Prefer exact matches to avoid ambiguity.

For example, match `编号008` and display it as “Family member A”. Enable feedback for that member to use their entity in automations. Member feedback settings do not change the overall inferred lock state.

## Polling and alarms

| Setting | Default | Where to configure |
| --- | ---: | --- |
| Device information | 600 s | Device list refresh interval, shared across the account |
| Operations | 5 s | Refresh intervals and time zone |
| Visitors | 10 s | Refresh intervals and time zone, adjusted in automatic mode |
| Alerts | 5 s | Refresh intervals and time zone |
| Alarm duration | 60 s | Alerts, low battery and snapshots |
| Maximum alarm age | 600 s | Alerts, low battery and snapshots |

When armed, the panel triggers as soon as a qualifying new alert is read. Maximum age limits how old a record can be. Cloud updates and network delays affect response time. Initial setup and reload establish a baseline. Alerts observed while disarmed are recorded without replay on rearming.

Each lock deduplicates records by time and event ID, using content when the ID is missing. Different IDs in the same second can generate separate notifications. Each new alert restarts the countdown. Duplicate reads do not extend it. The latest warning includes the message and, when available, the suggested action in `advice`.

### HomeKit and automations

Include the local alarm panel in your existing HomeKit Bridge and arm it in Away mode in HA. The integration leaves the bridge configuration unchanged. Apple Home may notify you only once while the panel stays triggered. Check HA persistent notifications for individual alerts.

The Chinese interface displays 上锁 and 锁体异常 while automations still receive `lock` and `jam`. Paste the following into the YAML editor for a single HA automation to notify on lock faults across locks. This creates an additional notification if built-in warning notifications are already enabled.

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
      title: Lock fault
      message: "{{ trigger.event.data.text_content }}"
mode: queued
```

To target a single lock, add its actual `device_key` under `event_data`. If legacy events are enabled, avoid subscribing to multiple events for the same alert.

## Diagnostics and troubleshooting

Diagnostic and event entities are hidden by default and remain available for automations. Filter the HA entity list by integration and show hidden entities.

| Symptom | What to check |
| --- | --- |
| Latest warning has content but the alert event is unknown | Initial history does not trigger events. Check arming, processing result and maximum alarm age. |
| Shared account shows no alerts | Compare the app history with the warning check under the connection settings. Distinguish an empty result from an access denial. |
| No activity entry on each refresh | Check `last_success` on the device information read time sensor and `skip_reason` on the last skipped alert sensor. |
| A previous problem is still shown | The state retains the last incident. Check `current_issue` for an active fault and `last_issue_at` for its last occurrence. |
| Missing doorbell events or snapshots | Check device support, permissions, available records, visitor polling and snapshot settings. |

## Privacy and feedback

Protect HA configuration and backups. They may contain session credentials, member details and lock history. When reporting an issue, include the HA and integration versions, lock model, account role, steps to reproduce and redacted errors. Do not publish phone numbers, tokens, serial numbers, member nicknames, household photos or complete backups.

## Maintenance and acknowledgments

Maintained by **CH.e** at [chexiansheng/kaadas](https://github.com/chexiansheng/kaadas).

Thanks to @starxxxw on Hassbian for the idea, [MF-142/kaadas](https://github.com/MF-142/kaadas) for the early code base and the [Hassbian community tutorial](https://bbs.hassbian.com/thread-24121-1-1.html) for sharing the integration approach.

Copyright © 2026 CH.e. Third-party contributions and brand marks belong to their respective owners.
