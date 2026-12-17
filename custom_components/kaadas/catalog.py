# 凯迪仕门锁
# Copyright (C) 2026 CH.e <chhomenas@qq.com>

"""Model hints only guide discovery. Readings always require observations."""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from hashlib import sha256


def ident(value):
    return sha256(str(value).encode()).hexdigest()[:24]


def compact(value):
    return re.sub(r"[^A-Z0-9\u4e00-\u9fff]", "", unicodedata.normalize("NFKC", str(value)).upper())


# Families with no known suffix deliberately keep the base name.
MODELS = (
    "Q20",
    "Q20 VP",
    "Q20F",
    "Q20F Pro",
    "Q20F Pro V2",
    "Q20F Pro 双摄",
    "K70",
    "K70 Pro Max",
    "K70 双摄",
    "K70 SE",
    "P30",
    "P30 Pro",
    "P30 Lite",
    "P30 Pro Max",
    "P30 Pro Max 双摄",
    "P30 Pro Max AI",
    "P30 Pro Max 双摄 AI",
    "P11ZF Pro 双摄",
    "K20",
    "K20 Pro",
    "K20-V",
    "K20-V V2",
    "Q2 FV",
    "Q2 FVP",
    "Q2 FVP V2",
    "Q3 FVP",
    "Q5 Pro",
    "Q7-F",
    "Q7-W",
    "Q9 VP",
    "Q9 FVP",
    "Q9 Plus",
    "V9",
    "V9-W",
    "K9",
    "K9-W",
    "K9-V",
    "K9-F",
    "K20-F",
    "K20-W",
    "K20 Max",
    "K20 Pro Max",
    "K30V",
    "S110",
    "S110-V",
    "Q2 FV V2",
    "Q9 Plus V2",
    "Q7 FVP",
    "K200",
    "K7",
    "K8",
)
VIDEO = {
    "Q20 VP",
    "Q20F Pro",
    "Q20F Pro V2",
    "K70",
    "K70 SE",
    "K70 Pro Max",
    "K9-V",
    "S110-V",
    "K30V",
    "K20 Pro Max",
    "Q7 FVP",
    "Q2 FVP",
    "Q2 FVP V2",
    "P30 Pro Max",
    "P30 Pro Max AI",
    "K20-V",
    "K20-V V2",
    "Q3 FVP",
    "Q9 VP",
    "Q9 FVP",
}
INDEX = {compact(m): m for m in MODELS}


def text(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = str(value)
    if isinstance(value, str) and value.strip().lower() not in ("", "-", "null", "none", "undefined"):
        return value.strip()[:180]


def first(obj, *keys):
    for k in keys:
        if k in obj and obj[k] is not None and obj[k] != "":
            return obj[k]


def model(row):
    candidates = []
    for key in (
        "productModelName",
        "saleModel",
        "productModelFromProducts",
        "productModelFromProductsSimple",
        "productModel",
        "device_model",
    ):
        raw = text(row.get(key))
        if not raw:
            continue
        normalized = compact(raw).replace("凯迪仕", "").replace("KAADAS", "")
        normalized = normalized.replace("双摄像头", "双摄").replace("双镜头", "双摄")
        normalized = normalized.replace("AI版", "AI").replace("双摄版", "双摄")
        normalized = normalized.replace("AI双摄", "双摄AI").replace("二代", "V2")
        for pattern, name in INDEX.items():
            if re.search(r"(?<![A-Z0-9])" + pattern + r"(?![A-Z0-9])", normalized):
                candidates.append((2, len(pattern), name))
        match = re.search(r"(?<![A-Z0-9])(Q20|K70|P30|K20)(?!\d)", normalized)
        if match:
            candidates.append((1, 0, match[1] + " 系列"))
        candidates.append((0, 0, raw))
    return max(candidates)[2] if candidates else "未识别型号"


def number(value, low, high):
    if isinstance(value, bool):
        return None
    try:
        x = float(str(value).strip().removesuffix("%"))
        if math.isfinite(x) and low <= x <= high:
            return int(x) if x.is_integer() else x
    except (ValueError, TypeError, OverflowError):
        pass


def toggle(value):
    if isinstance(value, (str, bool, int)):
        return {"true": True, "false": False, "1": True, "0": False, "on": True, "off": False}.get(
            str(value).lower()
        )


def keyname(s):
    return str(s).replace("_", "").casefold()


def normalize(d):
    return {keyname(k): v for k, v in d.items()} if isinstance(d, dict) else {}


@dataclass(frozen=True)
class Profile:
    name: str
    video: bool
    readings: dict
    features: tuple
    evidence: tuple


def inspect_device(row):
    """Project only whitelisted values. Never serialize device payloads."""
    name = model(row)
    root = normalize(row)
    raw_props = root.get("properties")
    if isinstance(raw_props, str) and len(raw_props) < 100000:
        import json

        try:
            raw_props = json.loads(raw_props)
        except (ValueError, RecursionError):
            raw_props = None
    props = normalize(raw_props)
    visible = {}
    evidence = []
    for container in (root, props):
        for service in (
            "lockService",
            "batteryService",
            "audioVideoService",
            "triggerSensorService",
            "aiDetectionService",
            "lockScreenService",
            "lockBiometricsService",
        ):
            values = normalize(container.get(service.lower()))
            if values:
                evidence.append(service)
                visible.update(values)

    def read(k):
        n = keyname(k)
        val = visible.get(n, props.get(n, root.get(n)))
        if isinstance(val, dict):
            return val.get("value")
        return val

    result = {"model": name}

    def add(k, v):
        if v is not None:
            result[k] = v

    for k, keys in {
        "nickname": ("lockNickname", "lockNickName", "lockName"),
        "administrator": ("adminName",),
        "wifi": ("wifiName", "p_wifi_ssid"),
        "firmware": ("lockFirmwareVersion", "p_firmware_version"),
        "software": ("lockSoftwareVersion", "p_software_version"),
        "radio": ("wifiVersion", "p_wifi_version"),
        "camera": ("camera_version", "p_camera_version"),
        "aux_camera": ("p_auxiliary_camera_version",),
        "front": ("frontPanelVersion", "p_front_panel_version"),
        "rear": ("backPanelVersion", "p_back_panel_version"),
        "ble": ("bleVersion", "p_ble_version"),
        "screen": ("screen_version", "p_screen_version"),
        "face": ("faceVersion", "p_face_version"),
        "palm": ("pvnVer", "p_vein_version"),
        "radar": ("radarVer",),
    }.items():
        add(k, next((s for x in keys if (s := text(read(x)))), None))
    for k, path, lo, hi in (
        ("battery", "power", 0, 100),
        ("opens", "openCount", 0, 10**12),
        ("rssi", "p_wifi_rssi", -125, -1),
        ("strength", "wifiStrength", 0, 100),
        ("volume", "p_lock_volume", 0, 100),
        ("linger", "p_pir_stay_time", 0, 86400),
        ("sensitivity", "p_pir_sensitivity", 0, 100),
        ("brightness", "p_brightness", 0, 100),
        ("auto_delay", "p_auto_relock_time", 0, 86400),
    ):
        add(k, number(read(path), lo, hi))
    for k, path in {
        "dnd": "p_dnd_enabled",
        "motion": "p_pir_enabled",
        "watch": "p_watch_enabled",
        "packages": "p_package_detection_enabled",
        "lens": "p_camera_enabled",
        "face_enabled": "p_face_detection_enabled",
        "palm_enabled": "p_pvn_enabled",
        "admin_role": "isAdmin",
        "led": "p_led_enabled",
        "privacy": "p_privacy_enabled",
    }.items():
        add(k, toggle(read(path)))
    # Some device descriptions use the misspelled key.
    if "face_enabled" not in result:
        add("face_enabled", toggle(read("p_face_detection_enabeld")))
    if "rssi" not in result:
        add("rssi", number(read("RSSI"), -125, -1))
    if "rssi" not in result:
        add("rssi", number(read("wifiStrength"), -125, -1))
    add("mode", {"0": "自动", "1": "手动"}.get(str(read("p_model_am"))))
    add("power_mode", text(read("p_power_working_mode")))
    # Never interpret openStatus, defences, magneticDoor or numeric connectState by guesswork.
    add(
        "reported",
        {"1": False, "2": True, "locked": False, "unlocked": True}.get(
            str(read("p_lock_status")).lower()
        ),
    )
    add("inside", toggle(read("p_locked_inside_status")))
    add("defense", toggle(read("p_mode_defense")))
    add(
        "online",
        {"online": True, "offline": False, "在线": True, "离线": False}.get(
            str(read("connectState")).lower()
        ),
    )
    if "online" not in result and isinstance(read("isOnline"), bool):
        result["online"] = read("isOnline")
    add(
        "contact",
        {"open": True, "closed": False, "打开": True, "关闭": False}.get(
            str(read("doorStatus")).lower()
        ),
    )
    # Stable channel/index, never list position. Duplicate indexes are ambiguous.
    for area, path in (("cell", "p_battery_info"), ("sub", "p_sub_battery_info"), ("cell", "battery")):
        items = read(path)
        if not isinstance(items, list):
            continue
        cells = {}
        for item in items:
            cell = normalize(item)
            idx = str(first(cell, "pbatteryindex", "index"))
            if not re.fullmatch(r"[0-9]{1,2}", idx):
                continue
            cells[idx] = cell if idx not in cells else None
        for idx, cell in cells.items():
            if not cell:
                continue
            prefix = f"{area}_{idx}_"
            for attr, value in {
                "power": number(first(cell, "pbatteryelectricity", "power"), 0, 100),
                "cycles": number(cell.get("pbatterychargecycles"), 0, 100000),
                "charging": toggle(cell.get("pchargingstate")),
            }.items():
                if value is not None:
                    result.setdefault(prefix + attr, value)
    if "battery" not in result:
        add("battery", number(read("p_battery_electricity"), 0, 100))
    if any(k.startswith("cell_") and k.endswith("_power") for k in result):
        evidence.append("batteryChannels")
    flags = [str(row.get(k, "")) for k in ("functionSet", "featureSetSubset")]
    hint = any(x in " ".join(flags).lower() for x in ("doorbell", "camera", "visit", "门铃", "猫眼"))
    video = hint or "camera" in result or "lens" in result or "双摄" in name or name in VIDEO
    features = tuple(k for k in ("functionSet", "featureSetSubset", "isThingModel") if k in row)
    return Profile(name, video, result, features, tuple(sorted(set(evidence))))
