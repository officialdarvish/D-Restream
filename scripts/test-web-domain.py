"""Host-only tests; no production filesystem or network actions."""
import importlib.util
from pathlib import Path
from unittest import TestCase,main,mock
spec=importlib.util.spec_from_file_location("web_domain",Path(__file__).with_name("web-domain.py"))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class WebDomainTests(TestCase):
    def test_scoped_config(self):
        for stage in ("challenge","verify","final"):
            text=m.render(stage)
            self.assertTrue(text.startswith(m.MARK+"\n"))
            self.assertNotIn(m.OLD,text)
            self.assertNotIn("rtmp",text)
            self.assertIn("server_name "+m.APEX,text)
            self.assertIn(m.WWW,text)
            self.assertIn("/.well-known/acme-challenge/",text)
        self.assertNotIn("listen 443",m.render("challenge"))
        self.assertEqual(m.render("verify").count("proxy_pass "+m.UPSTREAM),2)
        self.assertEqual(m.render("final").count("proxy_pass "+m.UPSTREAM),1)
        self.assertEqual(m.render("final").count("return 301 https://"+m.APEX+"$request_uri"),2)
    def test_preflight_failure_never_writes(self):
        with mock.patch.object(m,"preflight",side_effect=RuntimeError("conflict")),mock.patch.object(m,"write") as write:
            with self.assertRaises(RuntimeError):m.apply()
            write.assert_not_called()
    def test_failed_tls_rolls_back_without_redirect(self):
        with mock.patch.object(m,"preflight"),mock.patch.object(m,"ROOT"),mock.patch.object(m,"write") as write,mock.patch.object(m,"ENABLED"),mock.patch.object(m,"reload_nginx"),mock.patch.object(m,"run"),mock.patch.object(m,"probe",return_value=(0,False,"")),mock.patch.object(m,"remove_owned") as rollback:
            with self.assertRaises(RuntimeError):m.apply()
            self.assertEqual([x.args[0] for x in write.call_args_list],["challenge","verify"])
            rollback.assert_called_once()
    def test_www_redirect_only_after_valid_tls(self):
        results=[(200,True,"")]*3+[(301,True,"https://"+m.APEX+"/login")]+[(200,True,"")]*2
        with mock.patch.object(m,"preflight"),mock.patch.object(m,"ROOT"),mock.patch.object(m,"write") as write,mock.patch.object(m,"ENABLED"),mock.patch.object(m,"reload_nginx"),mock.patch.object(m,"run"),mock.patch.object(m,"probe",side_effect=results),mock.patch.object(m,"remove_owned") as rollback:
            m.apply()
            self.assertEqual([x.args[0] for x in write.call_args_list],["challenge","verify","final"])
            rollback.assert_not_called()
if __name__=="__main__":main()
