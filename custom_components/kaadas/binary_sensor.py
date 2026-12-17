"""Local inference and device snapshots intentionally have distinct identities."""

import time

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity

from .entities import View, install, readings
from .journal import iso, label

LABELS = {
    "dnd": "勿扰模式",
    "motion": "徘徊检测",
    "watch": "看家模式",
    "packages": "包裹检测",
    "lens": "相机启用",
    "face_enabled": "人脸识别启用",
    "palm_enabled": "掌静脉启用",
    "admin_role": "当前用户为管理员",
    "led": "灯光启用",
    "privacy": "隐私模式",
    "reported": "设备上报锁态（快照）",
    "inside": "门内反锁（快照）",
    "defense": "设备布防（快照）",
    "contact": "门磁开合（快照）",
    "online": "设备在线上报",
    "low": "低电量",
    "charging": "充电中",
}


def specs(dev):
    yield "inferred", "门锁总体状态（记录推断）"
    for m in dev.cfg["members"]:
        if m["feedback"]:
            yield "member_" + m["id"], m["name"] + " 开门反馈"
    yield from readings(dev, LABELS)


async def async_setup_entry(hass, entry, async_add_entities):
    install(entry, async_add_entities, specs, Flag)


class Flag(View, BinarySensorEntity):
    def __init__(self, *args):
        super().__init__(*args)
        self.source = (
            "action" if self.code == "inferred" or self.code.startswith("member_") else "inventory"
        )
        self._attr_device_class = {
            "inferred": BinarySensorDeviceClass.LOCK,
            "reported": BinarySensorDeviceClass.LOCK,
            "contact": BinarySensorDeviceClass.DOOR,
            "low": BinarySensorDeviceClass.BATTERY,
            "online": BinarySensorDeviceClass.CONNECTIVITY,
        }.get(self.code)

    @property
    def is_on(self):
        d = self.dev
        if self.code == "inferred":
            return d.book.get("inferred")
        if self.code.startswith("member_"):
            return self.code[7:] in d.book.get("active", {})
        if self.code in ("reported", "inside", "defense", "contact", "online"):
            stamp = d.status.get(self.code)
            if stamp and not -60 <= time.time() - stamp <= max(
                120, self.hub.entry.options.get("inventory", 600) * 2
            ):
                return None
        return d.values.get(self.code)

    @property
    def extra_state_attributes(self):
        d = self.dev
        if self.code == "inferred":
            last = d.book.get("unlock", {})
            who = last.get("member")
            return {
                "last_unlock_time": iso(last.get("time")),
                "last_unlock_source": label(who, d.cfg) if last else None,
                "last_unlock_direction": "exit" if who == "handle" else "entry" if who else "unknown",
                "last_action": iso(d.book.get("motion_at")),
                "basis": "操作记录推断，非门磁",
            }
        if self.code.startswith("member_"):
            return {"last_active": iso(d.book.get("active", {}).get(self.code[7:]))}
        return {
            "snapshot_read_at": iso(d.ok.get("inventory")),
            "device_time": iso(d.status.get(self.code)),
        }
