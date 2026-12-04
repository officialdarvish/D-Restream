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
