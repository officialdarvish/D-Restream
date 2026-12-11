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
        for path in ("/plans","/guide","/features","/blog","/legal/contact"):
            self.assertEqual(m.render("final").count("location = "+path+" { return 301 https://"+m.APEX+path+"/$is_args$args; }"),2)
        for path in ("/login","/api","/chat-dock","/purchase"):
            self.assertNotIn("location = "+path+" ",m.render("final"))
    def test_preflight_failure_never_writes(self):
        with mock.patch.object(m,"preflight",side_effect=RuntimeError("conflict")),mock.patch.object(m,"write") as write:
            with self.assertRaises(RuntimeError):m.apply()
            write.assert_not_called()
    def test_failed_tls_rolls_back_without_redirect(self):
        with mock.patch.object(m,"preflight",return_value=False),mock.patch.object(m,"reusable_certificate",return_value=True),mock.patch.object(m,"ROOT"),mock.patch.object(m,"write") as write,mock.patch.object(m,"ENABLED"),mock.patch.object(m,"reload_nginx"),mock.patch.object(m,"run"),mock.patch.object(m,"wait_https",side_effect=RuntimeError("TLS")),mock.patch.object(m,"remove_owned") as rollback:
            with self.assertRaises(RuntimeError):m.apply()
            self.assertEqual([x.args[0] for x in write.call_args_list],["challenge","verify"])
            rollback.assert_called_once()
    def test_www_redirect_only_after_valid_tls(self):
        results=[(200,True,"")]*3+[(301,True,"https://"+m.APEX+"/login")]+[(200,True,"")]*2
        with mock.patch.object(m,"preflight",return_value=False),mock.patch.object(m,"reusable_certificate",return_value=True),mock.patch.object(m,"ROOT"),mock.patch.object(m,"write") as write,mock.patch.object(m,"ENABLED"),mock.patch.object(m,"reload_nginx"),mock.patch.object(m,"run"),mock.patch.object(m,"probe",side_effect=results),mock.patch.object(m,"remove_owned") as rollback:
            m.apply()
            self.assertEqual([x.args[0] for x in write.call_args_list],["challenge","verify","final"])
            rollback.assert_not_called()
    def test_reload_readiness_retries_real_probe(self):
        with mock.patch.object(m,"probe",side_effect=[(0,False,""),(200,True,"")]) as probe,mock.patch.object(m.time,"sleep") as sleep:
            m.wait_https(m.APEX,(200,True))
            self.assertEqual(probe.call_count,2)
            sleep.assert_called_once_with(1)
    def test_reuse_skips_certbot_and_challenge(self):
        with mock.patch.object(m,"preflight",return_value=True),mock.patch.object(m,"ROOT"),mock.patch.object(m,"write") as write,mock.patch.object(m,"ENABLED"),mock.patch.object(m,"reload_nginx"),mock.patch.object(m,"run") as run,mock.patch.object(m,"wait_https") as wait:
            m.apply()
            self.assertEqual([x.args[0] for x in write.call_args_list],["verify","final"])
            run.assert_not_called()
            self.assertEqual(wait.call_count,6)
    def test_existing_certificate_validated_without_issuing(self):
        result=lambda out:mock.Mock(returncode=0,stdout=out)
        with mock.patch.object(m,"CERT") as cert,mock.patch.object(m,"Path") as path,mock.patch.object(m,"run") as run:
            cert.exists.return_value=True
            cert.__truediv__.return_value.is_file.return_value=True
            path.return_value.is_file.return_value=True
            run.side_effect=[result(""),result("OK"),result("OK"),result("DNS:servicegaming.ir, DNS:www.servicegaming.ir"),result("same fingerprint"),result("same fingerprint"),result("public key"),result("public key")]
            self.assertTrue(m.reusable_certificate())
            self.assertEqual(run.call_count,8)
    def test_bad_certificate_refused_before_changes(self):
        with mock.patch.object(m,"CERT") as cert,mock.patch.object(m,"Path") as path,mock.patch.object(m,"run",return_value=mock.Mock(returncode=1,stdout="")):
            cert.exists.return_value=True
            cert.__truediv__.return_value.is_file.return_value=True
            path.return_value.is_file.return_value=True
            with self.assertRaises(RuntimeError):m.reusable_certificate()
if __name__=="__main__":main()
