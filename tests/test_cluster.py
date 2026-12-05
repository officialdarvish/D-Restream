import unittest
from cluster import domain_ok, output_url
class ClusterTest(unittest.TestCase):
    def test_domain(self):
        self.assertTrue(domain_ok("node1.example.com"))
        for d in ("https://x.com","127.0.0.1","bad\nname.com","a..com"):
            self.assertFalse(domain_ok(d))
    def test_kick_root_address(self):
        expected="rtmps://abc.global-contribute.live-video.net:443/app/key"
        for server in ("rtmps://abc.global-contribute.live-video.net/",
                       "rtmps://abc.global-contribute.live-video.net/app",
                       "rtmps://abc.global-contribute.live-video.net:443/app"):
            self.assertEqual(output_url("kick",server,"key"),expected)
    def test_five_platforms(self):
        from cluster import CUSTOMER_PLATFORMS
        self.assertEqual(list(CUSTOMER_PLATFORMS),["aparat","kick","youtube","telelive","twitch"])
        for platform,server in (
            ("aparat","rtmp://rtmp.cdn.asset.aparat.com:443/event"),
            ("telelive","rtmp://live.telelivee.ir/live"),
            ("telelive","rtmps://live.telelivee.ir:1936/live"),
        ):
            self.assertEqual(output_url(platform,server,"test-key"),server+"/test-key")
        for platform,server in (
            ("aparat","rtmp://rtmp.cdn.asset.aparat.com:22/event"),
            ("aparat","rtmp://rtmp.cdn.asset.aparat.com.evil.test:443/event"),
            ("telelive","rtmps://live.telelivee.ir:443/live"),
            ("telelive","rtmp://127.0.0.1/live"),
            ("telelive","rtmp://live.telelivee.ir/wrong"),
        ):
            with self.assertRaises(ValueError):output_url(platform,server,"test-key")
    def test_targets(self):
        self.assertEqual(output_url("youtube","rtmps://a.rtmps.youtube.com/live2","abc-def"),"rtmps://a.rtmps.youtube.com/live2/abc-def")
        for u in ("rtmp://127.0.0.1/app","rtmp://live.twitch.tv.evil.test/app","rtmp://live.twitch.tv:22/app","rtmp://user@live.twitch.tv/app"):
            with self.assertRaises(ValueError): output_url("twitch",u,"abc")

    def test_customer_output_health_isolation(self):
        import sqlite3
        from cluster import record_output_health, customer_health
        db=sqlite3.connect(":memory:")
        db.row_factory=sqlite3.Row
        try:
            db.executescript("""
            CREATE TABLE cluster_destinations(id INTEGER PRIMARY KEY,user_id INTEGER,platform TEXT,enabled INTEGER);
            INSERT INTO cluster_destinations VALUES (10,1,'kick',1),(11,2,'telelive',1),(12,1,'aparat',0);
            CREATE TABLE cluster_streams(user_id INTEGER,node_id INTEGER,expires INTEGER,active INTEGER);
            INSERT INTO cluster_streams VALUES (1,5,1000,1),(2,6,1000,1);
            CREATE TABLE cluster_output_health(destination INTEGER PRIMARY KEY,node_id INTEGER,state TEXT,fps REAL,kbps REAL,profile TEXT,error TEXT,updated INTEGER);
            """)
            item=dict(uid=1,destination=10,state="sending",fps=25,kbps=4300,profile="copy")
            record_output_health(db,6,[item],100)
            self.assertEqual(customer_health(db,1,100)["10"]["state"],"unknown")
            record_output_health(db,5,[item],100)
            self.assertEqual(customer_health(db,1,100)["10"]["state"],"sending")
            self.assertEqual(customer_health(db,1,100)["10"]["fps"],25)
            self.assertNotIn("10",customer_health(db,2,100))
            self.assertEqual(customer_health(db,1,100)["12"]["state"],"disabled")
            self.assertEqual(customer_health(db,1,121)["10"]["state"],"unknown")
        finally:db.close()


    def test_live_capacity_from_idle_headroom(self):
        from cluster import candidates, node_pressure, node_free_bandwidth
        node=dict(id=1,domain="node.example.com",relay_ready=1,maintenance=0,last_seen=100,
                  capacity=100,rx=10,tx=10,cpu=52,ram=30,worker_outputs=5,
                  traffic_mode="foreign",meter_version=1,base_cpu=52,base_ram=30,
                  base_rx=10,base_tx=10,load_active=0)
        self.assertEqual(node_pressure(node),0)
        self.assertEqual(node_free_bandwidth(node),90)
        for outputs in range(1,6):
            self.assertEqual(candidates(None,100,outputs,rows=[node]),[node])
        active={**node,"load_active":1,"ram":65,"tx":46}
        self.assertEqual(node_pressure(active),50)
        self.assertEqual(candidates(None,100,5,rows=[active]),[active])
        full={**active,"tx":82}
        self.assertEqual(node_pressure(full),80)
        self.assertEqual(candidates(None,100,5,rows=[full]),[])
        below={**active,"tx":81.9}
        self.assertLess(node_pressure(below),80)
        self.assertEqual(candidates(None,100,5,rows=[below]),[below])
        self.assertEqual(node_pressure({**full,"load_active":0}),0)
        self.assertEqual(node_pressure({**node,"ram":100}),100)
        self.assertEqual(node_pressure({**active,"base_cpu":None}),65)
        for change in ({"worker_outputs":3},{"last_seen":80},{"maintenance":1},
                       {"relay_ready":0},{"traffic_mode":"iran"},{"rx":None},
                       {"meter_version":0}):
            self.assertEqual(candidates(None,100,5,rows=[{**node,**change}]),[])

    def test_baseline_freezes_during_broadcast_and_refreshes_when_idle(self):
        import sqlite3
        from cluster import update_node_baseline
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row
        db.execute("CREATE TABLE nodes(id INTEGER PRIMARY KEY,base_cpu REAL,base_ram REAL,base_rx REAL,base_tx REAL,load_active INTEGER)")
        db.execute("INSERT INTO nodes VALUES (1,NULL,NULL,NULL,NULL,0)")
        def poll(cpu,active,ready=True):
            row=db.execute("SELECT * FROM nodes").fetchone()
            update_node_baseline(db,row,dict(cpu=cpu,ram=30,rx=1,tx=2),active,ready)
            return tuple(db.execute("SELECT base_cpu,load_active FROM nodes").fetchone())
        self.assertEqual(poll(20,0),(20,0))
        self.assertEqual(poll(80,1),(20,1))
        self.assertEqual(poll(65,0),(20,0))
        self.assertEqual(poll(90,0,False),(20,0))
        self.assertEqual(poll(25,0),(25,0))
        db.close()


    def test_aparat_paste_normalization(self):
        from cluster import AparatTargetError
        key="sample.name_42~abc+def?token=abc%3D&event=9"
        for host in ("rtmp.cdn.asset.aparat.com","rtmp.asset.aparat.com"):
            for suffix in ("/event","/event/",":443/event",":443/event/"):
                self.assertEqual(output_url("aparat","  rtmp://"+host+suffix+"\n"," "+key+"\n"),
                                 "rtmp://"+host+":443/event/"+key)
        for server in ("rtmp://127.0.0.1:443/event",
                       "rtmp://rtmp.cdn.asset.aparat.com.evil.test:443/event",
                       "rtmp://rtmp.cdn.asset.aparat.com:1935/event",
                       "rtmp://rtmp.cdn.asset.aparat.com:443/wrong",
                       "rtmp://user@rtmp.cdn.asset.aparat.com:443/event",
                       "rtmps://rtmp.cdn.asset.aparat.com:443/event"):
            with self.assertRaisesRegex(AparatTargetError,"^aparat_server$"):
                output_url("aparat",server,key)
        for bad in ("","a/b","a\\b","a#b","a b","a\nb","abc%2Fdef","a%00b","a%20b","a%zz","rtmp://private"):
            with self.assertRaisesRegex(AparatTargetError,"^aparat_key$"):
                output_url("aparat","rtmp://rtmp.cdn.asset.aparat.com:443/event",bad)
        # Other platforms keep their previous strict key syntax.
        with self.assertRaises(ValueError):
            output_url("twitch","rtmp://live.twitch.tv/app",key)

    def test_aparat_worker_policy(self):
        from unittest.mock import patch
        from worker import safe_output
        url=output_url("aparat","rtmp://rtmp.cdn.asset.aparat.com/event","sample.key?token=abc&event=9")
        with patch("worker.socket.getaddrinfo",return_value=[(2,1,6,"",("8.8.8.8",0))]):
            self.assertTrue(safe_output(url,"aparat"))
            self.assertFalse(safe_output(url,"twitch"))
        with patch("worker.socket.getaddrinfo",return_value=[(2,1,6,"",("127.0.0.1",0))]):
            self.assertFalse(safe_output(url,"aparat"))

    def test_native_worker_bundle_imports_without_panel_dependencies(self):
        import pathlib,shutil,subprocess,sys,tempfile
        root=pathlib.Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            for name in ("worker.py","node_agent.py","cluster.py","relay_engine.py","diagnostics.py"):
                shutil.copyfile(root/name,pathlib.Path(directory)/name)
            result=subprocess.run([sys.executable,"-B","-S","-c","import worker; from cluster import domain_ok; assert domain_ok('node.example.com')"],cwd=directory,capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)

    def test_worker_master_poll_diagnostics_are_sanitized(self):
        import socket,ssl,urllib.error
        from worker import poll_error_category
        for exc,expected in (
            (urllib.error.HTTPError("https://secret.example.com",401,"secret",{},None),"http_401"),
            (urllib.error.HTTPError("https://secret.example.com",500,"secret",{},None),"http_500"),
            (urllib.error.URLError(socket.gaierror("secret")),"dns"),
            (urllib.error.URLError(ssl.SSLError("secret")),"tls"),
            (TimeoutError("secret"),"timeout"),
            (ConnectionRefusedError("secret"),"connection"),
            (ValueError("secret"),"invalid_response"),
            (RuntimeError("secret"),"transport"),
        ):
            self.assertEqual(poll_error_category(exc),expected)
