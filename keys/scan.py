import datetime
import json
import os
import re
import subprocess
import tempfile
from fnmatch import fnmatch
from pathlib import Path

from . import config
SECRET_NAME = re.compile(r"KEY|SECRET|TOKEN|PASSWORD|DSN|DATABASE_URL|PRIVATE")
SKIP_PREFIXES = ("NEXT_PUBLIC_", "EXPO_PUBLIC_", "VITE_", "PUBLIC_", "VERCEL_")
SKIP_NAMES = {"NODE_ENV", "TZ"}
SKIP_DIRS = {"node_modules", ".git", ".next", ".vercel", "build", "dist", "Pods", "DerivedData", ".build"}


def app_slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def is_secret_name(name):
    return bool(re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name)) and name not in SKIP_NAMES and not name.startswith(SKIP_PREFIXES)


def display_path(path):
    try: return "~/" + str(path.relative_to(Path.home()))
    except ValueError: return str(path)


def app_for(project):
    settings = config.load()
    if project in settings["apps"]: return settings["apps"][project]
    lowered = project.lower()
    for prefix, app in settings["app_prefixes"]:
        if lowered.startswith(prefix): return app
    return project


def legacy_app(service):
    for pattern, app in config.load()["legacy_keychain"]:
        if fnmatch(service, pattern): return app
    return None


def scan_local(root=None):
    root = Path(root or config.dev_root())
    found = []
    if not root.exists(): return found
    for base, dirs, files in os.walk(str(root)):
        rel_parts = Path(base).relative_to(root).parts
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        if len(rel_parts) >= 2 and rel_parts[-2:] == (".claude", "worktrees"):
            dirs[:] = []
            continue
        if not rel_parts: continue
        project = rel_parts[0]
        for filename in files:
            if not filename.startswith(".env") or any(w in filename for w in ("example", "sample", "template")):
                continue
            file_path = Path(base) / filename
            try:
                with file_path.open(encoding="utf-8", errors="replace") as handle:
                    for line in handle:
                        left = line.split("=", 1)[0].strip()
                        if left.startswith("export "): left = left[7:].strip()
                        if left and not left.startswith("#") and is_secret_name(left):
                            found.append({"env_name": left, "app": app_for(project), "project": project,
                                          "local": display_path(file_path)})
            except OSError:
                continue
    return found


def scan_legacy(runner=subprocess.run):
    if not config.load()["legacy_keychain"]: return []
    argv = ["/usr/bin/security", "dump-keychain"]
    result = runner(argv, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode:
        raise RuntimeError("%s failed: %s" % (" ".join(argv), result.stderr.strip()))
    found = []
    for match in re.finditer(r'"svce"<blob>="((?:\\.|[^"\\])*)"', result.stdout):
        svc = bytes(match.group(1), "utf-8").decode("unicode_escape")
        app = legacy_app(svc)
        if app: found.append({"env_name": svc, "app": app, "service": svc})
    return found


def _json_run(runner, argv, cwd=None):
    result = runner(argv, cwd=cwd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode: raise RuntimeError("%s failed: %s" % (" ".join(argv), result.stderr.strip()))
    return json.loads(result.stdout or "{}")


def scan_vercel(root=None, runner=subprocess.run):
    root = Path(root or config.dev_root())
    org = None
    teams = _json_run(runner, ["vercel", "teams", "ls", "--format", "json"])
    team_items = teams if isinstance(teams, list) else teams.get("teams", [])
    if team_items: org = team_items[0].get("id") or team_items[0].get("orgId")
    if not org:
        for linked in root.glob("*/.vercel/project.json"):
            try:
                org = json.loads(linked.read_text()).get("orgId")
                if org: break
            except (OSError, ValueError): pass
    projects, next_value = [], None
    while True:
        argv = ["vercel", "project", "ls", "--format", "json"]
        if next_value is not None: argv += ["--next", str(next_value)]
        page = _json_run(runner, argv)
        projects.extend(page if isinstance(page, list) else page.get("projects", []))
        next_value = page.get("pagination", {}).get("next") if isinstance(page, dict) else None
        if next_value is None: break
    found = []
    for project in projects:
        pname, pid = project.get("name"), project.get("id") or project.get("projectId")
        if not pname or not pid: continue
        with tempfile.TemporaryDirectory() as tmp:
            vercel_dir = Path(tmp) / ".vercel"; vercel_dir.mkdir()
            (vercel_dir / "project.json").write_text(json.dumps({"orgId": org, "projectId": pid, "projectName": pname}))
            payload = _json_run(runner, ["vercel", "env", "ls", "--format", "json", "--cwd", tmp])
        envs = payload if isinstance(payload, list) else payload.get("envs", payload.get("environmentVariables", []))
        for raw in envs:
            key = raw.get("key")
            if not key or not is_secret_name(key): continue
            target = raw.get("target", [])
            if isinstance(target, str): target = [target]
            timestamp = raw.get("updatedAt")
            updated = datetime.datetime.fromtimestamp(timestamp / 1000, datetime.timezone.utc).date().isoformat() if isinstance(timestamp, (int, float)) else None
            found.append({"env_name": key, "app": app_for(pname), "project": pname, "project_id": pid,
                          "targets": list(target), "type": raw.get("type", "encrypted"), "updated_at": updated,
                          "managed": raw.get("configurationId") is not None})
    return org, found


def merge(data, local_items, legacy_items, vercel_items, vercel_scanned=True, in_vault=lambda name: False):
    """Each scan is the source of truth for where a key lives: sources that are gone are dropped. A key no scan
    finds any more is removed, unless it is in the vault. User fields (note, interval, a set rotated_at) stay."""
    grouped = {}
    all_items = [("local", x) for x in local_items] + [("legacy", x) for x in legacy_items] + [("vercel", x) for x in vercel_items]
    apps_by_env = {}
    for _, item in all_items: apps_by_env.setdefault(item["env_name"], set()).add(item["app"])
    for source, item in all_items:
        name = item["env_name"] if len(apps_by_env[item["env_name"]]) == 1 else item["env_name"] + "." + app_slug(item["app"])
        bucket = grouped.setdefault(name, {"name": name, "env_name": item["env_name"], "app": item["app"], "local": [], "vercel": [], "legacy": None})
        if source == "local" and item["local"] not in bucket["local"]: bucket["local"].append(item["local"])
        elif source == "legacy": bucket["legacy"] = {"service": item["service"]}
        elif source == "vercel": bucket["vercel"].append(item)
    keys = data.setdefault("keys", {})
    new_count = 0
    for name, group in grouped.items():
        old = keys.get(name, {})
        if not old: new_count += 1
        vercel = {}
        for existing in (group["vercel"] if vercel_scanned else old.get("vercel", []) + group["vercel"]):
            project = existing.get("project")
            if not project: continue
            v = vercel.setdefault(project, {k: existing.get(k) for k in ("project", "project_id", "type", "updated_at")})
            v["targets"] = sorted(set(v.get("targets", [])) | set(existing.get("targets", [])))
            if existing.get("updated_at") and (not v.get("updated_at") or existing["updated_at"] > v["updated_at"]): v["updated_at"] = existing["updated_at"]
        latest = max([v.get("updated_at") for v in vercel.values() if v.get("updated_at")] or [None])
        note = old.get("note", "")
        if not note and any(x.get("managed") for x in group["vercel"]): note = "managed by a Vercel integration"
        entry = {"name": name, "env_name": group["env_name"], "app": group["app"], "vercel": sorted(vercel.values(), key=lambda x: x["project"]),
                 "local": sorted(set(group["local"])), "keychain_legacy": group["legacy"],
                 "rotated_at": old.get("rotated_at") if old.get("rotated_at_source") == "set" else (latest or old.get("rotated_at")),
                 "rotated_at_source": "set" if old.get("rotated_at_source") == "set" else ("vercel" if latest else old.get("rotated_at_source")),
                 "rotate_every_days": old.get("rotate_every_days", 90), "in_vault": old.get("in_vault", False), "note": note}
        keys[name] = entry
    for name in [n for n in keys if n not in grouped]:
        entry = keys[name]
        if not vercel_scanned and entry.get("vercel"): continue
        if in_vault(name):
            entry.update({"local": [], "keychain_legacy": None, "vercel": [] if vercel_scanned else entry.get("vercel", [])})
        else:
            del keys[name]
    return new_count
