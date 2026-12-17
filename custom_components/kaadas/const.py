DOMAIN = "kaadas"
PLATFORMS = ("sensor", "binary_sensor", "event", "image", "alarm_control_panel")
DEFAULTS = {
    "inventory": 600,
    "action": 5,
    "visitor": 10,
    "warning": 5,
    "alarm_duration": 60,
    "alarm_window": 600,
    "threshold": 20,
    "rotation": 90,
    "zone": "Asia/Shanghai",
    "alerts": True,
    "handle": "编号106",
    "handle_name": "内门把手",
    "substring": False,
    "compat": False,
    "visits": "auto",
    "members": [],
    "low_alert": False,
    "pictures": True,
    "alias": "",
}
STREAMS = ("action", "visitor", "warning")
