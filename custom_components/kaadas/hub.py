# 凯迪仕门锁
# Copyright (C) 2026 CH.e <chhomenas@qq.com>

"""One task per account, independent clocks and journals for each selected device."""

from __future__ import annotations

import asyncio
import logging
import time
from copy import deepcopy
from zoneinfo import ZoneInfo

from homeassistant.components import persistent_notification
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store

from .catalog import inspect_device
from .cloud import Expired, Failure, Reader, resolved
from .const import DEFAULTS, DOMAIN, STREAMS
from .journal import epoch, inspect_warnings, iso, new_day, power_warning, process, warning_fields
from .media import allowed

_LOG = logging.getLogger(__name__)


class Channel:
    def __init__(self, key, options, saved):
        self.key = key
        self.cfg = DEFAULTS | options
        self.profile = None
        self.book = saved
        self.values = {}
        self.sn = None
        self.ok = {}
        self.errors = {}
        self.streak = {}
        self.last_error = {}
        self.files = {}
        self.status = {}
        self.warning_scan = None
        self.events = []
        self.recovered = False
        self.started = set()
        self.blocked = False
        self.version = 0
        self.hinted = False

    @property
    def name(self):
        return self.cfg["alias"] or self.values.get("nickname") or self.values.get("model") or "门锁"

    def available(self, source=None):
        if self.blocked or not self.sn or "inventory" in self.errors:
            return False
        return source is None or source in self.ok and source not in self.errors

    def bind(self, row, now):
        self.blocked = False
        if not row:
            self.sn = None
            self.files.clear()
            self.events.clear()
            self.started.clear()
            self.errors["inventory"] = "not_bound"
            self.values = {}
            self.profile = None
            return
        self.sn = str(row["wifiSN"]).strip()
        self.profile = inspect_device(row)
        self.values = self.profile.readings.copy()
        self.hinted = self.profile.video
        self.status.update(
            model=self.profile.name, hints=self.profile.features, services=self.profile.evidence
        )
        for field in ("reported", "inside", "defense", "contact", "online"):
            if field not in self.values:
                continue
            # Reported snapshots are separate from inferred state. No age invented.
            specific = {
                "reported": "lockStatusTime",
                "inside": "lockedInsideStatusTime",
                "defense": "defenseTime",
                "contact": "doorStatusTime",
                "online": "onlineTime",
            }[field]
            self.status[field] = epoch(row.get(specific), ZoneInfo(self.cfg["zone"]))
        self.ok["inventory"] = now
        self.errors.pop("inventory", None)

    def interval(self, feed):
        freq = self.cfg[feed]
        if (
            feed == "visitor"
            and self.cfg["visits"] == "auto"
            and not self.hinted
            and not self.book.get("visitor", {}).get("last")
        ):
            # Leave headroom for the 120-second live event window.
            return max(90, freq)
        return freq


class Hub:
    def __init__(self, hass, entry):
        self.hass, self.entry = hass, entry
        self.reader = Reader(
            async_get_clientsession(hass),
            entry.data,
            entry.options.get("headers"),
            entry.options.get("per_lock"),
        )
        self.store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}", private=True)
        self.locks = {}
        self.due = {}
        self.failures = {}
        self.watchers = []
        self.guard = asyncio.Lock()
        self.cancel = None
        self.stopped = False
        self.auth_failed = False
        self.auth_ok = None
        self.running = None
        self.saved = {}

    async def prepare(self):
        self.saved = await self.store.async_load() or {}
        for key in self.entry.options.get("selected", self.entry.data["selected"]):
            cfg = self.entry.options.get("per_lock", {}).get(key, {})
            dev = Channel(key, cfg, deepcopy(self.saved.get(key, {})))
            dev.legacy = key == self.entry.data.get("legacy_key")
            dev.recovered = bool(self.saved.get(key))
            # Retain deduplication history without retriggering the bridge on reload.
            dev.book.pop("until", None)
            self.locks[key] = dev
            valid = {m["id"] for m in dev.cfg["members"] if m["feedback"]}
            dev.book["active"] = {i: t for i, t in dev.book.get("active", {}).items() if i in valid}
        await self.cycle(initial=True)

    def verified(self, feed, key):
        if (
            self.entry.data.get("token")
            and resolved(self.entry.data, self.entry.options, feed, key)["token"]
            == self.entry.data["token"]
        ):
            self.auth_ok = time.time()

    def schedule(self, delay=1):
        if not self.stopped and not self.auth_failed:
            self.cancel = async_call_later(self.hass, delay, self.tick)

    async def tick(self, _):
        self.cancel = None
        if self.stopped:
            return
        self.running = asyncio.current_task()
        try:
            await self.cycle()
        except Expired:
            self.entry.async_start_reauth(self.hass)
        except Exception:
            _LOG.error("门锁同步失败，稍后重试。未输出服务端数据")
        finally:
            self.running = None
            self.schedule()

    def update_issues(self):
        # Keep the last incident stable across healthy polls and retries.
        for dev in self.locks.values():
            inventory = (
                "需要重新授权"
                if dev.blocked
                else "设备信息读取失败"
                if "inventory" in dev.errors
                else "未找到绑定设备"
                if not dev.sn
                else None
            )
            skip = dev.book.get("warning", {}).get("skip")
            warning = (
                "预警接口不可用"
                if "warning" in dev.errors
                else skip
                if skip in ("报警时间无法解析", "超出报警有效期")
                else None
            )
            for key, reason in (("inventory_issue", inventory), ("warning_issue", warning)):
                previous = dev.book.get(key, {})
                if reason and reason != previous.get("active"):
                    dev.book[key] = {"active": reason, "reason": reason, "time": time.time()}
                elif not reason and previous:
                    previous["active"] = None

    def notify(self):
        self.update_issues()
        for listener in tuple(self.watchers):
            listener()

    def close(self):
        self.stopped = True
        if self.cancel:
            self.cancel()
        if self.running:
            self.running.cancel()
        for dev in self.locks.values():
            dev.files.clear()
            dev.blocked = True
        self.watchers.clear()

    def plan(self, tag, interval, failed=False):
        count = min(self.failures.get(tag, 0) + 1, 7) if failed else 0
        self.failures[tag] = count
        self.due[tag] = time.monotonic() + (
            max(interval, min(900, 5 * 2**count)) if count else interval
        )

    async def poll(self, dev, feed):
        try:
            data = await self.reader.read(feed, dev.sn)
            # Backfill a small, bounded gap only if the whole page is newer.
            cursor = dev.book.get(feed, {}).get("high", 0)
            zone = ZoneInfo(dev.cfg["zone"])
            page = data
            for index in (2, 3):
                if not cursor or not page or feed not in dev.started:
                    break
                if any(
                    (
                        (
                            warning_fields(r, zone, time.time())[0]
                            if feed == "warning"
                            else epoch(r.get("time"), zone)
                        )
                        or 0
                    )
                    <= cursor
                    for r in page
                ):
                    break
                try:
                    more = await self.reader.read(feed, dev.sn, index)
                except Expired:
                    raise
                except Failure:
                    self.mark_gap(dev, feed)
                    break
                if not more or more == page:
                    break
                data = data + more
                page = more
            return data
        except Expired:
            raise
        except Failure as exc:
            return str(exc)

    def mark_error(self, dev, feed, reason):
        dev.streak[feed] = dev.streak.get(feed, 0) + 1
        dev.last_error[feed] = (time.time(), reason)
        dev.errors[feed] = reason
        self.mark_gap(dev, feed)

    @staticmethod
    def mark_gap(dev, feed):
        if feed not in dev.book.setdefault("gaps", []):
            dev.book["gaps"].append(feed)

    async def persist(self):
        pending = {key: d.book for key, d in self.locks.items()}
        if pending != self.saved:
            try:
                await self.store.async_save(deepcopy(pending))
            except Exception:
                for k, d in self.locks.items():
                    d.book = deepcopy(self.saved.get(k, {}))
                    d.files.clear()
                    d.events.clear()
                raise
            self.saved = deepcopy(pending)

    async def cycle(self, initial=False):
        try:
            await self.sync(initial)
        except Expired:
            self.auth_failed = True
            for dev in self.locks.values():
                dev.files.clear()
                dev.events.clear()
                dev.blocked = True
            self.notify()
            raise

    async def sync(self, initial):
        now = time.monotonic()
        wall = time.time()
        changed = False
        inventory = None
        period = self.entry.options.get("inventory", DEFAULTS["inventory"])
        if now >= self.due.get("inventory", 0):
            try:
                inventory = await self.reader.read("inventory")
                self.verified("inventory", None)
                self.plan("inventory", period)
            except Expired:
                for dev in self.locks.values():
                    self.mark_error(dev, "inventory", "auth")
                raise
            except Failure as exc:
                if initial:
                    raise
                self.plan("inventory", min(period, 30), True)
                for dev in self.locks.values():
                    self.mark_error(dev, "inventory", str(exc))
                    dev.files.clear()
                self.notify()
                return
        pending = []
        for dev in self.locks.values():
            if inventory is not None:
                if dev.sn is None and not initial:
                    for stream in STREAMS:
                        self.due.pop((dev.key, stream), None)
                dev.bind(inventory.get(dev.key), wall)
                role = dev.values.get("admin_role")
                if role is not None:
                    if dev.book.get("warning_admin", True) != role:
                        dev.book.pop("warning", None)
                        dev.book["until"] = 0
                        dev.started.discard("warning")
                        dev.files.pop("warning", None)
                        dev.ok.pop("warning", None)
                        dev.warning_scan = None
                        self.due.pop((dev.key, "warning"), None)
                    dev.book["warning_admin"] = role
                if dev.sn:
                    dev.streak["inventory"] = 0
                else:
                    self.mark_error(dev, "inventory", "not_bound")
                changed = True
            if not dev.available():
                continue
            for source in STREAMS:
                if source == "visitor" and dev.cfg["visits"] == "off":
                    continue
                if now >= self.due.get((dev.key, source), 0):
                    pending.append((dev, source))
        outcomes = await asyncio.gather(
            *(self.poll(dev, src) for dev, src in pending), return_exceptions=True
        )
        if any(isinstance(x, Expired) for x in outcomes):
            for (dev, feed), outcome in zip(pending, outcomes):
                if isinstance(outcome, Expired):
                    self.mark_error(dev, feed, "auth")
            raise Expired("auth")
        if self.stopped:
            return
        wall = time.time()
        async with self.guard:
            queued = []
            for dev in self.locks.values():
                before = dev.book.get("day")
                if new_day(dev.book, wall, ZoneInfo(dev.cfg["zone"])) != before:
                    changed = True
                if initial and dev.recovered:
                    self.mark_gap(dev, "reload")
                if inventory is not None and not dev.sn:
                    self.mark_gap(dev, "not_bound")
                if dev.book.get("until", 0) and dev.book["until"] <= wall:
                    dev.book["until"] = 0
                    changed = True
                if inventory is not None and dev.sn:
                    old = dev.book.get("low")
                    low = power_warning(dev.book, dev.values, dev.cfg["threshold"])
                    if low is not None:
                        dev.values["low"] = low
                    if low and old is not True and not initial and dev.cfg["low_alert"]:
                        queued.append((dev, "low", {}))
            for (dev, src), output in zip(pending, outcomes):
                changed = True
                tag = (dev.key, src)
                if not isinstance(output, list):
                    self.mark_error(dev, src, output if isinstance(output, str) else "invalid")
                    if output == "device_mismatch":
                        dev.files.pop(src, None)
                    self.plan(tag, dev.interval(src), True)
                    continue
                if src == "warning":
                    dev.warning_scan = inspect_warnings(output, ZoneInfo(dev.cfg["zone"]), wall)
                changes, media = process(dev.book, src, output, dev.cfg, wall, src not in dev.started)
                if src in ("visitor", "warning") and not output:
                    dev.files.pop(src, None)
                if media is not None and dev.cfg["pictures"]:
                    if allowed(media[1]):
                        dev.files[src] = media
                        dev.book[src]["has_picture"] = True
                    else:
                        dev.files.pop(src, None)
                self.verified(src, dev.key)
                dev.started.add(src)
                dev.ok[src] = wall
                dev.streak[src] = 0
                dev.errors.pop(src, None)
                self.plan(tag, dev.interval(src))
                queued.extend((dev, kind, item) for kind, item in changes)
            if changed:
                self.update_issues()
                await self.persist()
                for dev, kind, item in queued:
                    self.emit(dev, kind, item)
                self.notify()

    async def monitor(self, dev, enabled):
        async with self.guard:
            dev.book.update(armed=enabled, until=0)
            await self.persist()
            self.notify()

    def emit(self, dev, kind, item):
        cfg = dev.cfg
        entry_id = self.entry.entry_id

        def alert(title, summary):
            persistent_notification.async_create(
                self.hass,
                summary,
                title,
                notification_id=f"{DOMAIN}_{entry_id}_{dev.key}_{kind}"
                + ("_" + item["key"] if kind == "warning" else ""),
            )

        if kind == "low":
            alert(dev.name, "电量已低于设定范围，请查看电池。")
            return
        content = {
            "device_key": dev.key,
            "entry_id": entry_id,
            "event_key": item["key"],
            "time": iso(item["time"]),
            "kind": item["kind"],
        }
        if "code" in item:
            content["record_code"] = item["code"]
        member = next(
            (m for m in cfg["members"] if m["id"] == item.get("member") and m["feedback"]), None
        )
        if kind == "action" and item["kind"] == "unlock":
            content["method"] = item["method"]
            if member:
                content.update(member_id=member["id"], member_name=member["name"], direction="entry")
                if member["notify"]:
                    alert(dev.name + " · 开锁", member["name"] + " 有一条开锁记录")
                if cfg["compat"]:
                    self.hass.bus.async_fire(
                        "kaadas_member_return", content | {"text_content": item["summary"]}
                    )
        if kind == "warning":
            content.update(
                title=item.get("title"),
                text_content=item["summary"],
                advice=item.get("advice"),
                received_at=iso(item["received"]),
            )
            if cfg["alerts"]:
                alert(dev.name + " · " + (item.get("title") or "预警"), item["summary"])
            if cfg["compat"]:
                self.hass.bus.async_fire(
                    "kaadas_alarm",
                    content
                    | {
                        "text_content": item["summary"],
                        "warning_type": item.get("code", item["kind"]),
                        "timestamp": item["time"],
                    },
                )
                self.hass.bus.async_fire(
                    "kaadas_abnormal_event",
                    content
                    | {
                        "message": item["summary"],
                        "type": "lock_abnormal",
                        "alarm_type": item.get("code", item["kind"]),
                        "device_name": dev.name,
                        "event_time": content["time"],
                        "received_at": iso(item["received"]),
                        "source": DOMAIN,
                    },
                )
        self.hass.bus.async_fire(f"menji_{kind}", content.copy())
        dev.version += 1
        dev.events.append((dev.version, kind, content))
        dev.events = dev.events[-256:]
