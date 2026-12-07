import argparse
import datetime
import getpass
import json
import os
import subprocess
import sys

from . import index as index_mod
from . import config, scan, usage
from .push import push_entry
from .server import make_server, rows
from .store import Store


class CliError(Exception):
    def __init__(self, message, code=1): self.message, self.code = message, code


def _local_project(path):
    try: return os.path.relpath(os.path.expanduser(path), str(config.dev_root())).split(os.sep)[0]
    except ValueError: return os.path.basename(os.path.dirname(path))


def matches_project(entry, project):
    app = scan.app_slug(entry.get("app", ""))
    if app in (scan.app_slug(project), scan.app_slug(scan.app_for(project))): return True
    if any(v.get("project") == project for v in entry.get("vercel", [])): return True
    return any(_local_project(p) == project for p in entry.get("local", []))


def resolve(data, query, project=None):
    keys = data.get("keys", {})
    if query in keys: return keys[query]
    candidates = [e for e in keys.values() if e.get("env_name") == query]
    if len(candidates) == 1: return candidates[0]
    relevant = [e for e in candidates if project and matches_project(e, project)]
    if len(relevant) == 1: return relevant[0]
    if candidates: raise CliError("%s is ambiguous; candidates: %s" % (query, ", ".join(sorted(e["name"] for e in candidates))), 2)
    raise CliError("unknown key %s" % query, 2)


def get_checked(store, entry, requested):
    value = store.get_value(entry["name"])
    if value is None: raise CliError("%s is not in the vault yet — run: keys set %s" % (requested, requested))
    return value


def parser():
    p = argparse.ArgumentParser(prog="keys"); sub = p.add_subparsers(dest="command", required=True)
    g=sub.add_parser("get"); g.add_argument("name")
    r=sub.add_parser("run"); r.add_argument("--project"); r.add_argument("argv", nargs=argparse.REMAINDER)
    s=sub.add_parser("set"); s.add_argument("name"); s.add_argument("--from-clipboard", action="store_true"); s.add_argument("--app"); s.add_argument("--note"); s.add_argument("--every", type=int)
    pu=sub.add_parser("push"); pu.add_argument("name"); pu.add_argument("--dry-run", action="store_true")
    l=sub.add_parser("list"); l.add_argument("--json", action="store_true")
    se=sub.add_parser("serve"); se.add_argument("--port", type=int)
    sc=sub.add_parser("scan"); sc.add_argument("--no-vercel", action="store_true")
    return p


def main(argv=None, store=None, runner=subprocess.run):
    args = parser().parse_args(argv); store = store or Store(); data = index_mod.load()
    try:
        if args.command == "get":
            entry=resolve(data,args.name,usage.current_project()); value=get_checked(store,entry,args.name); usage.log(entry["name"],"get"); sys.stdout.write(value+"\n")
        elif args.command == "run":
            command=args.argv[1:] if args.argv[:1]==["--"] else args.argv
            if not command: raise CliError("run requires a command",2)
            project=args.project or usage.current_project(); env=os.environ.copy()
            for entry in data["keys"].values():
                if matches_project(entry,project):
                    value=store.get_value(entry["name"])
                    if value is None: print("warning: %s is not in vault"%entry["name"],file=sys.stderr); continue
                    env[entry["env_name"]]=value; usage.log(entry["name"],"run",project)
            return subprocess.run(command,env=env).returncode
        elif args.command == "set":
            value=None
            try:
                if args.from_clipboard: value=runner(["pbpaste"],text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE).stdout
                else: value=getpass.getpass("Value: ")
                if not value: raise CliError("refusing empty value",2)
                store.set_value(args.name,value)
            finally:
                if args.from_clipboard: runner(["pbcopy"],input="",text=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            entry=data["keys"].setdefault(args.name,{"name":args.name,"env_name":args.name,"app":args.app or "Unassigned","vercel":[],"local":[],"keychain_legacy":None,"note":"","rotate_every_days":90})
            if args.app: entry["app"]=args.app
            if args.note is not None: entry["note"]=args.note
            if args.every is not None: entry["rotate_every_days"]=args.every
            entry.update({"rotated_at":datetime.date.today().isoformat(),"rotated_at_source":"set","in_vault":True}); index_mod.save(data); print("stored %s"%args.name)
        elif args.command == "push":
            entry=resolve(data,args.name,usage.current_project())
            if args.dry_run: value=""
            else: value=get_checked(store,entry,args.name)
            failed=False
            for ok,line in push_entry(entry,value,data.get("vercel_org_id"),args.dry_run,runner):
                print(line,file=sys.stdout if ok else sys.stderr); failed = failed or not ok
            if not args.dry_run: usage.log(entry["name"],"push")
            if failed: return 1
        elif args.command == "list":
            result=rows(data,store)
            if args.json: print(json.dumps(result,indent=2))
            else:
                for item in result: print("%-32s %-20s %-6s %-12s %4d  %s"%(item["name"],item["app"],"—" if item["age"] is None else str(item["age"])+"d",item["status"] if item["in_vault"] else item["status"]+"/missing",item["uses"],item["last_use"] or "—"))
        elif args.command == "serve":
            server=make_server(store,args.port); print("http://127.0.0.1:%s/"%server.server_port,flush=True); server.serve_forever()
        elif args.command == "scan":
            local=scan.scan_local(); legacy=scan.scan_legacy(runner); org,vercel=(None,[]) if args.no_vercel else scan.scan_vercel(runner=runner)
            if org: data["vercel_org_id"]=org
            new=scan.merge(data,local,legacy,vercel,vercel_scanned=not args.no_vercel,in_vault=store.has_value); index_mod.save(data); missing=sum(not store.has_value(n) for n in data["keys"])
            print("local %d · keychain %d · vercel %d · new %d · total %d · not-in-vault %d"%(len(local),len(legacy),len(vercel),new,len(data["keys"]),missing))
    except CliError as exc:
        print(exc.message,file=sys.stderr); return exc.code
    except (RuntimeError, OSError, ValueError) as exc:
        print(str(exc),file=sys.stderr); return 1
    return 0
