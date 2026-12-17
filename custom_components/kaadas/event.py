# 凯迪仕门锁
# Copyright (C) 2026 CH.e <chhomenas@qq.com>

"""Events may appear after the first observed visitor or ring."""

from homeassistant.components.event import EventDeviceClass, EventEntity
from homeassistant.core import callback

from .entities import View, install
from .journal import EVENTS


def specs(d):
    yield "evt_action", "门锁操作"
    yield "evt_warning", "异常预警"
    if d.cfg["visits"] != "off":
        if d.book.get("visitor", {}).get("last"):
            yield "evt_visitor", "访客动态"
        if d.book.get("ring"):
            yield "evt_ring", "门铃"


async def async_setup_entry(hass, entry, async_add_entities):
    install(entry, async_add_entities, specs, Pulse)


class Pulse(View, EventEntity):
    _attr_entity_registry_visible_default = False

    def __init__(self, *args):
        super().__init__(*args)
        self._attr_translation_key = self.code
        self.kind = self.code[4:]
        self.source = "visitor" if self.kind == "ring" else self.kind
        self._attr_event_types = EVENTS[self.kind]
        if self.kind == "ring":
            self._attr_device_class = EventDeviceClass.DOORBELL
        self.seen = self.dev.version - len(self.dev.events)

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.changed()

    @callback
    def changed(self):
        for version, stream, payload in self.dev.events:
            if version <= self.seen:
                continue
            self.seen = version
            if self.kind == stream or (
                self.kind == "ring" and stream == "visitor" and payload["kind"] == "ring"
            ):
                self._trigger_event(payload["kind"], payload.copy())
                self.async_write_ha_state()
        self.async_write_ha_state()
