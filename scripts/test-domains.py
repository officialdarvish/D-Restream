"""Host domain manager tests; temp files only, no DNS, ACME, Docker or nginx writes."""
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest
from unittest import mock

spec = importlib.util.spec_from_file_location("domains", Path(__file__).with_name("domains.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

HOST = "alias.example.org"
TARGET = "main.example.org"
OTHER = "new.example.org"

class DomainTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        for key in ("AVAILABLE", "ENABLED", "CERTS", "RENEWALS", "ACME", "PRIMARY", "NODE"):
            path = root / key
            if key not in ("PRIMARY", "NODE"):
                path.mkdir()
            patch = mock.patch.object(m, key, path)
            patch.start()
            self.addCleanup(patch.stop)
        for key in ("reload", "probe", "require_dns", "conflict"):
            patch = mock.patch.object(m, key)
            setattr(self, key, patch.start())
            self.addCleanup(patch.stop)
        patch = mock.patch.object(m, "certificate", return_value=True)
        self.cert = patch.start()
        self.addCleanup(patch.stop)

    def test_validation(self):
        self.assertEqual(m.name(" ExAmPle.org. "), "example.org")
        for value in ("https://example.org", "*.example.org", "x..org", "-x.org",
                      "example.org;return", "x.org\nserver", "a"*64+".org", "127.0.0.1"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                m.name(value)

    def test_add_block_unblock_remove_retains_certificate(self):
        m.add(HOST, TARGET)
        self.assertEqual(m.record(HOST), (TARGET, "active", True))
        self.probe.assert_called_with(HOST, 308, TARGET)
        a,e = m.paths(HOST)
        cert = m.CERTS / (m.PREFIX + HOST)
        cert.mkdir()
        (cert/"fullchain.pem").write_text("fixture")
        m.change(HOST, TARGET, "blocked")
        self.assertEqual(m.record(HOST), (TARGET, "blocked", True))
        self.assertIn("return 403;", a.read_text())
        self.probe.assert_called_with(HOST, 403, TARGET)
        m.change(HOST, TARGET, "active")
        m.remove(HOST)
        self.assertFalse(a.exists())
        self.assertFalse(e.is_symlink())
        self.assertTrue((cert/"fullchain.pem").exists())

    def test_add_issues_only_dedicated_lineage(self):
        self.cert.side_effect = [False, True]
        with mock.patch.object(m, "run") as run:
            m.add(HOST, TARGET)
        args = run.call_args.args
        self.assertEqual(args[:2], ("certbot", "certonly"))
        self.assertIn(m.PREFIX+HOST, args)
        self.assertEqual(m.record(HOST), (TARGET,"active",True))

    def test_add_failure_restores_files(self):
        self.probe.side_effect = [None, RuntimeError("TLS")]
        with self.assertRaises(RuntimeError):
            m.add(HOST, TARGET)
        a,e = m.paths(HOST)
        self.assertFalse(m.present(a))
        self.assertFalse(m.present(e))
        self.assertEqual(self.reload.call_count, 2)

    def test_block_failure_restores_active(self):
        m.add(HOST,TARGET)
        self.probe.side_effect = RuntimeError("TLS")
        with self.assertRaises(RuntimeError):
            m.change(HOST,TARGET,"blocked")
        self.assertEqual(m.record(HOST),(TARGET,"active",True))

    def test_remove_failure_restores_link(self):
        m.add(HOST,TARGET)
        self.reload.side_effect = [RuntimeError("reload"),None]
        with self.assertRaises(RuntimeError):
            m.remove(HOST)
        self.assertEqual(m.record(HOST),(TARGET,"active",True))

    def test_unmanaged_config_and_symlink_not_touched(self):
        a,e = m.paths(HOST)
        a.write_text("unmanaged")
        with self.assertRaises(RuntimeError):
            m.remove(HOST)
        self.assertEqual(a.read_text(),"unmanaged")
        a.unlink()
        m.add(HOST,TARGET)
        e.unlink()
        e.symlink_to(m.AVAILABLE/"another.conf")
        with self.assertRaises(RuntimeError):
            m.change(HOST,TARGET,"blocked")
        self.assertEqual(e.readlink(),m.AVAILABLE/"another.conf")

    def test_rename_preserves_block_status(self):
        m.add(HOST,TARGET,"blocked")
        m.edit(HOST,OTHER,TARGET)
        self.assertEqual(m.record(OTHER),(TARGET,"blocked",True))
        self.assertNotIn(HOST,m.aliases())

    def test_rename_failure_preserves_original(self):
        m.add(HOST,TARGET)
        original = m.remove
        def fail(host):
            if host == HOST:
                raise RuntimeError("failure")
            original(host)
        with mock.patch.object(m,"remove",side_effect=fail), self.assertRaises(RuntimeError):
            m.edit(HOST,OTHER,TARGET)
        self.assertEqual(m.aliases(),[HOST])

    def test_protected_and_confirmation(self):
        with mock.patch.object(m,"inventory",return_value=(TARGET,{TARGET})), mock.patch.object(m,"add") as add:
            for argv in (["add",TARGET,"--yes"],["add",HOST]):
                with self.assertRaises(RuntimeError):
                    m.main("master",argv)
            with self.assertRaises(RuntimeError):
                m.main("node",["add",HOST,"--yes"])
            add.assert_not_called()

    def test_sync_check_then_repair(self):
        m.add(HOST,TARGET,"blocked")
        _,e = m.paths(HOST)
        e.unlink()
        with mock.patch.object(m,"inventory",return_value=(OTHER,{OTHER})):
            self.assertEqual(m.main("master",["sync"]),1)
            self.assertFalse(e.is_symlink())
            self.assertEqual(m.main("master",["sync","--yes"]),0)
        self.assertEqual(m.record(HOST),(OTHER,"blocked",True))

    def test_registry_from_existing_cluster_and_web(self):
        data = {"canonical":"https://"+TARGET,"web":"https://"+TARGET,"links":"https://"+TARGET,
                "configured":"https://"+TARGET,"former":["old.example.org"],
                "nodes":[["node.example.org",11936]],"aliases":{"1":{"host":"aliasnode.example.org","source":"node.example.org"}}}
        with mock.patch.object(m,"run",return_value=mock.Mock(stdout=json.dumps(data))) as run:
            target, protected=m.inventory("master")
        self.assertEqual(target,TARGET)
        self.assertTrue({TARGET,"old.example.org","node.example.org","aliasnode.example.org"} <= protected)
        self.assertIn("mode=ro",run.call_args.args[-1])
        m.NODE.write_text(json.dumps({"domain":"node.example.org","endpoint":"https://"+TARGET,"token":"not printed"}))
        self.assertTrue({"node.example.org",TARGET} <= m.inventory("node")[1])

    def test_inventory_executes_real_readonly_sqlite(self):
        dbpath = Path(self.temp.name) / "panel.db"
        with sqlite3.connect(dbpath) as db:
            db.execute("CREATE TABLE tg_settings(key TEXT,value TEXT)")
            db.execute("INSERT INTO tg_settings VALUES('site','https://legacy.example.org')")
            db.execute("CREATE TABLE nodes(domain TEXT,ingest_port INTEGER)")
            db.execute("INSERT INTO nodes VALUES('node.example.org',11936)")
        before = dbpath.read_bytes()
        env = dict(os.environ, DATABASE_PATH=str(dbpath), PUBLIC_PANEL_URL="https://"+TARGET)
        result = subprocess.run([sys.executable,"-B","-c",m.INVENTORY], env=env,
                                cwd=Path(__file__).resolve().parents[1], text=True,
                                capture_output=True, check=True)
        data = json.loads(result.stdout)
        self.assertEqual(data["configured"],"https://"+TARGET)
        self.assertEqual(data["nodes"],[["node.example.org",11936]])
        self.assertEqual(dbpath.read_bytes(),before)

    def test_menu_cancel_and_return(self):
        with mock.patch("builtins.input",side_effect=["2",HOST,"NO","0"]), mock.patch.object(m,"add") as add:
            self.assertEqual(m.menu("master"),0)
            add.assert_not_called()

    def test_renew_only_dedicated_lineage(self):
        m.add(HOST,TARGET)
        with mock.patch.object(m,"inventory",return_value=(TARGET,{TARGET})),mock.patch.object(m,"run") as run:
            self.assertEqual(m.main("master",["renew",HOST,"--yes"]),0)
        run.assert_called_once_with("certbot","renew","--cert-name",m.PREFIX+HOST,"--non-interactive")

    def test_ssl_invalid_port(self):
        with self.assertRaises(ValueError):
            m.main("master",["ssl",HOST,"--port","65536"])

class GuardTests(unittest.TestCase):
    def test_dns_requires_same_ipv4(self):
        for addresses in ((["1.2.3.4"],["5.6.7.8"]),(["::1"],["::1"]),([],[])):
            with mock.patch.object(m,"dns",side_effect=addresses),self.assertRaises(RuntimeError):
                m.require_dns(HOST,TARGET)
        with mock.patch.object(m,"dns",return_value=["1.2.3.4"]):
            m.require_dns(HOST,TARGET)

    def test_nginx_exact_wildcard_regex_conflicts(self):
        for token in (HOST,"*.example.org",".example.org","alias.*","~^alias"):
            with mock.patch.object(m,"nginx_config",return_value=f"server_name {token};"),self.assertRaises(RuntimeError):
                m.conflict(HOST)
        with mock.patch.object(m,"nginx_config",return_value="server_name other.example.org;"):
            m.conflict(HOST)

if __name__ == "__main__":
    unittest.main()
