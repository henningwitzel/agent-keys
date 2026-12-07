import datetime
import json
import os
import tempfile

from .config import home


def path():
    return home() / "index.json"


def empty():
    return {"version": 1, "keys": {}}


def load():
    try:
        with path().open(encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("keys"), dict):
            raise ValueError("unsupported index format")
        return data
    except FileNotFoundError:
        return empty()


def save(data):
    directory = home()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(str(directory), 0o700)
    fd, temporary = tempfile.mkstemp(prefix=".index.", dir=str(directory), text=True)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, str(path()))
        os.chmod(str(path()), 0o600)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def age_days(entry, today=None):
    if not entry.get("rotated_at"):
        return None
    today = today or datetime.date.today()
    try:
        return (today - datetime.date.fromisoformat(entry["rotated_at"])).days
    except (TypeError, ValueError):
        return None


def status(entry, today=None):
    age = age_days(entry, today)
    every = entry.get("rotate_every_days", 90)
    if age is None or age > every:
        return "red"
    if age > every - 14:
        return "amber"
    return "green"


def refresh_vault(data, store):
    for name, entry in data.get("keys", {}).items():
        entry["in_vault"] = bool(store.has_value(name))
    return data
