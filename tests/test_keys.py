import contextlib
import datetime
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from keys import config, index, scan, usage
from keys.cli import main, resolve
from keys.push import push_entry
from keys.server import handler_factory
from keys.store import Store

DUMMY = "dummy-not-a-secret-123"


class FakeStore:
    def __init__(self, values=None): self.values = values or {}
    def has_value(self, name): return name in self.values
    def get_value(self, name): return self.values.get(name)
    def set_value(self, name, value): self.values[name] = value


class TempCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.old = os.environ.get("KEYS_HOME")
        os.environ["KEYS_HOME"] = self.tmp.name
    def tearDown(self):
        if self.old is None: os.environ.pop("KEYS_HOME", None)
        else: os.environ["KEYS_HOME"] = self.old
        self.tmp.cleanup()


class ConfigTests(TempCase):
    def write_config(self, value):
        (Path(self.tmp.name) / "config.json").write_text(json.dumps(value))

    def test_defaults_without_file_and_environment_overrides(self):
        self.assertEqual(config.load(), config.DEFAULTS)
        self.assertEqual(config.service(), "keys-vault")
        self.assertEqual(config.dev_root(), Path("~/Development").expanduser())
        self.assertEqual(config.port(), 7777)
        with mock.patch.dict(os.environ, {"KEYS_KEYCHAIN_SERVICE": "override", "KEYS_DEV_ROOT": self.tmp.name}):
            self.assertEqual(config.service(), "override")
            self.assertEqual(config.dev_root(), Path(self.tmp.name))

    def test_scan_mappings_come_from_config(self):
        self.write_config({"apps": {"exact": "Exact App"}, "app_prefixes": [["demo-", "Demo"]],
                           "live_apps": ["Exact App"], "legacy_keychain": [["old-*", "Legacy"]]})
        self.assertEqual(scan.app_for("exact"), "Exact App")
        self.assertEqual(scan.app_for("demo-one"), "Demo")
        self.assertEqual(scan.legacy_app("old-token"), "Legacy")
        self.assertIsNone(scan.legacy_app("other"))
        self.assertEqual(config.load()["live_apps"], ["Exact App"])


class IndexTests(TempCase):
    def test_atomic_permissions_and_status(self):
        data={"version":1,"keys":{"A":{"rotated_at":"2026-01-01","rotate_every_days":90}}}; index.save(data)
        self.assertEqual(os.stat(index.path()).st_mode & 0o777, 0o600)
        self.assertEqual(index.status(data["keys"]["A"], datetime.date(2026,3,20)), "amber")
        self.assertEqual(index.status(data["keys"]["A"], datetime.date(2026,4,2)), "red")
        self.assertEqual(index.status({"rotate_every_days":90}), "red")

    def test_merge_collision_and_preserves_user_fields(self):
        data={"version":1,"keys":{"TOKEN.alpha":{"name":"TOKEN.alpha","env_name":"TOKEN","app":"Alpha","local":[],"vercel":[],"note":"mine","rotate_every_days":30,"rotated_at":"2026-01-02","rotated_at_source":"set"}}}
        scan.merge(data,[{"env_name":"TOKEN","app":"Alpha","project":"a","local":"~/Development/a/.env"},{"env_name":"TOKEN","app":"Beta App","project":"b","local":"~/Development/b/.env"}],[],[])
        self.assertIn("TOKEN.beta-app",data["keys"]); self.assertEqual(data["keys"]["TOKEN.alpha"]["note"],"mine")
        self.assertEqual(data["keys"]["TOKEN.alpha"]["rotated_at"],"2026-01-02")


class UsageAndCliTests(TempCase):
    @mock.patch("keys.usage.current_project", return_value="repo")
    @mock.patch("keys.usage.caller", return_value="test")
    def test_log_has_no_value(self, *_):
        usage.log("TOKEN","get"); text=usage.usage_path().read_text(); self.assertNotIn(DUMMY,text)
        self.assertEqual(json.loads(text)["key"],"TOKEN")

    def test_resolution_and_get(self):
        data={"version":1,"keys":{"X.a":{"name":"X.a","env_name":"X","app":"A","local":[],"vercel":[]},"X.b":{"name":"X.b","env_name":"X","app":"B","local":[],"vercel":[]}}}
        self.assertEqual(resolve(data,"X.a")["name"],"X.a")
        with self.assertRaises(Exception): resolve(data,"X")
        index.save({"version":1,"keys":{"A":{"name":"A","env_name":"A","app":"App","local":[],"vercel":[]}}})
        out=io.StringIO()
        with mock.patch("keys.usage.log"), mock.patch("keys.usage.current_project",return_value="x"), contextlib.redirect_stdout(out):
            self.assertEqual(main(["get","A"],FakeStore({"A":DUMMY})),0)
        self.assertEqual(out.getvalue(),DUMMY+"\n")

    def test_run_builds_env_without_argv_secret(self):
        index.save({"version":1,"keys":{"A":{"name":"A","env_name":"TOKEN","app":"App","local":["~/Development/proj/.env"],"vercel":[]}}})
        seen={}
        def fake_run(argv,env=None,**kwargs): seen.update({"argv":argv,"env":env}); return subprocess.CompletedProcess(argv,7)
        with mock.patch("keys.cli.subprocess.run",side_effect=fake_run), mock.patch("keys.usage.log"), mock.patch("keys.usage.current_project",return_value="proj"):
            self.assertEqual(main(["run","--","tool","arg"],FakeStore({"A":DUMMY})),7)
        self.assertNotIn(DUMMY,seen["argv"]); self.assertEqual(seen["env"]["TOKEN"],DUMMY)


class ScanPushTests(TempCase):
    def test_env_names_only_and_skip(self):
        root=Path(self.tmp.name)/"dev"; (root/"app").mkdir(parents=True)
        (root/"app"/".env.local").write_text("export SECRET=%s\nNEXT_PUBLIC_X=visible\n"%DUMMY)
        items=scan.scan_local(root); self.assertEqual([x["env_name"] for x in items],["SECRET"])
        data={"version":1,"keys":{}}; scan.merge(data,items,[],[]); self.assertNotIn(DUMMY,json.dumps(data))

    def test_vercel_drops_value(self):
        calls=[]
        def runner(argv,**kwargs):
            calls.append(argv)
            if argv[1:3]==["teams","ls"]: payload=[{"id":"team"}]
            elif argv[1:3]==["project","ls"]: payload={"projects":[{"name":"app","id":"p1"}],"pagination":{"next":None}}
            else: payload={"envs":[{"key":"SECRET","target":["production"],"type":"sensitive","updatedAt":1000,"configurationId":None,"value":DUMMY}]}
            return subprocess.CompletedProcess(argv,0,json.dumps(payload),"")
        org,items=scan.scan_vercel(Path(self.tmp.name),runner); self.assertEqual(org,"team"); self.assertNotIn(DUMMY,json.dumps(items))

    def test_push_stdin_not_argv_and_sensitive(self):
        seen=[]
        def runner(argv,**kwargs): seen.append((argv,kwargs["input"])); return subprocess.CompletedProcess(argv,0,"","")
        entry={"env_name":"TOKEN","vercel":[{"project":"p","project_id":"id","targets":["production"],"type":"sensitive"}]}
        push_entry(entry,DUMMY,"org",False,runner); self.assertNotIn(DUMMY,seen[0][0]); self.assertIn("--sensitive",seen[0][0]); self.assertEqual(seen[0][1],DUMMY+"\n")

    def test_keychain_set_uses_stdin_only(self):
        seen={}
        def runner(argv,**kwargs): seen.update({"argv":argv,"input":kwargs.get("input")}); return subprocess.CompletedProcess(argv,0,"","")
        Store(runner=runner,service_name="test").set_value("A",DUMMY)
        self.assertNotIn(DUMMY,seen["argv"]); self.assertIn(DUMMY,seen["input"])


class ServerTests(TempCase):
    class Socket:
        def __init__(self, request): self.input=io.BytesIO(request); self.output=io.BytesIO()
        def makefile(self, mode, buffering=None): return self.input if "r" in mode else self.output
        def sendall(self, data): self.output.write(data)
        def close(self): pass

    class Server:
        server_port=7777

    def request(self, path, host):
        raw=("GET %s HTTP/1.1\r\nHost: %s\r\n\r\n"%(path,host)).encode()
        sock=self.Socket(raw); handler_factory(FakeStore({"A":DUMMY}))(sock,("127.0.0.1",1),self.Server())
        return sock.output.getvalue()

    def test_metadata_only_routes_and_host(self):
        index.save({"version":1,"keys":{"A":{"name":"A","env_name":"A","app":"App","local":[],"vercel":[],"note":""}}})
        body=self.request("/api/keys","127.0.0.1:7777"); self.assertIn(b" 200 ",body); self.assertNotIn(DUMMY.encode(),body); self.assertNotIn(b'"value"',body)
        self.assertIn(b" 404 ",self.request("/nope","127.0.0.1:7777"))
        self.assertIn(b" 403 ",self.request("/","evil.test"))


@unittest.skipIf(os.environ.get("KEYS_SKIP_KEYCHAIN") == "1", "real Keychain disabled")
class KeychainIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.store=Store(service_name="keys-vault-test"); cls.names=["keys-integration-basic","keys-integration-quoted"]
    def tearDown(self):
        for name in self.names: self.store.delete_value(name)
    def test_round_trips(self):
        values=[DUMMY,'quotes " slash \\ and spaces']
        for name,value in zip(self.names,values): self.store.set_value(name,value); self.assertEqual(self.store.get_value(name),value)


if __name__ == "__main__": unittest.main()


class ProjectMatchTests(TempCase):
    def test_repo_dir_maps_to_vercel_only_app_key(self):
        from keys.cli import matches_project
        (Path(self.tmp.name) / "config.json").write_text(json.dumps({"apps": {"alias": "Example App"}}))
        entry = {"app": "Example App", "vercel": [{"project": "example-project"}], "local": []}
        self.assertTrue(matches_project(entry, "alias"))
        nested = {"app": "X", "vercel": [], "local": [str(config.dev_root() / "nested" / "apps/web/.env.local")]}
        self.assertTrue(matches_project(nested, "nested"))
        self.assertFalse(matches_project(nested, "web"))


class AppMappingTests(TempCase):
    def test_prefixes(self):
        (Path(self.tmp.name) / "config.json").write_text(json.dumps({"app_prefixes": [["demo-", "Demo App"]]}))
        self.assertEqual(scan.app_for("demo-numbers"), "Demo App")
        self.assertEqual(scan.app_for("payload-test"), "payload-test")


class AttentionTests(TempCase):
    def item(self, **kw):
        base = {"rotate_every_days": 90, "age": 10, "status": "green", "in_vault": True, "app": "Example App",
                "env_name": "EXAMPLE_API_KEY", "production": True, "keychain_legacy": None}
        base.update(kw); return base

    def test_levels(self):
        from keys.server import attention
        self.assertIsNone(attention(self.item()))
        self.assertEqual(attention(self.item(status="red", age=120))["level"], "red")
        self.assertEqual(attention(self.item(status="amber", age=80))["reason"], "Rotate in 10 days")
        self.assertEqual(attention(self.item(in_vault=False))["reason"], "Store in vault")
        self.assertEqual(attention(self.item(in_vault=False, status="red"))["level"], "red")
        self.assertIsNone(attention(self.item(in_vault=False, env_name="APP_URL")))
        (Path(self.tmp.name) / "config.json").write_text(json.dumps({"live_apps": ["Other App"]}))
        self.assertIsNone(attention(self.item(in_vault=False)))


class PortTests(unittest.TestCase):
    def test_explicit_busy_port_fails(self):
        from keys.server import make_server
        def fake_server(address, handler):
            self.assertEqual(address, ("127.0.0.1", 1234))
            raise OSError("busy")
        with mock.patch("keys.server.ThreadingHTTPServer", side_effect=fake_server):
            with self.assertRaises(OSError): make_server(FakeStore(), 1234)


class PruneTests(unittest.TestCase):
    def test_gone_sources_dropped_vault_keys_kept(self):
        v = lambda p: {"env_name": "OLD_KEY", "app": "A", "project": p, "project_id": "x", "targets": ["production"], "type": "sensitive", "updated_at": "2026-01-01", "managed": False}
        data = {"version": 1, "keys": {}}
        scan.merge(data, [], [], [v("old"), v("new")])
        scan.merge(data, [], [], [v("new")])
        self.assertEqual([x["project"] for x in data["keys"]["OLD_KEY"]["vercel"]], ["new"])
        data["keys"]["GONE"] = {"name": "GONE", "vercel": [], "local": []}
        data["keys"]["KEPT"] = {"name": "KEPT", "vercel": [], "local": ["~/Development/a/.env"]}
        scan.merge(data, [], [], [v("new")], in_vault=lambda n: n == "KEPT")
        self.assertNotIn("GONE", data["keys"]); self.assertEqual(data["keys"]["KEPT"]["local"], [])

    def test_no_vercel_scan_keeps_vercel_sources(self):
        data = {"version": 1, "keys": {"V": {"name": "V", "vercel": [{"project": "p", "targets": ["production"]}], "local": []}}}
        scan.merge(data, [], [], [], vercel_scanned=False)
        self.assertIn("V", data["keys"])
