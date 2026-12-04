import unittest
from pathlib import Path
from relay_engine import relay_command, error_category, Relay, kick_target

class RelayEngineTest(unittest.TestCase):
    def test_tls_options(self):
        c=relay_command("rtsp://media/live/input","rtmps://example.com:443/app/key")
        self.assertEqual(c[c.index("-tls_verify")+1],"1")
        self.assertIn("-ca_file",c)
        self.assertEqual(c[c.index("-rw_timeout")+1],"15000000")
        self.assertEqual(c[c.index("-c")+1],"copy")
    def test_plain_rtmp_and_preview(self):
        c=relay_command("rtsp://media/live/input","rtmp://example.com/app/key")
        self.assertNotIn("-tls_verify",c)
        c=relay_command("rtsp://media/live/input",hls_dir=Path("/tmp/preview"))
        self.assertEqual(c[-1],"/tmp/preview/index.m3u8")
    def test_reject_invalid_protocol(self):
        with self.assertRaises(ValueError):
            relay_command("rtsp://media/live/input","https://example.com/key")
    def test_fixed_error_categories(self):
        self.assertEqual(error_category("rtmps://example.com/SECRET: Connection refused"),"connection")
        self.assertEqual(error_category("certificate verification failed"),"tls")
        self.assertEqual(error_category("unknown SECRET"),"unknown")
    def test_rtmps_eof_is_not_certificate_failure(self):
        for message in (
            "[tls @ 0x123] Error in the pull function.",
            "[tls @ 0x123] IO error: End of file",
            "The TLS connection was non-properly terminated.",
            "rtmps://example.com/app/SECRET: Connection reset by peer",
        ):
            self.assertEqual(error_category(message), "closed")
        self.assertEqual(error_category("TLS handshake failed"), "tls")
        self.assertEqual(error_category("certificate verification failed"), "tls")

    def test_specific_reason_survives_generic_io_error(self):
        import io
        from types import SimpleNamespace
        relay = Relay.__new__(Relay)
        relay.error = None
        relay.proc = SimpleNamespace(stderr=io.StringIO(
            "[tls @ 0x123] Error in the pull function.\n"
            "[tls @ 0x123] IO error: End of file\n"
            "rtmps://example.com/app/SECRET: Input/output error\n"
        ))
        relay.read_errors()
        self.assertEqual(relay.error, "closed")
        relay.error = None
        relay.proc = SimpleNamespace(stderr=io.StringIO(
            "certificate verification failed\n"
            "[tls @ 0x123] IO error: End of file\n"
        ))
        relay.read_errors()
        self.assertEqual(relay.error, "tls")

    def test_kick_compatibility(self):
        target="rtmps://abc.global-contribute.live-video.net/key"
        c=relay_command("rtsp://media/live/input",target,platform="kick")
        self.assertEqual(c[-1],"rtmps://abc.global-contribute.live-video.net:443/app/key")
        for flag,value in (("-c:v","libx264"),("-b:v","4500k"),("-maxrate","4500k"),
                           ("-minrate","4500k"),("-g","60"),("-ar","48000"),
                           ("-ac","2"),("-c:a","aac"),("-tls_verify","1")):
            self.assertEqual(c[c.index(flag)+1],value)
        self.assertIn("min(source_fps,30)",c[c.index("-vf")+1])
        self.assertEqual(c[c.index("-force_key_frames")+1],"expr:gte(t,n_forced*2)")
        self.assertNotIn("copy",c)
        other=relay_command("rtsp://media/live/input","rtmps://abc.global-contribute.live-video.net/app/key",platform="twitch")
        self.assertEqual(other[other.index("-c")+1],"copy")
    def test_kick_normalizes_and_restricts(self):
        expected="rtmps://abc.global-contribute.live-video.net:443/app/key"
        for u in ("rtmps://abc.global-contribute.live-video.net/key",
                  "rtmps://abc.global-contribute.live-video.net/app/key",
                  expected):
            self.assertEqual(kick_target(u),expected)
        for u in ("rtmp://abc.global-contribute.live-video.net/app/key",
                  "rtmps://abc.global-contribute.live-video.net:22/app/key",
                  "rtmps://abc.global-contribute.live-video.net.evil.test/app/key",
                  "rtmps://abc.global-contribute.live-video.net/app/app/key"):
            with self.assertRaises(ValueError): kick_target(u)
    def test_kick_fallback(self):
        c=relay_command("rtsp://media/live/input","rtmps://abc.global-contribute.live-video.net/app/key",platform="kick",kick_tier=1)
        self.assertIn("min(854,iw)",c[c.index("-vf")+1])
        self.assertEqual(c[c.index("-b:v")+1],"2500k")
        self.assertEqual(c[c.index("-preset")+1],"superfast")
        self.assertEqual(c[c.index("-tls_verify")+1],"1")
    def test_watchdog(self):
        relay=Relay.__new__(Relay)
        relay.started=10
        relay.last=0
        self.assertFalse(relay.stalled(39))
        self.assertTrue(relay.stalled(41))
        relay.last=40
        self.assertFalse(relay.stalled(41))
