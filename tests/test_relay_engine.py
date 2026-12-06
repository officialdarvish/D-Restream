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
        self.assertEqual(c[c.index("-analyzeduration")+1],"2000000")
        self.assertEqual(c[c.index("-probesize")+1],"2000000")
        self.assertLess(c.index("-probesize"),c.index("-i"))
        self.assertNotIn("-re",c)
        self.assertNotIn("-analyzeduration",relay_command(source,c[-1],platform="twitch"))
        self.assertEqual(c[c.index("-flvflags")+1],"no_duration_filesize")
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

    def test_explicit_input_and_output_error_context(self):
        import io
        from types import SimpleNamespace
        from relay_engine import error_stage
        for line,expected in (
            ("[rtsp @ 0x123] Connection reset by peer","input"),
            ("[in#0/rtsp @ 0x123] Error during demuxing: End of file","input"),
            ("[out#0/flv @ 0x123] Error writing trailer: Broken pipe","output"),
            ("rtmps://example.com/app/SECRET: Connection reset by peer","output"),
            ("[tls @ 0x123] Error in the pull function.","unknown"),
        ):
            self.assertEqual(error_stage(line),expected)
        relay=Relay.__new__(Relay)
        relay.error=None
        relay.proc=SimpleNamespace(stderr=io.StringIO("[in#0/rtsp @ 0x123] Error during demuxing: End of file\nrtmps://example.com/app/SECRET: Input/output error\n"))
        relay.read_errors()
        self.assertEqual((relay.error,relay.error_stage,relay.error_cause),("input","input","closed"))

    def test_failure_report_waits_for_stderr_and_never_exposes_keys(self):
        import threading
        from unittest.mock import Mock
        relay=Relay.__new__(Relay)
        relay.proc=Mock()
        relay.proc.poll.return_value=1
        relay.error_thread=Mock()
        relay.progress_thread=Mock()
        relay.stats_lock=threading.Lock()
        relay.started=10
        relay.frames=120
        relay.total_bytes=12345
        relay.error=None
        relay.error_cause=None
        relay.error_stage="unknown"
        def drain(timeout):
            relay.error="closed"
            relay.error_stage="output"
            relay.error_cause="closed"
        relay.error_thread.join.side_effect=drain
        self.assertEqual(relay.failure_report(20),dict(reason="closed",stage="output",cause="closed",exit=1,elapsed_s=10,frames=120,bytes=12345))
        relay.error_thread.join.assert_called_once_with(timeout=.5)

    def test_tcp_snapshot_parser_no_sensitive_output(self):
        from relay_engine import parse_tcp_snapshot
        sample = """0 1845960 65.1.1.1:58754 185.1.1.1:443 users:(("ffmpeg",pid=1593715,fd=5))
 cubic rtt:96.936/4.504 cwnd:5 bytes_acked:32153821 delivery_rate 614704bps retrans:0/64 notsent:1838720
0 12745 [2001:4860::1]:53812 [2600:f0f0::1]:443 users:(("ffmpeg",pid=1594195,fd=5))
 bbr rtt:25.093/0.107 cwnd:1163 delivery_rate 25.69Mbps bytes_acked:3634763 notsent:0
0 0 127.0.0.1:40000 127.0.0.1:18554 users:(("ffmpeg",pid=1593715,fd=4))
 cubic rtt:0.1/0.1 cwnd:10
"""
        data=parse_tcp_snapshot(sample)
        self.assertEqual(data[1593715],dict(tcp_family="ipv4",tcp_cc="cubic",tcp_sendq=1845960,tcp_rtt_ms=97,tcp_cwnd=5,tcp_acked_bytes=32153821,tcp_delivery_kbps=615,tcp_retrans=64,tcp_notsent=1838720))
        self.assertEqual(data[1594195]["tcp_family"],"ipv6")
        self.assertEqual(data[1594195]["tcp_delivery_kbps"],25690)
        self.assertNotIn("185.1.1.1",str(data))

    def test_retry_backoff_only_for_kick(self):
        from relay_engine import retry_delay
        self.assertEqual([retry_delay("kick",n) for n in range(1,7)],[5,10,20,30,30,30])
        self.assertEqual(retry_delay("aparat",5),5)

    def test_socket_query_failure_is_nonfatal(self):
        from unittest.mock import patch
        import subprocess
        from relay_engine import tcp_snapshot
        with patch("relay_engine.subprocess.check_output",side_effect=subprocess.TimeoutExpired("ss",.5)):
            self.assertEqual(tcp_snapshot(),{})
