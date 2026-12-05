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


    def test_capacity_checks_network_separately_from_cpu_and_ram(self):
        from cluster import candidates, node_pressure, node_free_bandwidth
        node=dict(id=1,domain="node.example.com",relay_ready=1,maintenance=0,last_seen=100,
                  capacity=100,rx=10,tx=10,cpu=52,ram=20,worker_outputs=5,
                  traffic_mode="foreign",meter_version=1)
        self.assertEqual(node_pressure(None,node,100,{}),52)
        self.assertEqual(node_free_bandwidth(None,node,100,{}),70)
        for outputs in (2,3,4,5):
            self.assertEqual(candidates(None,100,outputs,rows=[node],reserved={}),[node])
        self.assertEqual(candidates(None,100,5,rows=[{**node,"cpu":20,"ram":52}],reserved={}),[{**node,"cpu":20,"ram":52}])
        # Preserve the network safety margin and existing reservations.
        for change in ({"tx":52},{"cpu":80},{"ram":80},{"worker_outputs":3},
                       {"last_seen":80},{"maintenance":1},{"relay_ready":0},
                       {"traffic_mode":"iran"},{"rx":None}):
            self.assertEqual(candidates(None,100,5,rows=[{**node,**change}],reserved={}),[])
        self.assertEqual(candidates(None,100,5,rows=[node],reserved={1:4}),[])
        self.assertEqual(candidates(None,100,5,rows=[node],reserved={1:2}),[node])
