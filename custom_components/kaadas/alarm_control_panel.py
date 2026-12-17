"""Local notification controls. These never transmit commands."""

import time

from homeassistant.components.alarm_control_panel import (
    AlarmControlPanelEntity,
    AlarmControlPanelEntityFeature,
    AlarmControlPanelState,
)
from homeassistant.core import callback
from homeassistant.helpers.event import async_call_later

from .entities import View, install
from .journal import iso


async def async_setup_entry(hass, entry, async_add_entities):
    install(entry, async_add_entities, lambda d: [("monitor", "本地异常监控")], Monitor)


class Monitor(View, AlarmControlPanelEntity):
    source = "warning"
    _attr_supported_features = AlarmControlPanelEntityFeature.ARM_AWAY
    _attr_code_arm_required = False

    _end = None
    _cancel = None

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.plan()

    @callback
    def remove_listener(self):
        if self._cancel:
            self._cancel()
        self._cancel = self._end = None
        super().remove_listener()

    @callback
    def changed(self):
        self.plan()
        super().changed()

    def plan(self):
        end = self.dev.book.get("until", 0)
        if self._end == end:
            return
        if self._cancel:
            self._cancel()
            self._cancel = None
        self._end = end
        delay = end - time.time()
        if delay > 0:

            @callback
            def expire(_):
                if self._end == end:
                    self._end = self._cancel = None
                    self.changed()

            self._cancel = async_call_later(self.hub.hass, delay, expire)

    @property
    def alarm_state(self):
        data = self.dev.book
        if not data.get("armed", True):
            return AlarmControlPanelState.DISARMED
        return (
            AlarmControlPanelState.TRIGGERED
            if data.get("until", 0) > time.time()
            else AlarmControlPanelState.ARMED_AWAY
        )

    @property
    def extra_state_attributes(self):
        last = self.dev.book.get("warning", {}).get("last", {})
        return {
            "last_alarm_type": last.get("kind"),
            "last_alarm_time": iso(last.get("time")),
            "last_alarm_received": iso(last.get("received")),
            "last_alarm_message": last.get("summary"),
            "alarm_count": self.dev.book.get("total", 0),
            "scope": "仅限 Home Assistant",
        }

    async def async_alarm_disarm(self, code=None):
        await self.hub.monitor(self.dev, False)

    async def async_alarm_arm_away(self, code=None):
        await self.hub.monitor(self.dev, True)
