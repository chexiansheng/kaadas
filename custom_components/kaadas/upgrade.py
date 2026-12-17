# 凯迪仕门锁
# Copyright (C) 2026 CH.e <chhomenas@qq.com>

"""Translate one V1 entry in place. Options are the most recent saved snapshot."""

from homeassistant.helpers import entity_registry as er

from .catalog import ident
from .cloud import UA

OLD_CODES = dict(
    unlock="lock_event",
    visitor="doorbell",
    battery="battery",
    wifi="wifi",
    opens="open_count",
    nickname="lock_name",
    administrator="admin",
    warning="alarm",
    inferred="overall",
    photo_visitor="doorbell_image",
    monitor="alarm_panel",
)


def convert(entry):
    cfg = {**entry.data, **entry.options}
    sn = str(cfg.get("wifi_sn") or entry.unique_id or "").strip()
    if not sn or not cfg.get("uid"):
        raise ValueError
    key = ident(sn)
    code = str(cfg.get("inside_code", 106)).strip()
    members = [
        dict(
            id=m["id"],
            name=m["name"],
            match=m["match_name"],
            partial=m.get("match_mode") == "contains",
            feedback=m.get("feedback", True),
            notify=m.get("notify", False),
        )
        for m in cfg.get("members", [])
    ]
    lock = dict(
        members=members,
        alias=cfg.get("display_name") or "",
        handle=cfg.get("inside_match_name", code if code.startswith("编号") else "编号" + code),
        handle_name=cfg.get("inside_name", "内门把手"),
        substring=cfg.get("inside_match_mode") == "contains",
        zone=cfg.get("event_timezone", "Asia/Shanghai"),
        alerts=cfg.get("alarm_notify", True),
        action=cfg.get("poll_interval_event", 5),
        warning=cfg.get("poll_interval_alarm", 5),
        visitor=cfg.get("poll_interval_doorbell", 10),
        compat=True,
        visits="always",
    )
    headers = {}
    for old, new in dict(event="action", info="inventory", alarm="warning", doorbell="visitor").items():
        mapping = dict(
            user_agent="User-Agent",
            phone_name="phoneName",
            token="token",
            req_source="reqSource",
            lang="lang",
        )
        headers[new] = {
            mapping[k]: v for k, v in cfg.get("headers", {}).get(old, {}).items() if k in mapping and v
        }
    headers["warning"]["ver"] = cfg.get("alarm_ver", "20231127")
    data = dict(
        uid=str(cfg["uid"]),
        token=cfg.get("token", ""),
        phone=cfg.get("phone_name") or "iPhone",
        agent=cfg.get("user_agent") or UA,
        selected=[key],
        legacy_key=key,
    )
    options = dict(
        per_lock={key: lock}, inventory=cfg.get("poll_interval_info", 14400), headers=headers
    )
    return data, options


def hide_existing(hass, entry):
    registry = er.async_get(hass)
    for row in er.async_entries_for_config_entry(registry, entry.entry_id):
        if row.platform != "kaadas" or row.hidden_by is not None:
            continue
        if (
            row.entity_category == "diagnostic"
            or row.entity_id.startswith("event.")
            or row.unique_id.endswith("_profile")
            or row.unique_id in {entry.entry_id + "_wifi", entry.entry_id + "_admin"}
        ):
            registry.async_update_entity(row.entity_id, hidden_by=er.RegistryEntryHider.INTEGRATION)


async def async_migrate_entry(hass, entry):
    if entry.version == 2:
        if getattr(entry, "minor_version", 1) < 2:
            hide_existing(hass, entry)
            hass.config_entries.async_update_entry(entry, minor_version=2)
        return True
    if entry.version != 1:
        return False
    try:
        data, options = convert(entry)
    except (TypeError, KeyError, ValueError, AttributeError):
        return False
    hide_existing(hass, entry)
    hass.config_entries.async_update_entry(
        entry,
        data=data,
        options=options,
        version=2,
        minor_version=2,
        unique_id=ident(data["uid"]) + "-" + entry.entry_id,
    )
    return True
