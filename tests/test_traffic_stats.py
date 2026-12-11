import sqlite3
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo
from traffic_stats import init_traffic_stats, add_daily, counter, record_egress, report, admin_input

class TrafficStatsTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.executescript("""
        CREATE TABLE users(id INTEGER PRIMARY KEY);
        INSERT INTO users VALUES (1),(2);
        CREATE TABLE usage_totals(user_id INTEGER PRIMARY KEY,ingress_bytes INTEGER);
        INSERT INTO usage_totals VALUES (1,9000),(2,7777);
        CREATE TABLE cluster_streams(user_id INTEGER,node_id INTEGER);
        INSERT INTO cluster_streams VALUES (1,5),(2,6);
        CREATE TABLE cluster_destinations(id INTEGER,user_id INTEGER);
        INSERT INTO cluster_destinations VALUES (10,1),(11,1),(12,2);
        """)
        init_traffic_stats(self.db)
        self.db.execute("UPDATE media_usage_meta SET value='2026-11-25' WHERE key='started'")
        self.now=int(datetime(2026,12,4,23,59,tzinfo=ZoneInfo("Asia/Tehran")).timestamp())

    def tearDown(self):
        self.db.close()

    def test_sum_distinct_outputs_and_dedup(self):
        a=dict(uid=1,destination=10,session="a"*32,bytes=1000)
        b=dict(uid=1,destination=11,session="b"*32,bytes=2000)
        record_egress(self.db,5,[a,b],self.now)
        record_egress(self.db,5,[a,b],self.now)
        a["bytes"]=1200
        record_egress(self.db,5,[a],self.now)
        a["bytes"]=100
        record_egress(self.db,5,[a],self.now)
        add_daily(self.db,1,self.now,ingress=500)
        data=report(self.db,1,now=self.now)
        self.assertEqual(data["lifetime"],dict(ingress=9000,egress=3200))
        self.assertEqual(data["days"][-1],dict(day="2026-12-04",ingress=500,egress=3200))
        self.assertEqual(report(self.db,2,now=self.now)["lifetime"]["egress"],0)

    def test_day_filter_and_midnight(self):
        counter(self.db,0,"admin-output","id",100,self.now)
        counter(self.db,0,"admin-output","id",200,self.now+120)
        data=report(self.db,0,now=self.now+120)
        self.assertEqual(len(data["days"]),10)
        self.assertEqual(data["days"][-2]["egress"],100)
        self.assertEqual(data["days"][-1]["day"],"2026-12-05")
        self.assertEqual(data["days"][-1]["egress"],100)
        past=report(self.db,0,"2026-12-04",self.now+120)
        self.assertEqual(past["days"][-1]["egress"],100)
        self.assertEqual(past["lifetime"]["egress"],200)
        old=report(self.db,0,"2026-11-26",self.now)
        self.assertIsNone(old["days"][0]["egress"])
        self.assertEqual(old["days"][-1]["egress"],0)
        with self.assertRaises(ValueError):report(self.db,0,"2026-12-06",self.now)
        with self.assertRaises(ValueError):report(self.db,0,"2026-02-31",self.now)

    def test_wrong_node_and_destination_rejected(self):
        item=dict(uid=1,destination=12,session="a"*32,bytes=900)
        record_egress(self.db,5,[item],self.now)
        item["destination"]=10
        record_egress(self.db,6,[item],self.now)
        self.assertEqual(report(self.db,1,now=self.now)["lifetime"]["egress"],0)
        item["bytes"]=-1
        with self.assertRaises(ValueError):record_egress(self.db,5,[item],self.now)

    def test_admin_ingress_and_account_removal(self):
        data=dict(ready=True,source=dict(id="input-session"),inboundBytes=500)
        admin_input(self.db,data,self.now)
        admin_input(self.db,data,self.now)
        data["inboundBytes"]=700
        admin_input(self.db,data,self.now)
        self.assertEqual(report(self.db,0,now=self.now)["lifetime"]["ingress"],700)
        add_daily(self.db,1,self.now,egress=100)
        self.db.execute("DELETE FROM users WHERE id=1")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM media_usage_daily WHERE scope=1").fetchone()[0],0)

    def test_explicit_ranges_and_missing_directions(self):
        add_daily(self.db,1,self.now,ingress=500)
        for size in (7,30):
            data=report(self.db,1,now=self.now,days_count=size)
            self.assertEqual(len(data["days"]),size)
            self.assertEqual(data["range_days"],size)
            self.assertEqual(data["days"][-1]["ingress"],500)
            self.assertIsNone(data["days"][-1]["egress"])
            self.assertIsNone(data["days"][-2]["ingress"])
            self.assertEqual(data["last_recorded_day"],"2026-12-04")
            self.assertIsNone(data["lifetime"]["egress"])
        with self.assertRaises(ValueError):report(self.db,1,now=self.now,days_count=8)
