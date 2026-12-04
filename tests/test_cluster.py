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
    def test_targets(self):
        self.assertEqual(output_url("youtube","rtmps://a.rtmps.youtube.com/live2","abc-def"),"rtmps://a.rtmps.youtube.com/live2/abc-def")
        for u in ("rtmp://127.0.0.1/app","rtmp://live.twitch.tv.evil.test/app","rtmp://live.twitch.tv:22/app","rtmp://user@live.twitch.tv/app"):
            with self.assertRaises(ValueError): output_url("twitch",u,"abc")
