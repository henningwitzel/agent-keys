import os
import json
from pathlib import Path

DEFAULTS = {"keychain_service": "keys-vault", "dev_root": "~/Development", "apps": {},
            "app_prefixes": [], "live_apps": [], "legacy_keychain": [],
            "launch_agent_label": "local.keys.serve", "port": 7777}


def home():
    return Path(os.environ.get("KEYS_HOME", "~/.config/keys")).expanduser()

def load():
    result = dict(DEFAULTS)
    try: raw = json.loads((home() / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError): raw = {}
    if not isinstance(raw, dict): raw = {}
    for name in ("keychain_service", "dev_root", "launch_agent_label"):
        if isinstance(raw.get(name), str) and raw[name]: result[name] = raw[name]
    if isinstance(raw.get("port"), int) and 0 < raw["port"] < 65536: result["port"] = raw["port"]
    if isinstance(raw.get("apps"), dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in raw["apps"].items()): result["apps"] = raw["apps"]
    if isinstance(raw.get("live_apps"), list) and all(isinstance(x, str) for x in raw["live_apps"]): result["live_apps"] = raw["live_apps"]
    for name in ("app_prefixes", "legacy_keychain"):
        value = raw.get(name)
        if isinstance(value, list) and all(isinstance(x, list) and len(x) == 2 and all(isinstance(y, str) for y in x) for x in value): result[name] = value
    return result


def dev_root():
    return Path(os.environ.get("KEYS_DEV_ROOT", load()["dev_root"])).expanduser()


def service():
    return os.environ.get("KEYS_KEYCHAIN_SERVICE", load()["keychain_service"])

def port():
    return load()["port"]
