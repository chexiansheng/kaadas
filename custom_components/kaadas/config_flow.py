"""Interactive sign-in, account-wide selection and per-device preferences."""

import secrets
import time
from copy import deepcopy
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aiohttp import web
from homeassistant import config_entries
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

try:
    import probatio as vol
except ImportError:
    import voluptuous as vol

from .catalog import ident, model
from .cloud import CLIENT, UA, Expired, Failure, Reader, SignIn, defaults, resolved
from .const import DEFAULTS, DOMAIN
from .journal import owner
from .links import NAMES, TITLES, probe, summary
from .saved import locks

CHALLENGES = DOMAIN + "_challenges"


class ChallengePicture(HomeAssistantView):
    name = "api:kaadas:challenge"
    url = "/api/kaadas/challenge/{ticket}"
    requires_auth = False

    def __init__(self, cache):
        self.cache = cache

    async def get(self, request, ticket):
        record = self.cache.get(ticket)
        if record is None or record[0] <= time.monotonic():
            raise web.HTTPNotFound()
        return web.Response(
            body=record[1],
            content_type="image/jpeg",
            headers={
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
            },
        )


def secret():
    return selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD))


def clean_header(value):
    if not isinstance(value, str) or not value.strip() or any(ord(c) < 32 for c in value):
        raise vol.Invalid("invalid")
    return value.strip()


def invalid_fields(values, fields):
    try:
        for key in fields:
            clean_header(values[key])
    except (KeyError, vol.Invalid):
        return True
    return False


def positive(lo, hi):
    return vol.All(vol.Coerce(int), vol.Range(min=lo, max=hi))


def form(flow, step, fields, error=None, **context):
    return flow.async_show_form(
        step_id=step,
        data_schema=vol.Schema(fields),
        errors={"base": error} if error else {},
        description_placeholders=context,
    )


def choices(found):
    return {
        k: f"{row.get('lockNickname') or '门锁'} · {model(row)} · {k[-5:]}" for k, row in found.items()
    }


class LoginSteps:
    pending = None
    ticket = None
    timer = None
    prior = None

    def forget(self):
        if self.timer:
            self.timer.cancel()
            self.timer = None
        if self.pending:
            self.pending.clear()
            self.pending = None
        if self.ticket:
            self.hass.data.get(CHALLENGES, {}).pop(self.ticket, None)
            self.ticket = None

    @callback
    def async_remove(self):
        self.forget()

    async def async_step_user(self, user_input=None):
        return self.async_show_menu(
            step_id="user", menu_options={"account": "账号登录", "session": "使用已有会话"}
        )

    async def async_step_session(self, user_input=None):
        if user_input:
            return await self.authorized(user_input)
        return form(
            self,
            "session",
            {
                vol.Required("uid"): str,
                vol.Required("token"): secret(),
                vol.Required("phone", default="iPhone"): str,
                vol.Required("agent", default=UA): str,
            },
        )

    async def async_step_account(self, user_input=None, error=None):
        if user_input:
            self.forget()
            if invalid_fields(user_input, ("account", "version")) or not user_input.get("password"):
                return await self.async_step_account(error="auth")
            self.pending = SignIn(user_input)
            return await self.sign(picture=user_input.get("challenge", False))
        return form(
            self,
            "account",
            {
                vol.Required("account"): str,
                vol.Required("password"): secret(),
                vol.Optional("challenge", default=False): bool,
                vol.Optional("add86", default=True): bool,
                vol.Required("version", default=CLIENT): str,
            },
            error,
        )

    async def sign(self, answer=None, picture=False):
        try:
            response = await self.pending.attempt(answer, picture)
        except Failure as exc:
            self.forget()
            return await self.async_step_account(
                error="auth" if str(exc) == "auth" else "cannot_connect"
            )
        if isinstance(response, dict):
            self.forget()
            return await self.authorized(response)
        if CHALLENGES not in self.hass.data:
            self.hass.data[CHALLENGES] = {}
            self.hass.http.register_view(ChallengePicture(self.hass.data[CHALLENGES]))
        cache = self.hass.data[CHALLENGES]
        cache.pop(self.ticket, None)
        self.ticket = secrets.token_urlsafe(32)
        cache[self.ticket] = (time.monotonic() + 240, response)
        if self.timer:
            self.timer.cancel()
        self.timer = self.hass.loop.call_later(240, self.forget)
        return await self.async_step_picture()

    async def async_step_picture(self, user_input=None):
        if not self.pending:
            return await self.async_step_account(error="timeout")
        if user_input:
            if user_input.get("again"):
                return await self.sign(picture=True)
            if user_input.get("answer", "").strip():
                return await self.sign(user_input["answer"])
        return form(
            self,
            "picture",
            {vol.Optional("answer"): str, vol.Optional("again", default=False): bool},
            image="/api/kaadas/challenge/" + self.ticket,
        )

    async def authorized(self, data):
        try:
            session = {k: clean_header(data[k]) for k in ("token", "uid", "phone", "agent")}
            if self.prior and ident(self.prior.data["uid"]) != ident(session["uid"]):
                return self.async_abort(reason="wrong_account")
            # A previous token must never authenticate a newly supplied session.
            overrides = None
            found = await Reader(async_get_clientsession(self.hass), session, overrides).read(
                "inventory"
            )
        except (Expired, vol.Invalid):
            return self.async_abort(reason="auth")
        except Failure:
            return self.async_abort(reason="cannot_connect")
        if not found:
            return self.async_abort(reason="empty")
        return await self.accept_session(session, found)

    def updated_options(self):
        options = deepcopy(dict(self.prior.options))
        groups = [options, *options.get("per_lock", {}).values()]
        for headers in (v for group in groups for v in group.get("headers", {}).values()):
            if headers.get("token") and headers["token"] == self.prior.data.get("token"):
                headers.pop("token")
        return options

    def matches_existing(self, found):
        selected = self.prior.options.get("selected", self.prior.data["selected"])
        old = self.prior.data.get("legacy_key")
        return old in found if old else bool(set(selected).intersection(found))


class Setup(LoginSteps, config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 2
    MINOR_VERSION = 2

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return Preferences()

    async def async_step_reauth(self, entry_data):
        self.prior = self._get_reauth_entry()
        return await self.async_step_user()

    async def async_step_reconfigure(self, user_input=None):
        self.prior = self._get_reconfigure_entry()
        return await self.async_step_user()

    async def accept_session(self, session, found):
        if self.prior:
            if self.source == "reauth":
                if not self.matches_existing(found):
                    return self.async_abort(reason="changed")
                return self.async_update_reload_and_abort(
                    self.prior, data_updates=session, options=self.updated_options()
                )
        else:
            await self.async_set_unique_id(ident(session["uid"]))
            self._abort_if_unique_id_configured()
        manager = getattr(self.hass, "config_entries", None)
        if manager:
            for other in manager.async_entries(DOMAIN):
                if other is self.prior:
                    continue
                for k in other.options.get("selected", other.data.get("selected", [])):
                    found.pop(k, None)
                sn = other.options.get("wifi_sn", other.data.get("wifi_sn"))
                if sn:
                    found.pop(ident(sn), None)
            if not found:
                return self.async_abort(reason="already_configured")
        self.connection = session
        self.candidates = choices(found)
        return await self.async_step_choose()

    async def async_step_choose(self, user_input=None):
        if user_input and user_input.get("selected"):
            selection = list(dict.fromkeys(user_input["selected"]))
            if not set(selection) <= self.candidates.keys():
                return self.async_abort(reason="changed")
            if self.prior:
                if self.prior.data.get("legacy_key") and self.prior.data["legacy_key"] not in selection:
                    return self.async_abort(reason="keep_lock")
                return self.async_update_reload_and_abort(
                    self.prior,
                    data=dict(self.prior.data) | self.connection | {"selected": selection},
                    options=self.updated_options() | {"selected": selection},
                )
            return self.async_create_entry(
                title="凯迪仕门锁 · " + self.unique_id[-5:],
                data=self.connection | {"selected": selection},
            )
        default = list(self.candidates)
        if self.prior:
            default = [
                i
                for i in self.prior.options.get("selected", self.prior.data["selected"])
                if i in self.candidates
            ]
        return form(
            self,
            "choose",
            {vol.Required("selected", default=default): cv.multi_select(self.candidates)},
            "choose_one" if user_input is not None else None,
        )


class Preferences(LoginSteps, config_entries.OptionsFlowWithReload):
    async def async_step_signin(self, user_input=None):
        self.prior = self.config_entry
        self.initial_data = dict(self.prior.data)
        return await self.async_step_user()

    async def accept_session(self, session, found):
        if (
            not self.prior
            or self.initial_data != dict(self.prior.data)
            or self.original != dict(self.prior.options)
            or not self.matches_existing(found)
        ):
            return self.async_abort(reason="changed")
        manager = self.hass.config_entries
        manager.async_update_entry(
            self.prior, data=dict(self.prior.data) | session, options=self.updated_options()
        )
        manager.async_schedule_reload(self.prior.entry_id)
        return self.async_abort(reason="signed_in")

    async def async_step_init(self, user_input=None):
        self.values = deepcopy(dict(self.config_entry.options))
        self.original = deepcopy(self.values)
        self.start_data = dict(self.config_entry.data)
        available = {k: n for k, n, _ in locks(self.config_entry)}
        if not available:
            return self.async_abort(reason="changed")
        if len(available) == 1:
            return await self.async_step_device({"lock": next(iter(available))})
        return self.async_show_menu(
            step_id="init",
            menu_options={
                "device": "选择门锁",
                "signin": "重新登录",
                "inventory": "设备列表刷新间隔",
                "headers": "账号共享接口设置",
            },
        )

    def save(self):
        if dict(self.config_entry.options) != self.original or self.start_data != dict(
            self.config_entry.data
        ):
            return self.async_abort(reason="changed")
        return self.async_create_entry(title="", data=self.values)

    def save_lock(self, patch):
        self.values.setdefault("per_lock", {}).setdefault(self.key, {}).update(patch)
        return self.save()

    async def async_step_inventory(self, user_input=None):
        if user_input:
            self.values.update(user_input)
            return self.save()
        return form(
            self,
            "inventory",
            {vol.Required("inventory", default=self.values.get("inventory", 600)): positive(1, 86400)},
        )

    def report(self, feeds):
        return summary(getattr(self.config_entry, "runtime_data", None), self.key, feeds)

    async def async_step_check(self, user_input=None):
        if user_input:
            target = user_input["target"]
            feeds = list(NAMES) if target == "all" else [target]
            self.passed, self.outcome = await self.test_inputs(self.values, [self.key], feeds)
            return await self.async_step_results()
        return form(
            self,
            "check",
            {vol.Required("target", default="all"): vol.In({"all": "全部接口", **NAMES})},
            status=self.report(TITLES),
        )

    async def async_step_results(self, user_input=None):
        if user_input is not None:
            return await self.async_step_check()
        return form(self, "results", {vol.Optional("back", default=True): bool}, result=self.outcome)

    async def test_inputs(self, options, keys, feeds):
        return await probe(async_get_clientsession(self.hass), self.config_entry, options, keys, feeds)

    async def async_step_advanced(self, user_input=None):
        return self.async_show_menu(
            step_id="advanced",
            menu_options={
                "headers": "账号共享设置 · 四个接口",
                "local_headers": "仅此门锁 · 操作、访客、预警",
            },
        )

    async def async_step_headers(self, user_input=None):
        self.local = False
        return await self.select_feed(user_input)

    async def async_step_local_headers(self, user_input=None):
        self.local = True
        return await self.select_feed(user_input)

    async def select_feed(self, user_input):
        choices = {k: n for k, n in NAMES.items() if not self.local or k != "inventory"}
        if user_input:
            if user_input.get("feed") not in choices:
                return self.async_abort(reason="invalid")
            self.feed = user_input["feed"]
            return await self.async_step_protocol()
        return form(
            self, "local_headers" if self.local else "headers", {vol.Required("feed"): vol.In(choices)}
        )

    def layer(self, options):
        target = options
        if self.local:
            target = options.setdefault("per_lock", {}).setdefault(self.key, {})
        return target.setdefault("headers", {})

    async def async_step_inventory_params(self, user_input=None):
        return await self.async_step_protocol(user_input)

    async def async_step_action_params(self, user_input=None):
        return await self.async_step_protocol(user_input)

    async def async_step_warning_params(self, user_input=None):
        return await self.async_step_protocol(user_input)

    async def async_step_visitor_params(self, user_input=None):
        return await self.async_step_protocol(user_input)

    async def async_step_protocol(self, user_input=None):
        entry = self.config_entry
        layer = self.layer(self.values)
        current = layer.get(self.feed, {})
        account = entry.data
        base = resolved(account, self.values, self.feed) if self.local else defaults(account, self.feed)
        fields = ("ver", "phoneName", "User-Agent", "lang", "reqSource")
        if user_input is not None:
            if invalid_fields(user_input, [k for k in (*fields, "token") if user_input.get(k)]):
                return self.async_abort(reason="invalid")
            values = {k: user_input[k].strip() for k in fields if user_input.get(k)}
            if not user_input.get("clear_token"):
                token = user_input.get("token") or current.get("token")
                if token:
                    values["token"] = token.strip()
            self.reset = user_input.get("reset", False)
            if self.reset:
                values = {}
            candidate = deepcopy(self.values)
            target = self.layer(candidate)
            if values:
                target[self.feed] = values
            else:
                target.pop(self.feed, None)
            keys = [self.key] if self.local else [k for k, _, _ in locks(entry)]
            # Shared edits must test the actual shared settings, even for locks with overrides.
            trial = candidate if self.local else {"headers": candidate["headers"]}
            self.passed, self.outcome = await self.test_inputs(trial, keys, [self.feed])
            self.proposal = candidate if self.passed else None
            return await self.async_step_review()
        scope = "仅此门锁 · " + self.key[-5:] if self.local else "账号共享"
        origin = (
            "本层独立令牌"
            if current.get("token")
            else (
                "继承账号共享令牌"
                if self.local and self.values.get("headers", {}).get(self.feed, {}).get("token")
                else "账号会话"
            )
        )
        if self.local:
            status = self.report([self.feed])
        else:
            hub = getattr(entry, "runtime_data", None)
            status = "\n\n".join(
                "门锁 " + k[-5:] + " · " + summary(hub, k, [self.feed]) for k, _, _ in locks(entry)
            )

        def display(field):
            raw = str(base[field]).replace("\n", " ").replace("\r", " ").replace("`", "")
            return "`" + raw[:160] + "`"

        return form(
            self,
            self.feed + "_params",
            {vol.Optional(k, default=current.get(k, "")): str for k in fields}
            | {
                vol.Optional("token"): secret(),
                vol.Optional("clear_token", default=False): bool,
                vol.Optional("reset", default=False): bool,
            },
            scope=scope,
            origin=origin,
            version=display("ver"),
            client=display("phoneName"),
            agent=display("User-Agent"),
            language=display("lang"),
            source=display("reqSource"),
            status=status,
        )

    async def async_step_review(self, user_input=None):
        if user_input:
            if user_input["action"] == "save" and self.passed and self.proposal is not None:
                self.values = self.proposal
                return self.save()
            if user_input["action"] == "edit":
                return await self.async_step_protocol()
            return self.async_abort(reason="unchanged")
        actions = {"edit": "重新编辑", "cancel": "取消修改"}
        if self.passed:
            actions = {"save": "确认恢复默认" if self.reset else "确认保存", **actions}
        return form(
            self,
            "review",
            {vol.Required("action"): vol.In(actions)},
            result=self.outcome,
            scope=("仅此门锁" if self.local else "账号共享") + " · " + NAMES[self.feed],
            change="恢复继承值并移除本层令牌" if self.reset else "更新接口参数",
        )

    async def async_step_device(self, user_input=None):
        if user_input:
            self.key = user_input["lock"]
            self.cfg = DEFAULTS | self.values.get("per_lock", {}).get(self.key, {})
            return await self.async_step_manage()
        available = {k: n for k, n, _ in locks(self.config_entry)}
        return form(
            self,
            "device",
            {vol.Required("lock"): vol.In({k: v + " · " + k[-5:] for k, v in available.items()})},
        )

    async def async_step_manage(self, user_input=None):
        active = getattr(self.config_entry, "runtime_data", None)
        offline = not active or active.stopped or active.auth_failed
        actions = {"signin": "重新登录原账号"} if offline else {}
        return self.async_show_menu(
            step_id="manage",
            description_placeholders={"device": self.key[-5:]},
            menu_options=actions
            | {
                "members": f"成员匹配表 · {len(self.cfg['members'])} 人",
                "handle": "内门把手识别",
                "settings": "刷新频率与时区",
                "notifications": "预警、低电量与抓拍",
                "connection": "名称与连接设置",
            },
        )

    async def async_step_connection(self, user_input=None):
        return self.async_show_menu(
            step_id="connection",
            menu_options={
                "signin": "重新登录",
                "alias": "门锁显示名称",
                "check": "接口运行状态与检测",
                "advanced": "高级连接设置",
            },
        )

    async def async_step_alias(self, user_input=None):
        if user_input is not None:
            return self.save_lock({"alias": user_input.get("alias", "").strip()})
        return form(self, "alias", {vol.Optional("alias", default=self.cfg["alias"]): str})

    async def async_step_settings(self, user_input=None):
        error = None
        if user_input:
            try:
                ZoneInfo(user_input["zone"])
            except (ZoneInfoNotFoundError, ValueError):
                error = "zone"
            else:
                patch = dict(user_input)
                if "inventory" in patch:
                    self.values["inventory"] = patch.pop("inventory")
                return self.save_lock(patch)

        def req(k):
            return vol.Required(k, default=self.cfg[k])

        return form(
            self,
            "settings",
            {
                vol.Required("inventory", default=self.values.get("inventory", 600)): positive(
                    1, 86400
                ),
                req("action"): positive(1, 86400),
                req("warning"): positive(1, 86400),
                req("visitor"): positive(1, 86400),
                req("zone"): str,
                req("visits"): vol.In(
                    {"auto": "自动识别", "always": "始终轮询", "off": "关闭访客通道"}
                ),
            },
            error,
        )

    async def async_step_notifications(self, user_input=None):
        if user_input is not None:
            return self.save_lock(user_input)

        def req(k):
            return vol.Required(k, default=self.cfg[k])

        return form(
            self,
            "notifications",
            {
                req("pictures"): bool,
                req("rotation"): vol.All(vol.Coerce(int), vol.In([0, 90, 180, 270])),
                req("threshold"): positive(1, 95),
                req("low_alert"): bool,
                req("alerts"): bool,
                req("alarm_duration"): positive(1, 86400),
                req("alarm_window"): positive(1, 86400),
                req("compat"): bool,
            },
        )

    async def async_step_handle(self, user_input=None):
        if user_input:
            if invalid_fields(user_input, ("handle_name",)):
                return self.async_abort(reason="invalid")
            values = {**user_input, "handle": user_input.get("handle", "").strip()}
            if not any(owner(m["match"], self.cfg | values) == "handle" for m in self.cfg["members"]):
                return self.save_lock(values)
        return form(
            self,
            "handle",
            {
                vol.Optional("handle", default=self.cfg["handle"]): str,
                vol.Required("substring", default=self.cfg["substring"]): bool,
                vol.Required("handle_name", default=self.cfg["handle_name"]): str,
            },
            "conflict" if user_input else None,
        )

    async def async_step_members(self, user_input=None):
        if user_input:
            return await self.async_step_individual(user_input)
        return self.async_show_menu(
            step_id="members",
            menu_options={
                "table": "打开横向匹配表",
                "individual": "单独添加、编辑或删除",
                "address": "复制表格地址",
            },
        )

    def table_path(self):
        return "/kaadas-members?entry_id=" + self.config_entry.entry_id + "%2F" + self.key

    async def async_step_table(self, user_input=None):
        if user_input is not None:
            return await self.async_step_members()
        return form(self, "table", {vol.Optional("back", default=True): bool}, url=self.table_path())

    async def async_step_address(self, user_input=None):
        if user_input is not None:
            return await self.async_step_members()
        return form(self, "address", {vol.Required("url", default=self.table_path()): str})

    async def async_step_individual(self, user_input=None):
        items = self.cfg["members"]
        if user_input:
            self.member = next((m for m in items if m["id"] == user_input["member"]), {})
            return await self.async_step_member()
        choices = {"new": "＋ 新成员"}
        choices.update(
            {
                m["id"]: m["name"] + " · " + m["match"] + (" · 反馈" if m["feedback"] else " · 仅识别")
                for m in items
            }
        )
        return form(self, "individual", {vol.Required("member"): vol.In(choices)})

    async def async_step_member(self, user_input=None):
        error = None
        if user_input:
            if user_input.get("delete") and self.member:
                return await self.async_step_confirm()
            if invalid_fields(user_input, ("name", "match")):
                return self.async_abort(reason="invalid")
            key = self.member.get("id", uuid4().hex)
            others = [m for m in self.cfg["members"] if m["id"] != key]
            target = user_input["match"].strip()
            if owner(target, self.cfg) == "handle" or any(m["match"] == target for m in others):
                error = "conflict"
            else:
                added = dict(
                    user_input,
                    id=key,
                    match=target,
                    name=user_input["name"].strip(),
                    notify=user_input["feedback"] and user_input["notify"],
                )
                added.pop("delete", None)
                return self.save_lock({"members": others + [added]})
        m = self.member
        fields = {
            vol.Required("name", default=m.get("name", "")): str,
            vol.Required("match", default=m.get("match", "")): clean_header,
            vol.Required("partial", default=m.get("partial", False)): bool,
            vol.Required("feedback", default=m.get("feedback", True)): bool,
            vol.Required("notify", default=m.get("notify", False)): bool,
        }
        if m:
            fields[vol.Optional("delete", default=False)] = bool
        return form(self, "member", fields, error)

    async def async_step_confirm(self, user_input=None):
        if user_input and user_input.get("confirm"):
            return self.save_lock(
                {"members": [m for m in self.cfg["members"] if m["id"] != self.member["id"]]}
            )
        return form(
            self, "confirm", {vol.Required("confirm", default=False): bool}, name=self.member["name"]
        )
