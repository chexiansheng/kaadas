"""门迹 — a read-only household lock observer."""

from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store

from .cloud import Expired, Failure
from .const import DOMAIN, PLATFORMS
from .hub import Hub
from .upgrade import async_migrate_entry as async_migrate_entry


async def async_setup(hass, config):
    import logging

    try:
        from .members import setup_panel

        await setup_panel(hass)
    except Exception:
        logging.getLogger(__name__).warning("侧边栏注册未完成，仍可在集成选项管理成员")
    return True


def reconcile_registry(hass, entry, hub):
    registry = er.async_get(hass)
    prefix = entry.unique_id + "_"
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        uid = entity.unique_id
        legacy = entry.data.get("legacy_key")
        if legacy and uid.startswith(entry.entry_id + "_member_"):
            dev = hub.locks.get(legacy)
            if dev and not any(
                m["id"] == uid[len(entry.entry_id + "_member_") :] and m["feedback"]
                for m in dev.cfg["members"]
            ):
                registry.async_remove(entity.entity_id)
            continue
        if not uid.startswith(prefix):
            continue
        key, _, code = uid[len(prefix) :].partition("_")
        d = hub.locks.get(key)
        if d is None or (
            code.startswith("member_")
            and not any(m["id"] == code[7:] and m["feedback"] for m in d.cfg["members"])
        ):
            registry.async_remove(entity.entity_id)
    devices = dr.async_get(hass)
    for record in dr.async_entries_for_config_entry(devices, entry.entry_id):
        if any(
            domain == DOMAIN and i.startswith(prefix) and i[len(prefix) :] not in hub.locks
            for domain, i in record.identifiers
        ):
            devices.async_update_device(record.id, remove_config_entry_id=entry.entry_id)


async def async_setup_entry(hass, entry):
    hub = Hub(hass, entry)
    try:
        await hub.prepare()
    except Expired:
        raise ConfigEntryAuthFailed("请重新授权本账号") from None
    except Failure as exc:
        reason = {
            "override_auth": "绑定列表独立令牌失效，请在高级连接设置中检查",
            "denied": "云服务拒绝访问（403），请检查授权",
            "rejected": "服务未接受请求，请检查登录状态及绑定列表的独立请求头",
            "limited": "请求过于频繁（429），请稍后重试",
            "timeout": "连接超时，请检查 HA 网络",
            "transport": "连接云服务失败，请检查 HA 网络和证书",
            "http": "云服务暂时无法响应",
            "schema": "绑定列表格式异常",
            "duplicate": "绑定列表中设备标识重复，暂缓关联",
            "oversize": "返回的设备列表过大",
        }.get(str(exc), "读取失败")
        raise ConfigEntryNotReady(f"无法获取绑定设备 · {reason}") from None
    entry.runtime_data = hub
    reconcile_registry(hass, entry, hub)
    entry.async_on_unload(hub.close)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    hub.schedule()
    return True


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass, entry):
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}", private=True).async_remove()
