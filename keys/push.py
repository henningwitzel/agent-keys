import json
import subprocess
import tempfile
from pathlib import Path


def push_entry(entry, value, org_id, dry_run=False, runner=subprocess.run):
    results = []
    for remote in entry.get("vercel", []):
        for target in remote.get("targets", []):
            label = "%s/%s" % (remote.get("project"), target)
            if dry_run:
                results.append((True, "%s: would update" % label))
                continue
            with tempfile.TemporaryDirectory() as tmp:
                linked = Path(tmp) / ".vercel"; linked.mkdir()
                (linked / "project.json").write_text(json.dumps({"orgId": org_id, "projectId": remote.get("project_id"), "projectName": remote.get("project")}))
                argv = ["vercel", "env", "add", entry["env_name"], target, "--force", "--yes"]
                if remote.get("type") == "sensitive": argv.append("--sensitive")
                argv += ["--cwd", tmp]
                completed = runner(argv, input=value + "\n", text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if completed.returncode == 0: results.append((True, "%s: updated" % label))
            else:
                safe = (completed.stderr or "unknown error").replace(value, "[redacted]").strip()
                results.append((False, "%s: failed: %s" % (label, safe)))
    return results
