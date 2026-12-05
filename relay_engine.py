"""Shared stream-copy sender for all platforms and HLS preview."""
import re
from functools import lru_cache
import subprocess
import threading
import time
import uuid
from urllib.parse import urlsplit

ERROR_LABELS = {
    "tls": "TLS certificate or handshake error",
    "closed": "Media connection closed; check relay network and input/output diagnostics",
    "dns": "DNS resolution error",
    "timeout": "Connection timeout",
    "authentication": "Destination rejected authentication",
    "codec": "Unsupported media codec",
    "connection": "Network connection error",
    "input": "Input stream error",
    "unknown": "FFmpeg exited",
    "stalled": "No media progress",
    "start": "FFmpeg could not start",
    "policy": "Destination validation failed",
}

def error_category(line):
    message = line.lower()
    rules = (
        ("dns", r"getaddrinfo|name or service not known|resolve hostname|temporary failure in name resolution|failed to resolve"),
        ("timeout", r"timed out|timeout"),
        ("authentication", r"unauthorized|forbidden|authentication|invalid stream key|publish.*denied|netstream.publish.badname"),
        ("codec", r"codec.*not supported|unsupported codec|not compatible with flv|could not find tag for codec"),
        ("tls", r"certificate|handshake (?:failed|error|failure)|error (?:in|during) (?:the )?handshake|alert (?:handshake|unknown ca|bad certificate)|hostname mismatch"),
        ("closed", r"error in the pull function|error in the push function|end of file|unexpected eof|connection (?:closed|reset)|broken pipe|premature termination|non-properly terminated"),
        ("connection", r"connection refused|network is unreachable|connection failed|input/output error"),
        ("input", r"404 not found|no such file|could not find codec parameters|invalid data found"),
    )
    return next((code for code, pattern in rules if re.search(pattern, message)), "unknown")

# Fixed diagnostic tags only; never retain raw stderr or any URL/key.
DIAGNOSTIC_PATTERNS=(
    ("broken_pipe",r"broken pipe"),
    ("peer_reset",r"connection reset"),
    ("tls_pull",r"error in the pull function"),
    ("tls_push",r"error in the push function"),
    ("tls_eof",r"non-properly terminated|premature termination|unexpected eof"),
    ("socket_timeout",r"timed out|socket timeout"),
    ("packet_loss",r"rtp: missed|missed \d+ packets|packet.*lost|max delay reached"),
    ("queue_blocked",r"thread message queue blocking|reader is too slow|queue.*(?:full|overflow)"),
    ("timestamp_discontinuity",r"non.monoton(?:ous|ic)|invalid dts|timestamp discontinuity|timestamps are unset"),
    ("corrupt_packet",r"corrupt(?:ed)? (?:input|packet)|packet corrupt|invalid data found"),
    ("publish_rejected",r"netstream\.publish\.(?:badname|denied|failed)|publish.*denied|invalid stream key"),
    ("input_eof",r"(?:demuxing|reading input|rtsp.*).*end of file"),
    ("output_eof",r"(?:muxing|writing|rtmps?://).*end of file"),
    ("io_error",r"input/output error"),
)
WARNING_TAGS={"packet_loss","queue_blocked","timestamp_discontinuity","corrupt_packet"}
def diagnostic_tags(line):
    return {tag for tag,pattern in DIAGNOSTIC_PATTERNS if re.search(pattern,line,re.I)}

def error_stage(line):
    """Classify explicit FFmpeg input/output context without retaining the line."""
    message=line.lower()
    if re.search(r"\[in#\d+[/ @]|\[rtsp @|rtsp://|error (?:opening|reading) input|error (?:during )?demuxing|error reading (?:header|packet)|input stream.*(?:error|end of file)",message):
        return "input"
    if re.search(r"\[out#\d+[/ @]|\[flv @|rtmps?://|error (?:opening|writing) output|error (?:writing|muxing) (?:a )?packet|error writing trailer",message):
        return "output"
    return "unknown"

def kick_server(server):
    """Normalize only official Kick ingest hosts, never arbitrary destinations."""
    p = urlsplit(server.strip())
    host = p.hostname or ""
    if (p.scheme != "rtmps" or not re.fullmatch(r"[a-z0-9-]+\.global-contribute\.live-video\.net", host)
            or p.username is not None or p.password is not None or p.query or p.fragment
            or p.port not in (None, 443) or p.path.rstrip("/") not in ("", "/app")):
        raise ValueError("Invalid Kick ingest endpoint")
    return "rtmps://" + host + ":443/app"

def kick_target(target):
    # Also repair legacy destinations stored with only the host and stream key.
    server, key = target.rsplit("/", 1)
    if not re.fullmatch(r"[A-Za-z0-9_=-]+", key):
        raise ValueError("Invalid Kick stream key")
    return kick_server(server) + "/" + key

def parse_ffmpeg_options(rtsp_help, full_help):
    # FFmpeg 4.4 has stimeout (socket I/O); timeout can mean listen timeout.
    # Newer FFmpeg uses timeout for socket I/O. Never confuse the two.
    if re.search(r"^\s*-stimeout\s",rtsp_help,re.M):
        timeout="-stimeout"
    elif re.search(r"^\s*-timeout\s[^\n]*socket",rtsp_help,re.M|re.I):
        timeout="-timeout"
    else:
        raise RuntimeError("FFmpeg RTSP socket timeout unavailable")
    return dict(rtsp_timeout=timeout,stats_period=bool(re.search(r"^\s*-stats_period\s",full_help,re.M)))

@lru_cache(maxsize=1)
def ffmpeg_runtime_options():
    def help_text(*args):
        return subprocess.check_output(["ffmpeg","-hide_banner","-h",*args],
            stderr=subprocess.STDOUT,text=True,errors="replace",timeout=10)
    return parse_ffmpeg_options(help_text("demuxer=rtsp"),help_text("full"))

def relay_command(source, target=None, *, hls_dir=None, platform=None,
                  rtsp_timeout="-timeout", stats_period=True):
    if urlsplit(source).scheme != "rtsp":
        raise ValueError("Unsupported input protocol")
    if (target is None) == (hls_dir is None):
        raise ValueError("Exactly one output required")
    if rtsp_timeout not in ("-timeout","-stimeout"):raise ValueError("Invalid RTSP timeout option")
    args = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "warning",
            "-rtsp_transport", "tcp", rtsp_timeout, "10000000",
            "-thread_queue_size", "256", "-i", source,
            "-map", "0:v:0", "-map", "0:a:0?"]
    if platform == "kick" and hls_dir is None:
        target = kick_target(target)
    args += ["-c", "copy"]
    if stats_period:args += ["-stats_period", "1"]
    args += ["-progress", "pipe:1", "-nostats"]
    if hls_dir is not None:
        return args + ["-f", "hls", "-hls_time", "2", "-hls_list_size", "5",
                       "-hls_flags", "delete_segments+temp_file+omit_endlist",
                       "-hls_segment_filename", str(hls_dir / "seg%09d.ts"),
                       str(hls_dir / "index.m3u8")]
    scheme = urlsplit(target).scheme
    if scheme not in ("rtmp", "rtmps"):
        raise ValueError("Unsupported output protocol")
    args += ["-f", "flv", "-flvflags", "no_duration_filesize", "-rw_timeout", "15000000"]
    if scheme == "rtmps":
        args += ["-tls_verify", "1", "-ca_file", "/etc/ssl/certs/ca-certificates.crt"]
    return args + [target]

class Relay:
    def __init__(self, source, target=None, hls_dir=None, platform=None):
        self.error = None
        self.error_stage = "unknown"
        self.error_cause = None
        self.diagnostic_tags = set()
        self.media_ms = None
        self.first_frame_ms = None
        self.usage_id = uuid.uuid4().hex
        self.total_bytes = None
        self.last = 0.0
        self.frames = 0
        self.fps = None
        self.sample_time = None
        self.sample_frames = None
        self.kbps = None
        self.sample_bytes = None
        self.stats_lock = threading.Lock()
        self.started = time.monotonic()
        args = relay_command(source, target, hls_dir=hls_dir, platform=platform, **ffmpeg_runtime_options())
        self.proc = subprocess.Popen(args, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, errors="replace", bufsize=1)
        self.progress_thread = threading.Thread(target=self.read_progress, daemon=True)
        self.progress_thread.start()
        self.error_thread = threading.Thread(target=self.read_errors, daemon=True)
        self.error_thread.start()

    def read_errors(self):
        # Never retain raw FFmpeg diagnostics: URLs can contain stream keys.
        with self.proc.stderr as pipe:
            for line in pipe:
                tags=diagnostic_tags(line)
                if not hasattr(self,"diagnostic_tags"):self.diagnostic_tags=set()
                self.diagnostic_tags.update(tags)
                cause = error_category(line)
                stage = error_stage(line)
                category = "input" if stage=="input" and cause in ("closed","connection","timeout","authentication","input") else cause
                # Keep the more actionable cause when FFmpeg follows it with a
                # generic I/O error. Never persist raw stderr or a stream URL.
                priority = {"unknown": 0, "connection": 1, "closed": 2,
                            "input": 3, "timeout": 3, "dns": 4,
                            "codec": 4, "authentication": 5, "tls": 5}
                if cause=="unknown" and tags & WARNING_TAGS:continue
                if self.error is None or priority.get(category,0)>priority.get(self.error,0) or (priority.get(category,0)==priority.get(self.error,0) and (stage!="unknown" or getattr(self,"error_stage","unknown")=="unknown")):
                    self.error = category
                    self.error_cause = cause
                    self.error_stage = stage

    def failure_report(self, now=None):
        """Safe bounded snapshot after FFmpeg exits; never include command or stderr."""
        now=time.monotonic() if now is None else now
        code=self.proc.poll()
        if code is not None:
            self.error_thread.join(timeout=.5)
            self.progress_thread.join(timeout=.5)
        with self.stats_lock:
            result=dict(reason="stalled" if code is None else (self.error or "unknown"),
                        stage=self.error_stage,cause=self.error_cause or "unknown",
                        exit=code,elapsed_s=max(0,round(now-self.started)),
                        frames=self.frames,bytes=self.total_bytes or 0)
            tags=sorted(getattr(self,"diagnostic_tags",set()))
            if tags:result["tags"]=tags
            if getattr(self,"media_ms",None) is not None:result["media_ms"]=self.media_ms
            if getattr(self,"first_frame_ms",None) is not None:result["first_frame_ms"]=self.first_frame_ms
            if getattr(self,"last",0):result["progress_age_ms"]=max(0,round((now-self.last)*1000))
            return result

    def stalled(self, now=None):
        return (time.monotonic() if now is None else now) - (self.last or self.started) > 30

    def read_progress(self):
        report = {}
        with self.proc.stdout as pipe:
            for line in pipe:
                key, _, value = line.strip().partition("=")
                report[key] = value
                if key != "progress":
                    continue
                try:
                    frames = int(report["frame"])
                    size = int(report["total_size"]) if report.get("total_size", "").isdigit() else None
                    now = time.monotonic()
                    with self.stats_lock:
                        if size is not None:
                            self.total_bytes = max(self.total_bytes or 0, size)
                        if self.sample_time is not None and now > self.sample_time:
                            elapsed = now - self.sample_time
                            self.fps = round(max(0, frames - self.sample_frames) / elapsed, 1)
                            if size is not None and self.sample_bytes is not None:
                                self.kbps = round(max(0, size - self.sample_bytes) * 8 / elapsed / 1000)
                        media_time=report.get("out_time_us",report.get("out_time_ms",""))
                        if media_time.lstrip("-").isdigit():self.media_ms=max(0,int(media_time)//1000)
                        if frames > self.frames:
                            if self.first_frame_ms is None:self.first_frame_ms=max(0,round((now-self.started)*1000))
                            self.last = now
                        self.frames = frames
                        self.sample_time, self.sample_frames, self.sample_bytes = now, frames, size
                except (KeyError, ValueError):
                    pass
                report.clear()

    def output_health(self, now=None):
        now=time.monotonic() if now is None else now
        with self.stats_lock:
            sending=self.proc.poll() is None and bool(self.last) and now-self.last<8 and bool(self.total_bytes)
            return dict(state="sending" if sending else "connecting" if self.proc.poll() is None else "retrying",
                        fps=self.fps if sending else None,kbps=self.kbps if sending else None,
                        profile="copy")

    def usage_bytes(self):
        with self.stats_lock:
            return self.total_bytes

    def stats(self):
        with self.stats_lock:
            if self.proc.poll() is not None or not self.last or time.monotonic() - self.last > 8:
                return {"fps": None, "kbps": None}
            return {"fps": self.fps, "kbps": self.kbps}

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.progress_thread.join(timeout=1)
        self.error_thread.join(timeout=1)

