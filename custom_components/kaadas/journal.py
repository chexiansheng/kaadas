# 凯迪仕门锁
# Copyright (C) 2026 CH.e <chhomenas@qq.com>

"""One bounded event journal per device. No Home Assistant or network dependency."""

from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from .catalog import first, ident, text, toggle
from .const import DEFAULTS

WARNINGS = {
    "duress": ("胁迫", "劫持", "挟持", "求救"),
    "tamper": ("被撬", "防撬", "防拆", "撬锁", "撬门"),
    "jam": ("堵转", "锁舌", "卡死", "上锁故障", "锁体异常"),
    "ajar": ("虚掩", "未关", "没关", "未锁好"),
    "contact_error": ("门磁检测异常", "门磁故障"),
    "denied": (
        "多次验证",
        "验证失败",
        "连续错误",
        "错误多次",
        "系统锁定",
        "多次错误",
        "被锁定",
        "三次错误",
    ),
    "parcel": ("包裹", "快递"),
    "intrusion": ("入侵", "雷达"),
    "loiter": ("徘徊", "逗留", "停留", "PIR"),
    "battery": ("电量", "低电", "低压"),
    "offline": ("离线", "断网"),
    "mechanical": ("机械钥匙",),
    "armed": ("布防",),
    "reset": ("重置", "恢复出厂"),
}
WAYS = (
    "掌静脉",
    "指静脉",
    "人脸",
    "面容",
    "指纹",
    "临时密码",
    "一次性密码",
    "访客密码",
    "密码",
    "机械",
    "卡片",
    "刷卡",
    "门卡",
    "蓝牙",
    "内把手",
    "室内",
    "感应把手",
    "手表",
    "远程",
    "视频",
    "APP",
    "钥匙",
    "访客",
    "UWB",
)
EVENTS = {
    "action": ["unlock", "lock", "contact_open", "contact_closed", "other"],
    "visitor": ["ring", "message", "guest", "loiter", "parcel", "other"],
    "warning": [key for key in WARNINGS if key != "duress"] + ["other"],
    "ring": ["ring"],
}


def epoch(raw, zone):
    if raw is None or isinstance(raw, bool):
        return None
    try:
        t = float(raw)
        if not math.isfinite(t):
            return None
        while t >= 1e11:
            t /= 1000
    except (ValueError, TypeError, OverflowError):
        try:
            date = datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))
            t = (date if date.tzinfo else date.replace(tzinfo=zone)).timestamp()
        except (ValueError, OverflowError, OSError):
            return None
    return t if 946684800 < t < 4102444800 else None


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat() if t else None


def classify(stream, body):
    if stream == "warning":
        return next((k for k, terms in WARNINGS.items() if any(w in body for w in terms)), "other")
    if stream == "visitor":
        if re.search("留言|语音信息", body):
            return "message"
        if re.search("访客.*(开门|开锁)|临时密码开锁", body):
            return "guest"
        if re.search("徘徊|逗留|停留", body):
            return "loiter"
        if re.search("包裹|快递", body):
            return "parcel"
        if not re.search("关闭|设置|失败|取消|勿扰|静音|未按|没有按", body) and re.search(
            r"按(?:了|下|响|动)?(?:了)?(?:门锁)?门铃|门铃(?:响|呼叫|来电|被按|报警)|^门铃$", body
        ):
            return "ring"
        return "other"
    if re.search(
        "不支持|不可以|不准|不得|未授权|不具备|不允许|尚未|并非|未进行|能否|即将|准备|错误|失败|不成功|未成功|无法|未能|未开|未解|未上|没[有关]|尝试|禁止|异常|提醒|提示|告警|报警|超时|权限|请求|请|添加|删除|修改|编辑|配置|管理模式|设置|关闭.*开锁|停用|启用|取消|模式切换|反锁|被锁定|重置|拒绝|允许|锁定中|开锁中|开锁次数",
        body,
    ):
        return "other"
    if re.fullmatch(r"(?:门磁(?:检测)?)(?:开门|打开|已打开)", body):
        return "contact_open"
    if re.fullmatch(r"(?:门磁(?:检测)?)(?:关门|关闭|已关闭)", body):
        return "contact_closed"
    if re.fullmatch(
        r"(?:门锁?|门锁已|已)?(?:已)?(?:自动|手动|机械方式|提拉|一键)?(?:已)?(?:上锁|锁定)(?:成功)?",
        body,
    ):
        return "lock"
    if body in ("门锁从室内开启", "门锁已打开", "门锁打开", "门锁已经打开", "使用远程方式打开门锁"):
        return "unlock"
    if re.search(r"(?:开锁|解锁)(?:成功)?(?:[（(].{1,40}[)）])?$", body) and not re.search(
        "不能|不可|可用|确认|需要|待|未|验证|可开锁|禁止|不允许|如何|通知", body
    ):
        return "unlock"
    if re.search(r"(?:开锁|解锁)成功[，,：: ]", body):
        return "unlock"
    return "other"


def owner(nick, cfg):
    nick = str(nick or "").strip()
    if not nick:
        return None
    target = cfg["handle"].strip()
    if target and (nick == target or cfg["substring"] and target in nick):
        return "handle"
    exact = [m for m in cfg["members"] if m["match"] == nick]
    matches = exact or [m for m in cfg["members"] if m["partial"] and m["match"] and m["match"] in nick]
    return matches[0]["id"] if len(matches) == 1 else None


def label(who, cfg):
    if who == "handle":
        return cfg["handle_name"]
    return next((m["name"] for m in cfg["members"] if m["id"] == who), "未知来源")


def new_day(book, now, zone):
    day = datetime.fromtimestamp(now, zone).date().isoformat()
    if book.get("day") != day:
        book.update(
            day=day,
            counts=dict.fromkeys(("action", "unlock", "visitor", "ring", "warning"), 0),
            since=now,
            gaps=[],
        )
    return day


def power_warning(book, readings, threshold):
    values = [v for k, v in readings.items() if k == "battery" or k.endswith("_power")]
    if not values:
        return None
    low = min(values)
    if low <= threshold:
        book["low"] = True
    elif low >= min(100, threshold + 5):
        book["low"] = False
    return book.get("low", False)


def warning_fields(row, zone, now):
    """Validate each timestamp independently. Never use polling time as alarm time."""
    when = None
    origin = None
    for field in ("time", "createTime"):
        value = epoch(row.get(field), zone)
        if value and value <= now + 60:
            when, origin = value, field
            break
    title = text(row.get("textTitle")) or ""
    body = (text(row.get("textContent")) or title).strip("！。!~ ")
    private = bool(toggle(row.get("duress")) or re.search("胁迫|挟持|劫持|求救", title + body))
    if not body and first(row, "type", "recordType") is not None:
        body = "门锁预警（未提供详情）"
    return when, origin, body, private


def inspect_warnings(rows, zone, now):
    visible = []
    invalid = 0
    for row in rows:
        when, origin, body, private = warning_fields(row, zone, now)
        if private or not (body or row.get("eventId") or row.get("thumbUrl")):
            continue
        if not when:
            invalid += 1
        else:
            visible.append((when, origin))
    latest, field = max(visible, default=(None, None))
    return {
        "readable": len(visible),
        "invalid_time": invalid,
        "latest": iso(latest),
        "time_field": field,
    }


def warning_note(scan, zone=None):
    if not scan:
        return "尚未检测"
    if not scan["readable"]:
        return "预警时间无法解析" if scan["invalid_time"] else "当前账号未返回可显示的预警"
    zone = zone or timezone.utc
    latest = datetime.fromisoformat(scan["latest"]).astimezone(zone).strftime("%Y-%m-%d %H:%M:%S %z")
    return f"可读 {scan['readable']} 条，最近 {latest}" + (
        f"，另有 {scan['invalid_time']} 条时间无效" if scan["invalid_time"] else ""
    )


def warning_parts(summary, title=""):
    """Separate actionable guidance while keeping the original summary."""
    title = re.sub(r"https?://\S+|\d{5,}", "…", title).strip()
    split = re.search(
        r"建议您|建议你|建议联系|建议尝试|请检查|请及时|请尝试|请联系|处理建议[：:]", summary
    )
    if split:
        heading = summary[: split.start()].strip(" ，。！：:\n\t")
        advice = summary[split.start() :]
        return heading or title or "门锁预警", advice
    if title and title != summary and summary.startswith(title):
        return title, None
    return summary, None


def process(book, stream, rows, cfg, now, baseline):
    """Mutates a pending snapshot. Return notifications only after the caller commits."""
    cfg = DEFAULTS | cfg
    zone = ZoneInfo(cfg["zone"])
    today = new_day(book, now, zone)
    ledger = book.setdefault(stream, {"seen": [], "high": 0})
    previous = ledger["high"]
    seen = dict(ledger["seen"])
    changes = []
    media = None
    pairs = []
    alarm = stream == "warning"
    invalid = False
    duplicate = False
    decisions = []
    for row in rows:
        title = text(row.get("textTitle")) or ""
        origin = None
        if stream == "warning":
            when, origin, body, private = warning_fields(row, zone, now)
        else:
            when = epoch(first(row, "time", "createTime"), zone)
            body = (text(row.get("textContent")) or title).strip("！。!~ ")
        if not when or when > now + 60:
            if alarm and body and not private:
                invalid = True
            continue
        if not body and not row.get("eventId") and not row.get("thumbUrl") and row.get("type") is None:
            continue
        kind = classify(
            stream,
            body if stream == "action" else (body + " " + title).strip() if title != body else body,
        )
        if stream != "warning":
            private = bool(toggle(row.get("duress")) or re.search("胁迫|挟持|劫持|求救", title + body))
        ref = first(row, "eventId", "_id", "id")
        identity = (
            [stream, when, str(ref)]
            if ref is not None
            else [
                stream,
                when,
                body,
                title,
                row.get("userNickname"),
                row.get("type"),
                row.get("pwdNum"),
            ]
        )
        if alarm and ref is None:
            identity = [
                stream,
                when,
                " ".join(body.split()),
                " ".join(title.split()) if title != body else "",
            ]
        key = ident(json.dumps(identity, ensure_ascii=False, sort_keys=True))
        pairs.append((when, key, kind, private, body, row))
    if baseline and not pairs:
        ledger["high"] = max(previous, int(now))
    for when, key, kind, private, body, row in sorted(pairs, key=lambda p: (p[0], p[1], not p[3])):
        current = ledger.get("last", {})
        newer = (when, key) >= (current.get("time", 0), current.get("key", ""))
        if private and newer and stream != "action":
            media = (key, None)
        if not private and newer and stream != "action":
            media = (key, row.get("thumbUrl"))
        if key in seen or when < previous - 86400:
            if alarm and not private and key in seen:
                duplicate = True
            continue
        seen[key] = when
        ledger["high"] = max(when, ledger["high"])
        limit = cfg["alarm_window"] if alarm else 120
        silent = baseline or private or when < previous or now - when > limit
        if private:
            if stream == "action" and when >= book.get("motion_at", 0):
                book.update(inferred=None, motion_at=when, active={})
            kind = "private"
        item = {"key": key, "time": when, "kind": kind, "received": now}
        if not private:
            if origin:
                item["time_field"] = origin
            code = first(row, "type", "recordType")
            if code is not None and re.fullmatch(r"[A-Za-z0-9_-]{1,32}", str(code)):
                item["code"] = str(code)
            # Keep only short display text, never save arbitrary fields or URLs.
            item["summary"] = re.sub(r"https?://\S+|\d{5,}", "…", body)[:180] or "记录"
        if alarm and not private:
            heading, advice = warning_parts(item["summary"], text(row.get("textTitle")) or "")
            if advice and item["summary"] == advice and heading != "门锁预警":
                item["summary"] = (heading + " " + advice)[:255]
            item.update(title=heading, advice=advice)
            reason = (
                "首次读取静默"
                if baseline
                else "历史报警已过滤"
                if when < previous
                else "超出报警有效期"
                if now - when > limit
                else "当前已撤防"
                if not book.get("armed", True)
                else None
            )
            decisions.append((when, key, reason))
        if not private and newer:
            ledger["last"] = item
        if private:
            continue
        if not baseline and datetime.fromtimestamp(when, zone).date().isoformat() == today:
            book["counts"][stream] += 1
            if kind in ("unlock", "ring"):
                book["counts"][kind] += 1
        if stream == "action" and kind in ("unlock", "lock"):
            who = owner(row.get("userNickname"), cfg)
            if kind == "unlock":
                item["member"] = who
                item["method"] = next((s for s in WAYS if s in body), "其他开锁")
                if when >= book.get("unlock", {}).get("time", 0):
                    book["unlock"] = dict(item)
            last = book.get("motion_at", 0)
            if when >= last:
                state = kind == "unlock"
                if last == when and book["inferred"] != state:
                    state = None
                book.update(motion_at=when, inferred=state)
                if state is not True:
                    book["active"] = {}
                elif (
                    not silent
                    and who
                    and who != "handle"
                    and any(m["id"] == who and m["feedback"] for m in cfg["members"])
                ):
                    book.setdefault("active", {})[who] = when
        if stream == "action" and kind in ("contact_open", "contact_closed"):
            last_edge = book.get("edge", {})
            if when >= last_edge.get("time", 0):
                conflict = when == last_edge.get("time") and last_edge.get("kind") != kind
                book["edge"] = {"time": when, "kind": "unknown" if conflict else kind}
        if stream == "visitor" and kind == "ring" and when >= book.get("ring", 0):
            book["ring"] = when
        if stream == "warning" and not baseline:
            book["total"] = book.get("total", 0) + 1
            if not book.get("armed", True):
                silent = True
            if not silent:
                book["until"] = now + cfg["alarm_duration"]
        if not silent:
            changes.append((stream, item))
    if alarm:
        if decisions:
            when, key, reason = decisions[-1]
            ledger["decision"] = {
                "time": when,
                "key": key,
                "reason": reason,
                "result": "仅记录"
                if reason
                else "已触发，已请求持久通知"
                if cfg["alerts"]
                else "已触发，持久通知关闭",
            }
        if invalid and not decisions:
            ledger["skip"] = "报警时间无法解析"
        elif decisions:
            ledger["skip"] = decisions[-1][2]
        elif duplicate:
            ledger["skip"] = "首次读取静默" if baseline else "重复报警已过滤"
    ledger["seen"] = sorted(seen.items(), key=lambda p: p[1])[-1024:]
    return changes, media
