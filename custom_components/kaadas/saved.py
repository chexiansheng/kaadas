# 凯迪仕门锁
# Copyright (C) 2026 CH.e <chhomenas@qq.com>

"""Local lock names and settings remain available during setup retries."""

from .const import DEFAULTS


def locks(entry):
    hub = getattr(entry, "runtime_data", None)
    loaded = hub.locks if hub and not hub.stopped else {}
    for key in entry.options.get("selected", entry.data.get("selected", [])):
        cfg = DEFAULTS | entry.options.get("per_lock", {}).get(key, {})
        name = cfg["alias"] or (loaded[key].name if key in loaded else getattr(entry, "title", "门锁"))
        yield key, name, cfg
