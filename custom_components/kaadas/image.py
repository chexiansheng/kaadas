"""Images served through the HA image platform, never the www directory."""

import asyncio
from datetime import datetime, timezone

from homeassistant.components.image import ImageEntity
from homeassistant.core import callback

from .entities import View, install
from .media import fetch, jpeg


def specs(d):
    if d.cfg["pictures"]:
        for source, title in (("visitor", "访客抓拍"), ("warning", "预警抓拍")):
            if (
                d.book.get(source, {}).get("has_picture")
                or (source == "visitor" and getattr(d, "legacy", False))
            ) and (source != "visitor" or d.cfg["visits"] != "off"):
                yield "photo_" + source, title


async def async_setup_entry(hass, entry, async_add_entities):
    install(entry, async_add_entities, specs, Photo)


class Photo(View, ImageEntity):
    _attr_content_type = "image/jpeg"

    def __init__(self, hub, dev, code, title):
        ImageEntity.__init__(self, hub.hass)
        View.__init__(self, hub, dev, code, title)
        self.source = code[6:]
        self.lock = asyncio.Lock()
        self.snapshot = None
        self.body = None
        self.modified = datetime.now(timezone.utc)

    @property
    def available(self):
        return super().available and self.source in self.dev.files

    @property
    def image_last_updated(self):
        return self.modified

    @callback
    def changed(self):
        target = self.dev.files.get(self.source)
        if not self.available or self.snapshot != target:
            self.snapshot = target
            self.body = None
            self.modified = datetime.now(timezone.utc)
        self.async_write_ha_state()

    async def async_image(self):
        async with self.lock:
            original = self.dev.files.get(self.source)
            if not self.available or not original:
                return None
            if self.body and original == self.snapshot:
                return self.body
            try:
                raw = await fetch(original[1])
                output = await self.hass.async_add_executor_job(jpeg, raw, self.dev.cfg["rotation"])
            except Exception:
                return None
            if not self.available or self.dev.files.get(self.source) != original:
                return None
            self.snapshot, self.body = original, output
            return output
