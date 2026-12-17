# 凯迪仕门锁
# Copyright (C) 2026 CH.e <chhomenas@qq.com>

"""Admin-only per-device editor. No account data in JSON."""

import hashlib
import json
from pathlib import Path
from uuid import uuid4

from aiohttp import web
from homeassistant.components import panel_custom
from homeassistant.components.http import KEY_HASS_USER, HomeAssistantView, StaticPathConfig

from .const import DEFAULTS, DOMAIN
from .journal import owner
from .saved import locks


def revision(members):
    return hashlib.sha256(json.dumps(members, sort_keys=True).encode()).hexdigest()


def rules(items, config):
    if not isinstance(items, list) or len(items) > 500:
        raise ValueError
    valid = {x["id"] for x in config["members"]}
    result = []
    for data in items:
        if not isinstance(data, dict):
            raise ValueError
        id_ = data.get("id")
        if id_ is None:
            id_ = uuid4().hex
        elif not isinstance(id_, str) or id_ not in valid:
            raise ValueError
        valid.discard(id_)
        row = {"id": id_}
        for k in ("match", "name"):
            val = data.get(k)
            if not isinstance(val, str) or not 0 < len(val.strip()) <= 100:
                raise ValueError
            row[k] = val.strip()
        for k in ("feedback", "notify", "partial"):
            if not isinstance(data.get(k), bool):
                raise ValueError
            row[k] = data[k]
        if owner(row["match"], config) == "handle" or any(x["match"] == row["match"] for x in result):
            raise ValueError
        row["notify"] &= row["feedback"]
        result.append(row)
    return result


class RulesView(HomeAssistantView):
    url = "/api/kaadas/rules"
    name = "api:kaadas:rules"
    requires_auth = True

    def __init__(self, hass):
        self.hass = hass

    def targets(self, request):
        if not request[KEY_HASS_USER].is_admin:
            raise web.HTTPForbidden()
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            for key, name, cfg in locks(entry):
                yield entry, key, name, cfg

    async def get(self, request):
        listings = []
        for entry, key, name, cfg in self.targets(request):
            rows = cfg["members"]
            listings.append(
                {
                    "key": entry.entry_id + "/" + key,
                    "title": name + " · " + key[-5:],
                    "rows": rows,
                    "revision": revision(rows),
                }
            )
        return web.json_response(listings, headers={"Cache-Control": "no-store"})

    async def post(self, request):
        if not request[KEY_HASS_USER].is_admin:
            raise web.HTTPForbidden()
        data = await request.json()
        if not isinstance(data, dict):
            raise web.HTTPBadRequest()
        for entry, key, name, cfg in self.targets(request):
            if entry.entry_id + "/" + key != data.get("key"):
                continue
            settings = dict(entry.options.get("per_lock", {}))
            config = DEFAULTS | settings.get(key, {})
            if revision(config["members"]) != data.get("revision"):
                raise web.HTTPConflict()
            try:
                edited = rules(data.get("rows"), config)
            except ValueError:
                raise web.HTTPBadRequest()
            settings[key] = settings.get(key, {}) | {"members": edited}
            self.hass.config_entries.async_update_entry(
                entry, options=dict(entry.options) | {"per_lock": settings}
            )
            if getattr(entry, "runtime_data", None) and not await self.hass.config_entries.async_reload(
                entry.entry_id
            ):
                raise web.HTTPServiceUnavailable()
            return web.json_response({"saved": True, "revision": revision(edited), "rows": edited})
        raise web.HTTPNotFound()


async def setup_panel(hass):
    url = "/kaadas-members-static/editor-v2b2.js"
    hass.http.register_view(RulesView(hass))
    await hass.http.async_register_static_paths(
        [StaticPathConfig(url, str(Path(__file__).with_name("editor.js")), False)]
    )
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path="kaadas-members",
        webcomponent_name="kaadas-members-panel",
        sidebar_title="凯迪仕成员",
        sidebar_icon="mdi:account-multiple-outline",
        module_url=url,
        require_admin=True,
    )
