import datetime
import json
import os
import subprocess

from .config import home


def usage_path():
    return home() / "usage.log"


def current_project(cwd=None):
    cwd = cwd or os.getcwd()
    result = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    root = result.stdout.strip() if result.returncode == 0 else cwd
    return os.path.basename(os.path.abspath(root))


def caller():
    session = os.environ.get("CLAUDE_SESSION") or os.environ.get("CLAUDE_CODE_SESSION_ID")
    if session:
        return session
    result = subprocess.run(["ps", "-o", "comm=", "-p", str(os.getppid())], text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return result.stdout.strip() or "unknown"


def log(name, command, project=None):
    directory = home()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(str(directory), 0o700)
    record = {"time": datetime.datetime.now(datetime.timezone.utc).isoformat(), "key": name,
              "project": project or current_project(), "caller": caller(), "command": command}
    fd = os.open(str(usage_path()), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, (json.dumps(record, separators=(",", ":")) + "\n").encode("utf-8"))
    finally:
        os.close(fd)


def read():
    records = []
    try:
        with usage_path().open(encoding="utf-8") as handle:
            for line in handle:
                try:
                    item = json.loads(line)
                    if isinstance(item, dict):
                        records.append(item)
                except (ValueError, TypeError):
                    continue
    except FileNotFoundError:
        pass
    return records


def summarize(records):
    result = {}
    for item in records:
        name = item.get("key")
        if not name:
            continue
        summary = result.setdefault(name, {"uses": 0, "last_use": None, "last_project": None})
        summary["uses"] += 1
        if not summary["last_use"] or item.get("time", "") > summary["last_use"]:
            summary["last_use"] = item.get("time")
            summary["last_project"] = item.get("project")
    return result
