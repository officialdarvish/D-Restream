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

    def test_kick_passthrough(self):
        target="rtmps://abc.global-contribute.live-video.net/key"
        source="rtsp://media/live/input"
        c=relay_command(source,target,platform="kick")
        self.assertEqual(c[-1],"rtmps://abc.global-contribute.live-video.net:443/app/key")
        self.assertEqual(c[c.index("-c")+1],"copy")
        self.assertEqual(c[c.index("-tls_verify")+1],"1")
        for flag in ("-vf","-af","-c:v","-c:a","-b:v","-b:a","-r","-s",
                     "-maxrate","-minrate","-bufsize","-g","-ar","-ac","-pix_fmt","-force_key_frames"):
            self.assertNotIn(flag,c)
        self.assertEqual(c,relay_command(source,c[-1],platform="twitch"))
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
    def test_kick_retry_keeps_stream_copy(self):
        source="rtsp://media/live/input"
        target="rtmps://abc.global-contribute.live-video.net/app/key"
        self.assertEqual(relay_command(source,target,platform="kick"),
                         relay_command(source,target,platform="kick"))
        self.assertFalse(hasattr(Relay,"fallback_needed"))
    def test_watchdog(self):
        relay=Relay.__new__(Relay)
        relay.started=10
        relay.last=0
        self.assertFalse(relay.stalled(39))
        self.assertTrue(relay.stalled(41))
        relay.last=40
        self.assertFalse(relay.stalled(41))


    def test_ffmpeg_generation_options(self):
        from relay_engine import parse_ffmpeg_options
        old=parse_ffmpeg_options("  -timeout <int> listen timeout in seconds\n  -stimeout <int> socket I/O timeout","")
        new=parse_ffmpeg_options("  -timeout <int64> set timeout of socket I/O operations","  -stats_period time")
        self.assertEqual(old,dict(rtsp_timeout="-stimeout",stats_period=False))
        self.assertEqual(new,dict(rtsp_timeout="-timeout",stats_period=True))
        for options in (old,new):
            args=relay_command("rtsp://media/live/input","rtmps://example.com/app/key",**options)
            self.assertEqual(args[args.index(options["rtsp_timeout"])+1],"10000000")
            self.assertEqual("-stats_period" in args,options["stats_period"])
            self.assertEqual(args[args.index("-c")+1],"copy")
            self.assertEqual(args[args.index("-tls_verify")+1],"1")
        with self.assertRaises(RuntimeError):parse_ffmpeg_options("  -timeout <int> listen timeout","")
