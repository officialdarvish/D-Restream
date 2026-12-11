import json,os,sqlite3,tempfile,time,unittest
from unittest.mock import patch
from domain_state import init_domain_state,snapshot,proposal,readiness,apply,public_origin,links_origin,effective_node,former_web_hosts

class DomainStateTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("CREATE TABLE tg_settings(key TEXT,value TEXT);CREATE TABLE nodes(id INTEGER PRIMARY KEY,domain TEXT,ingest_port INTEGER);INSERT INTO nodes VALUES(1,'old-node.example.com',11936);INSERT INTO tg_settings VALUES('site','https://legacy.example.com');")
        init_domain_state(self.db)
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=os.path.join(self.tmp.name,"readiness.json")
        self.env=patch.dict(os.environ,{"DOMAIN_READINESS_FILE":self.path},clear=True)
        self.env.start();self.addCleanup(self.env.stop)
    def evidence(self,p,*,age=0,downtime=0,omit=None):
        keys="apex_dns www_dns https_apex https_www old_web old_docks login no_worker_restart payment_unchanged old_ingest new_rtmps node_heartbeat synthetic_publish reconnect same_node_identity".split()
        with open(self.path,"w") as f:json.dump(dict(proposal=p["digest"],verified_at=int(time.time())-age,downtime_seconds=downtime,checks={k:True for k in keys if k!=omit}),f)
    def test_apply_and_rollback(self):
        db=self.db
        p=proposal(db,"https://next.example.com")
        self.assertFalse(readiness(p))
        with self.assertRaises(PermissionError):apply(db,p,1,p["digest"])
        self.evidence(p,age=601);self.assertFalse(readiness(p))
        self.evidence(p,downtime=1);self.assertFalse(readiness(p))
        self.evidence(p)
        with self.assertRaises(PermissionError):apply(db,p,1,"bad")
        apply(db,p,1,p["digest"])
        self.assertEqual(public_origin(db),"https://next.example.com")
        self.assertEqual(links_origin(db),"https://next.example.com")
        self.assertIn("servicegaming.ir",former_web_hosts(db))
        self.assertEqual(effective_node(db,1,"old-node.example.com",11936),"old-node.example.com")
        with self.assertRaises(ValueError):apply(db,p,1,p["digest"])
        q=proposal(db,"https://both.example.com",{"1":"alias.example.com"})
        self.evidence(q,omit="synthetic_publish");self.assertFalse(readiness(q))
        self.evidence(q);apply(db,q,1,q["digest"])
        self.assertEqual(effective_node(db,1,"old-node.example.com",11936),"alias.example.com")
        self.assertEqual(effective_node(db,1,"changed.example.com",11936),"changed.example.com")
        self.assertEqual(db.execute("SELECT domain FROM nodes").fetchone()[0],"old-node.example.com")
        r=proposal(db,"",rollback=True);self.evidence(r);apply(db,r,1,r["digest"])
        self.assertEqual(public_origin(db),"https://next.example.com")
        self.assertEqual(effective_node(db,1,"old-node.example.com",11936),"old-node.example.com")
        self.assertEqual(db.execute("SELECT count(*) FROM domain_history").fetchone()[0],3)
    def test_stale_topology_changes_digest(self):
        db=self.db
        p=proposal(db,"https://next.example.com",{"1":"alias.example.com"})
        self.evidence(p)
        db.execute("UPDATE nodes SET ingest_port=11937 WHERE id=1")
        q=proposal(db,"https://next.example.com",{"1":"alias.example.com"})
        self.assertNotEqual(p["digest"],q["digest"])
        self.assertFalse(readiness(q))
        with self.assertRaises(ValueError):apply(db,p,1,p["digest"])
