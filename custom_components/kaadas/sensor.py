"""Reported measurements and summaries of distinct observations."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.helpers.entity import EntityCategory

from .entities import View, install, readings
from .journal import iso, label, warning_note, warning_parts
from .links import TITLES, details, status, warning_details

LABELS = {
    "model": "设备型号",
    "nickname": "门锁名称",
    "administrator": "管理员",
    "wifi": "无线网络",
    "battery": "电量",
    "opens": "设备开锁计数",
    "firmware": "锁体固件",
    "software": "软件版本",
    "radio": "无线模块版本",
    "camera": "相机版本",
    "aux_camera": "副摄像头版本",
    "front": "前面板版本",
    "rear": "后面板版本",
    "ble": "蓝牙版本",
    "screen": "屏幕版本",
    "face": "人脸模块版本",
    "palm": "静脉模块版本",
    "radar": "雷达版本",
    "rssi": "无线信号",
    "strength": "信号读数",
    "volume": "门锁音量",
    "linger": "徘徊判断时长",
    "sensitivity": "侦测灵敏度",
    "brightness": "屏幕亮度",
    "auto_delay": "自动上锁延时原值",
    "mode": "上锁模式",
    "power_mode": "功耗模式原值",
    "power": "电量",
    "cycles": "充电次数",
}
ALARM_DIAGNOSTICS = {
    "warning_received_at": "报警接收时间",
    "warning_delay": "报警延迟",
    "warning_result": "报警处理结果",
    "warning_skip": "最近未触发原因",
}
BASE = {
    **ALARM_DIAGNOSTICS,
    "warning_title": "预警标题",
    "action": "最近操作",
    "unlock": "上次成功开锁方式",
    "unlock_at": "上次开锁时间",
    "actor": "最近开锁来源",
    "warning": "最近预警",
    "warning_kind": "预警分类",
    "warning_at": "预警时间",
    "total": "本地累计预警",
    "day_action": "今日操作",
    "day_unlock": "今日开锁",
    "day_warning": "今日预警",
    "health": "同步状况",
    "inventory_at": "设备信息读取时间",
}
ALARM_LABELS = {
    "tamper": "防撬",
    "jam": "锁体异常",
    "ajar": "门未关好",
    "contact_error": "门磁异常",
    "denied": "验证异常",
    "parcel": "包裹",
    "intrusion": "入侵检测",
    "loiter": "逗留",
    "battery": "低电量",
    "offline": "离线",
    "mechanical": "机械钥匙",
    "armed": "布防异常",
    "reset": "重置",
    "other": "其他",
}


def specs(dev):
    yield from BASE.items()
    for feed, title in TITLES.items():
        yield "link_" + feed, title + ("状态" if feed == "auth" else "连接状态")
    yield "profile", "已发现设备字段数"
    yield from readings(dev, LABELS)
    if getattr(dev, "legacy", False):
        for key in ("administrator", "opens", "wifi", "battery", "nickname"):
            if key not in dev.values:
                yield key, LABELS[key]
    if dev.book.get("edge"):
        yield "edge", "最近门磁动作"
    if getattr(dev, "legacy", False) or (
        "visitor" in dev.started and dev.book.get("visitor", {}).get("last")
    ):
        yield "visitor", "访客记录"
        yield "day_visitor", "今日来访记录"
    if dev.book.get("ring") and dev.cfg["visits"] != "off":
        yield "ring_at", "最近按铃时间"
        yield "day_ring", "今日按铃"


async def async_setup_entry(hass, entry, async_add_entities):
    install(entry, async_add_entities, specs, Measurement)


class Measurement(View, SensorEntity):
    def __init__(self, *args):
        super().__init__(*args)
        key = self.code
        if key.startswith("day_"):
            self.source = {"unlock": "action", "ring": "visitor"}.get(key[4:], key[4:])
        elif key != "health":
            self.source = (
                "action"
                if key in ("action", "unlock", "actor", "unlock_at", "edge")
                else (
                    "warning"
                    if key.startswith("warning") or key == "total"
                    else "visitor"
                    if key in ("visitor", "ring_at")
                    else "inventory"
                )
            )
        if key == "battery" or key.endswith("_power"):
            self._attr_device_class = SensorDeviceClass.BATTERY
            self._attr_native_unit_of_measurement = "%"
            self._attr_state_class = SensorStateClass.MEASUREMENT
        elif key.endswith("_at") and key != "inventory_at":
            self._attr_device_class = SensorDeviceClass.TIMESTAMP
        elif key == "rssi":
            self._attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
            self._attr_native_unit_of_measurement = "dBm"
        elif key in ("volume", "sensitivity"):
            self._attr_native_unit_of_measurement = "%"
        elif key in ("linger", "warning_delay"):
            self._attr_native_unit_of_measurement = "s"
        if (
            key
            in (
                "health",
                "model",
                "inventory_at",
                "administrator",
                "wifi",
                "strength",
                "rssi",
                "power_mode",
                "auto_delay",
            )
            or key in ALARM_DIAGNOSTICS
            or key.startswith("link_")
            or key == "profile"
            or "版本" in self._attr_name
            or "固件" in self._attr_name
        ):
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
            self._attr_entity_registry_visible_default = False

    @property
    def available(self):
        return (
            True
            if self.code in ALARM_DIAGNOSTICS
            or self.code in ("health", "inventory_at")
            or self.code.startswith("link_")
            else super().available
        )

    @property
    def native_value(self):
        d = self.dev
        b = d.book
        k = self.code
        if k.startswith("link_"):
            return status(self.hub, d, k[5:])
        if k == "profile":
            return len(d.values)
        if k == "health":
            if d.blocked:
                return "需要重新授权"
            if not d.sn:
                return "未找到绑定设备"
            return "部分异常" if d.errors else "正常"
        if k.startswith("day_"):
            return b["counts"][k[4:]]
        if k == "edge":
            return {"contact_open": "开门", "contact_closed": "关门"}.get(b.get("edge", {}).get("kind"))
        if k == "total":
            return b.get("total", 0)
        if k in ("inventory_at", "warning_skip"):
            issue = b.get("inventory_issue" if k == "inventory_at" else "warning_issue")
            if not issue:
                return "无异常记录"
            stamp = datetime.fromtimestamp(issue["time"], ZoneInfo(d.cfg["zone"])).strftime(
                "%Y-%m-%d %H:%M:%S"
            )
            return f"上次异常 · {issue['reason']} · {stamp}"
        if k.endswith("_at"):
            t = {
                "unlock_at": b.get("unlock", {}).get("time"),
                "ring_at": b.get("ring"),
                "warning_received_at": b.get("warning", {}).get("last", {}).get("received"),
                "warning_at": b.get("warning", {}).get("last", {}).get("time"),
            }[k]
            return datetime.fromtimestamp(t, timezone.utc) if t else None
        if k.startswith("warning_"):
            ledger = b.get("warning", {})
            last = ledger.get("last", {})
            if k == "warning_title":
                return last.get("title") or (
                    warning_parts(last["summary"])[0] if last.get("summary") else None
                )
            if k == "warning_delay":
                if last.get("received") and last.get("time"):
                    return max(0, round(last["received"] - last["time"], 1))
                return None
            if k == "warning_result":
                if d.blocked or not d.sn or "warning" in d.errors or "inventory" in d.errors:
                    return "读取失败"
                return ledger.get("decision", {}).get("result", "等待预警" if not last else "仅记录")
        if k == "unlock":
            return b.get("unlock", {}).get("method")
        if k == "actor":
            return label(b["unlock"]["member"], d.cfg) if "unlock" in b else None
        if k == "warning" and not b.get("warning", {}).get("last") and d.warning_scan:
            return warning_note(d.warning_scan)
        if k == "warning_kind":
            return ALARM_LABELS.get(b.get("warning", {}).get("last", {}).get("kind"))
        if k in ("visitor", "warning", "action"):
            return b.get(k, {}).get("last", {}).get("summary")
        return d.values.get(k)

    @property
    def extra_state_attributes(self):
        d = self.dev
        if self.code in ("inventory_at", "warning_skip"):
            inventory = self.code == "inventory_at"
            issue = d.book.get("inventory_issue" if inventory else "warning_issue", {})
            attrs = {"current_issue": issue.get("active"), "last_issue_at": iso(issue.get("time"))}
            if inventory:
                attrs["last_success"] = iso(d.ok.get("inventory"))
            else:
                attrs["skip_reason"] = d.book.get("warning", {}).get("skip") or "无"
            return attrs
        if self.code == "warning_title":
            last = d.book.get("warning", {}).get("last", {})
            return {"advice": last.get("advice", warning_parts(last.get("summary", ""))[1])}
        if self.code == "warning_result":
            decision = d.book.get("warning", {}).get("decision", {})
            return {
                "event_key": decision.get("key"),
                "time": iso(decision.get("time")),
                "reason": decision.get("reason"),
            }
        if self.code.startswith("link_"):
            return details(self.hub, d, self.code[5:])
        if self.code == "profile":
            p = d.profile
            return {
                "型号": p.name if p else None,
                "电池通道数": sum(k.endswith("_power") for k in d.values),
                "已观察按铃": bool(d.book.get("ring")),
                "已观察访客抓拍": bool(d.book.get("visitor", {}).get("has_picture")),
                "服务分组": list(p.evidence) if p else [],
                "能力字段": list(p.features) if p else [],
                "设备字段": sorted(d.values),
            }
        if self.code == "health":
            return {
                "failures": dict(d.errors),
                "last_success": {k: iso(v) for k, v in d.ok.items()},
                "capabilities": sorted(d.values),
                "visitor_interval": d.interval("visitor") if d.cfg["visits"] != "off" else None,
            }
        if self.code == "edge":
            return {"time": iso(d.book.get("edge", {}).get("time")), "basis": "历史事件"}
        if self.code.startswith("day_"):
            return {
                "observed_since": iso(d.book.get("since")),
                "gaps": list(d.book["gaps"]),
                "scope": "本地观察值",
            }
        if self.code in ("visitor", "warning", "action", "unlock"):
            item = d.book.get(self.code, {})
            if self.code != "unlock":
                item = item.get("last", {})
            return {
                **(
                    warning_details(d)
                    | {
                        "time_field": item.get("time_field"),
                        "advice": item.get("advice", warning_parts(item.get("summary", ""))[1]),
                    }
                    if self.code == "warning"
                    else {}
                ),
                "event_key": item.get("key"),
                "time": iso(item.get("time")),
                "category": item.get("kind"),
                "code": item.get("code"),
            }
        return {}
