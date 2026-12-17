# 凯迪仕门锁
# Copyright (C) 2026 CH.e <chhomenas@qq.com>

"""Status projections and read-only checks, independent of the record journal."""

import asyncio
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from .catalog import inspect_device
from .cloud import Failure, Reader
from .journal import inspect_warnings, iso, warning_note

NAMES = {"inventory": "绑定列表", "action": "操作记录", "visitor": "门铃访客", "warning": "异常预警"}
TITLES = NAMES | {"auth": "账号授权"}
ERRORS = {
    "timeout": "请求超时",
    "transport": "网络连接失败",
    "auth": "会话已失效",
    "override_auth": "独立令牌失效",
    "denied": "访问被拒绝",
    "limited": "请求过于频繁",
    "http": "服务响应异常",
    "schema": "响应格式异常",
    "duplicate": "设备标识重复",
    "device_mismatch": "设备不匹配",
    "not_bound": "未找到原门锁",
    "oversize": "响应过大",
    "rejected": "服务拒绝请求",
    "invalid": "读取异常",
}


def cause(value):
    return ERRORS.get(value, "读取异常")


def mode(entry, feed, key):
    h = entry.options
    if feed != "inventory" and h.get("per_lock", {}).get(key, {}).get("headers", {}).get(feed, {}).get(
        "token"
    ):
        return "门锁独立令牌"
    return "共享独立令牌" if h.get("headers", {}).get(feed, {}).get("token") else "账号会话"


def status(hub, dev, feed):
    if feed == "auth":
        if hub.auth_failed:
            return "需要重新授权"
        return "已验证" if hub.auth_ok else "待验证"
    if feed == "visitor" and dev.cfg["visits"] == "off":
        return "已关闭"
    if feed in dev.errors:
        return "异常"
    if dev.blocked or not dev.available():
        return "暂停"
    return "正常" if feed in dev.ok else "待检测"


def role_name(flag):
    return "管理员" if flag is True else "非管理员" if flag is False else "角色未上报"


def warning_details(dev):
    return {
        "account_role": role_name(dev.values.get("admin_role")),
        "last_read": dev.warning_scan,
        "monitor_armed": dev.book.get("armed", True),
        "notifications_enabled": dev.cfg["alerts"],
    }


def details(hub, dev, feed):
    if feed == "auth":
        return {"last_success": iso(hub.auth_ok), "needs_reauth": hub.auth_failed}
    stamp, reason = dev.last_error.get(feed, (None, None))
    return {
        "last_success": iso(dev.ok.get(feed)),
        "last_failure": iso(stamp),
        "last_error": cause(reason) if reason else None,
        "consecutive_failures": dev.streak.get(feed, 0),
        "authentication": mode(hub.entry, feed, dev.key),
        **(warning_details(dev) if feed == "warning" else {}),
    }


def summary(hub, key, feeds):
    if not hub or hub.stopped or key not in hub.locks:
        return "尚未加载，仍可手动检测。"
    dev = hub.locks[key]

    def local(stamp):
        return (
            datetime.fromtimestamp(stamp, timezone.utc)
            .astimezone(ZoneInfo(dev.cfg["zone"]))
            .strftime("%m-%d %H:%M:%S")
            if stamp
            else "暂无"
        )

    lines = []
    for feed in feeds:
        title = f"**{TITLES[feed]} · {status(hub, dev, feed)}**"
        if feed == "warning":
            title += (
                " · " + role_name(dev.values.get("admin_role")) + " · " + mode(hub.entry, feed, key)
            )
            title += "  \n最近一次成功读取 · " + warning_note(
                dev.warning_scan, ZoneInfo(dev.cfg["zone"])
            )
            title += (
                "  \n本地监控"
                + ("已开启" if dev.book.get("armed", True) else "已关闭")
                + " · 普通通知"
                + ("已开启" if dev.cfg["alerts"] else "已关闭")
            )
        if feed == "auth":
            lines.append(title + " · 最近验证 " + local(hub.auth_ok))
            continue
        stamp, last = dev.last_error.get(feed, (None, None))
        lines.append(
            title
            + "  \n最近成功 "
            + local(dev.ok.get(feed))
            + " · 连续失败 "
            + str(dev.streak.get(feed, 0))
            + " 次"
            + ("  \n上次失败 " + local(stamp) + " · " + cause(last) if last else "")
        )
    return "\n\n".join(lines)


async def probe(session, entry, options, keys, feeds):
    """One inventory lookup authenticates device association. Never deliver an event."""
    reader = Reader(session, entry.data, options.get("headers"), options.get("per_lock"))
    step = "绑定列表"
    try:
        async with asyncio.timeout(25):
            inventory = await reader.read("inventory")

            step = "接口检测"
            notes = {}

            async def check(feed, key):
                if key not in inventory:
                    return "not_bound"
                if feed == "inventory":
                    return None
                try:
                    rows = await reader.read(feed, str(inventory[key]["wifiSN"]).strip())
                    if feed == "warning":
                        zone = ZoneInfo(
                            options.get("per_lock", {}).get(key, {}).get("zone", "Asia/Shanghai")
                        )
                        scan = inspect_warnings(rows, zone, time.time())
                        role = role_name(inspect_device(inventory[key]).readings.get("admin_role"))
                        notes[(feed, key)] = " · " + role + " · " + warning_note(scan, zone)
                except Failure as exc:
                    return str(exc)
                return None

            pairs = [(f, k) for f in feeds for k in keys]
            outcomes = await asyncio.gather(*(check(f, k) for f, k in pairs))
    except (Failure, TimeoutError) as exc:
        return False, step + " · " + cause("timeout" if isinstance(exc, TimeoutError) else str(exc))
    return not any(outcomes), "\n\n".join(
        f"{NAMES[f]} · {k[-5:]} · {cause(err) if err else '通过'}{notes.get((f, k), '')}"
        for (f, k), err in zip(pairs, outcomes)
    )
