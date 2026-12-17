# 凯迪仕门锁
# Copyright (C) 2026 CH.e <chhomenas@qq.com>

"""Reconcile observed capabilities with HA platforms at runtime."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .upgrade import OLD_CODES


def install(entry, add, enumerate_entities, factory):
    hub = entry.runtime_data
    registered = set()

    @callback
    def reconcile():
        batch = []
        for dev in hub.locks.values():
            for code, title in enumerate_entities(dev):
                if (dev.key, code) in registered:
                    continue
                registered.add((dev.key, code))
                batch.append(factory(hub, dev, code, title))
        if batch:
            add(batch)

    hub.watchers.append(reconcile)
    reconcile()


class View(Entity):
    _attr_should_poll = False
    _attr_has_entity_name = True
    source = None

    def __init__(self, hub, dev, code, title):
        self.hub = hub
        self.dev = dev
        self.code = code
        self._attr_name = title
        self.legacy = getattr(hub.entry, "data", {}).get("legacy_key") == dev.key
        if self.legacy and (code in OLD_CODES or code.startswith("member_")):
            self._attr_unique_id = hub.entry.entry_id + "_" + OLD_CODES.get(code, code)
            return
        self._attr_unique_id = f"{hub.entry.unique_id}_{dev.key}_{code}"

    @property
    def device_info(self):
        return {
            "identifiers": {
                (
                    DOMAIN,
                    self.hub.entry.entry_id
                    if self.legacy
                    else self.hub.entry.unique_id + "_" + self.dev.key,
                )
            },
            "name": self.dev.name,
            "manufacturer": "Kaadas",
            "model": self.dev.values.get("model"),
            "sw_version": self.dev.values.get("firmware"),
        }

    @property
    def available(self):
        return self.dev.available(self.source)

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.hub.watchers.append(self.changed)
        self.async_on_remove(self.remove_listener)

    @callback
    def remove_listener(self):
        if self.changed in self.hub.watchers:
            self.hub.watchers.remove(self.changed)

    @callback
    def changed(self):
        self.async_write_ha_state()


def readings(dev, labels):
    for code in dev.values:
        if code in labels:
            yield code, labels[code]
        elif code.startswith(("cell_", "sub_")):
            area, idx, feature = code.split("_")
            if feature in labels:
                yield code, ("电池" if area == "cell" else "附属电池") + f" {idx} " + labels[feature]
