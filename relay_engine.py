"""Shared sender: stream copy by default; dedicated Kick compatibility encode."""
import re
import subprocess
import threading
import time
import uuid
from urllib.parse import urlsplit

ERROR_LABELS = {
    "tls": "TLS certificate or handshake error",
    "closed": "Connection closed by peer or transport; verify the destination URL and stream key",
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

def kick_encode_options(tier=0):
    # Keep aspect ratio, avoid upscaling, enforce even dimensions and a fixed
    # cadence capped at 30 fps. Bound encoder threads to reduce contention on small VPSes.
    width,height,bitrate,preset=(854,480,2500,"superfast") if tier else (1280,720,4500,"veryfast")
    return [
        "-filter_threads", "1",
        "-vf", f"scale=w='min({width},iw)':h='min({height},ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1,fps='if(isnan(source_fps),30,min(source_fps,30))'",
        "-c:v", "libx264", "-preset", preset, "-tune", "zerolatency",
        "-threads:v", "2", "-profile:v", "main", "-pix_fmt", "yuv420p",
        "-b:v", f"{bitrate}k", "-minrate", f"{bitrate}k", "-maxrate", f"{bitrate}k", "-bufsize", f"{2*bitrate}k",
        "-x264-params", "nal-hrd=cbr:force-cfr=1:scenecut=0",
        "-g", "60", "-keyint_min", "1", "-force_key_frames", "expr:gte(t,n_forced*2)", "-sc_threshold", "0", "-bf", "0",
        "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
    ]

def relay_command(source, target=None, *, hls_dir=None, platform=None, kick_tier=0):
    if urlsplit(source).scheme != "rtsp":
        raise ValueError("Unsupported input protocol")
    if (target is None) == (hls_dir is None):
        raise ValueError("Exactly one output required")
    args = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
            "-rtsp_transport", "tcp", "-timeout", "10000000", "-i", source,
            "-map", "0:v:0", "-map", "0:a:0?"]
    if platform == "kick" and hls_dir is None:
        target = kick_target(target)
        args += kick_encode_options(kick_tier)
    else:
        args += ["-c", "copy"]
    args += ["-stats_period", "1", "-progress", "pipe:1", "-nostats"]
    if hls_dir is not None:
        return args + ["-f", "hls", "-hls_time", "2", "-hls_list_size", "5",
                       "-hls_flags", "delete_segments+temp_file+omit_endlist",
                       "-hls_segment_filename", str(hls_dir / "seg%09d.ts"),
                       str(hls_dir / "index.m3u8")]
    scheme = urlsplit(target).scheme
    if scheme not in ("rtmp", "rtmps"):
        raise ValueError("Unsupported output protocol")
    args += ["-f", "flv", "-rw_timeout", "15000000"]
    if platform=="kick":
        args += ["-flvflags","no_duration_filesize","-avoid_negative_ts","make_zero"]
    if scheme == "rtmps":
        args += ["-tls_verify", "1", "-ca_file", "/etc/ssl/certs/ca-certificates.crt"]
    return args + [target]

class Relay:
    def __init__(self, source, target=None, hls_dir=None, platform=None, kick_tier=0):
        self.error = None
        self.kick_tier = kick_tier if platform=="kick" else None
        self.slow_since = None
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
        args = relay_command(source, target, hls_dir=hls_dir, platform=platform, kick_tier=kick_tier)
        self.proc = subprocess.Popen(args, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, errors="replace", bufsize=1)
        self.progress_thread = threading.Thread(target=self.read_progress, daemon=True)
        self.progress_thread.start()
        threading.Thread(target=self.read_errors, daemon=True).start()

    def read_errors(self):
        # Never retain raw FFmpeg diagnostics: URLs can contain stream keys.
        with self.proc.stderr as pipe:
            for line in pipe:
                category = error_category(line)
                # Keep the more actionable cause when FFmpeg follows it with a
                # generic I/O error. Never persist raw stderr or a stream URL.
                priority = {"unknown": 0, "connection": 1, "closed": 2,
                            "input": 3, "timeout": 3, "dns": 4,
                            "codec": 4, "authentication": 5, "tls": 5}
                if self.error is None or priority.get(category, 0) >= priority.get(self.error, 0):
                    self.error = category

    def stalled(self, now=None):
        return (time.monotonic() if now is None else now) - (self.last or self.started) > 30

    def fallback_needed(self, now=None):
        now=time.monotonic() if now is None else now
        with self.stats_lock:
            return self.kick_tier==0 and self.slow_since is not None and now-self.slow_since>=30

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
                        if self.kick_tier==0:
                            try: speed=float(report.get("speed","").rstrip("x"))
                            except ValueError: speed=None
                            if speed is not None and 0<=speed<0.8 and now-self.started>15:
                                if self.slow_since is None:self.slow_since=now
                            else:self.slow_since=None
                        if size is not None:
                            self.total_bytes = max(self.total_bytes or 0, size)
                        if self.sample_time is not None and now > self.sample_time:
                            elapsed = now - self.sample_time
                            self.fps = round(max(0, frames - self.sample_frames) / elapsed, 1)
                            if size is not None and self.sample_bytes is not None:
                                self.kbps = round(max(0, size - self.sample_bytes) * 8 / elapsed / 1000)
                        if frames > self.frames:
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
                        profile="kick-480" if self.kick_tier==1 else "kick-720" if self.kick_tier==0 else "copy")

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

