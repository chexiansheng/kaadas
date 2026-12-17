# 凯迪仕门锁
# Copyright (C) 2026 CH.e <chhomenas@qq.com>

"""No raw payload, account, human labels, network name, URLs or serials."""

from .catalog import MODELS
from .links import mode, warning_details


async def async_get_config_entry_diagnostics(hass, entry):
    hub = getattr(entry, "runtime_data", None)
    if not hub or hub.stopped:
        return {
            "loaded": False,
            "locks": [],
            "selected_count": len(entry.options.get("selected", entry.data.get("selected", []))),
            "inventory_override": bool(
                entry.options.get("headers", {}).get("inventory", {}).get("token")
            ),
        }
    return {
        "locks": [
            {
                "profile": dev.profile.name
                if dev.profile and dev.profile.name in MODELS
                else "generic",
                "service_names": list(dev.profile.evidence) if dev.profile else [],
                "feature_fields": list(dev.profile.features) if dev.profile else [],
                "measurement_types": {k: type(v).__name__ for k, v in dev.values.items()},
                "feeds": sorted(dev.started),
                "warning_read": warning_details(dev)
                | {"authentication": mode(entry, "warning", dev.key)},
                "faults": dict(dev.errors),
                "observed_media": sorted(dev.files),
                "supported_ring": bool(dev.book.get("ring")),
            }
            for dev in hub.locks.values()
        ]
    }
