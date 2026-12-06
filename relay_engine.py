"""Shared stream-copy sender for all platforms and HLS preview."""
import re
import ipaddress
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
        ("authentication", r"unauthorized|forbidden|authentication|invalid stream key|publish.*denied|netstream.publish.badname|netstream.publish.denied"),
        ("codec", r"codec.*not supported|unsupported codec|not compatible with flv|could not find tag for codec"),
        ("tls", r"certificate|handshake (?:failed|error|failure)|error (?:in|during) (?:the )?handshake|alert (?:handshake|unknown ca|bad certificate)|hostname mismatch"),
        ("closed", r"error in the pull function|error in the push function|end of file|unexpected eof|connection (?:closed|reset)|broken pipe|premature termination|non-properly terminated"),
        ("connection", r"connection refused|network is unreachable|connection failed|input/output error"),
        ("input", r"404 not found|no such file|could not find codec parameters|invalid data found"),
    )
    return next((code for code, pattern in rules if re.search(pattern, message)), "unknown")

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
    args = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
            "-rtsp_transport", "tcp", rtsp_timeout, "10000000"]
    # RTSP is already live-paced. Avoid -re, which can starve live inputs.
    # Bound initial analysis for Kick to reduce the buffered startup burst.
    if platform=="kick" and hls_dir is None:
        args += ["-analyzeduration", "2000000", "-probesize", "2000000"]
    args += ["-i", source, "-map", "0:v:0", "-map", "0:a:0?"]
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
                cause = error_category(line)
                stage = error_stage(line)
                category = "input" if stage=="input" and cause in ("closed","connection","timeout","authentication","input") else cause
                # Keep the more actionable cause when FFmpeg follows it with a
                # generic I/O error. Never persist raw stderr or a stream URL.
                priority = {"unknown": 0, "connection": 1, "closed": 2,
                            "input": 3, "timeout": 3, "dns": 4,
                            "codec": 4, "authentication": 5, "tls": 5}
                if self.error is None or priority.get(category, 0) > priority.get(self.error, 0) or (category==self.error and stage!="unknown" and getattr(self,"error_stage","unknown")=="unknown"):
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
            return dict(reason="stalled" if code is None else (self.error or "unknown"),
                        stage=self.error_stage,cause=self.error_cause or "unknown",
                        exit=code,elapsed_s=max(0,round(now-self.started)),
                        frames=self.frames,bytes=self.total_bytes or 0)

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


def retry_delay(platform, attempts):
    return min(30,5*2**min(max(attempts-1,0),3)) if platform=="kick" else 5

def parse_tcp_snapshot(output):
    """Parse only outbound public FFmpeg sockets; never retain addresses."""
    result={}
    lines=output.splitlines()
    for i,line in enumerate(lines):
        match=re.match(r"^\s*(\d+)\s+(\d+)\s+(\S+)\s+(\S+)\s+.*",line)
        pid=re.search(r'"ffmpeg",pid=(\d+)',line)
        if not match or not pid or i+1>=len(lines):continue
        remote=match[4]
        try:
            host,port=remote.rsplit(":",1)
            address=ipaddress.ip_address(host.strip("[]").split("%")[0])
            if not address.is_global or not 1<=int(port)<=65535:continue
        except ValueError:continue
        info=lines[i+1].strip()
        if not info or re.match(r"^\d+\s+\d+\s+",info):continue
        cc=info.split()[0]
        item=dict(tcp_family="ipv"+str(address.version),tcp_cc=cc if cc in ("cubic","bbr","reno") else "other",tcp_sendq=int(match[2]))
        for source,key in (("notsent","tcp_notsent"),("cwnd","tcp_cwnd"),("bytes_acked","tcp_acked_bytes")):
            value=re.search(r"(?:^|\s)"+source+r":(\d+)",info)
            if value:item[key]=int(value[1])
        retrans=re.search(r"(?:^|\s)retrans:\d+/(\d+)",info)
        if retrans:item["tcp_retrans"]=int(retrans[1])
        rtt=re.search(r"(?:^|\s)rtt:([\d.]+)/",info)
        if rtt:item["tcp_rtt_ms"]=round(float(rtt[1]))
        rate=re.search(r"(?:^|\s)delivery_rate\s+([\d.]+)([KMG]?)bps",info,re.I)
        if rate:item["tcp_delivery_kbps"]=round(float(rate[1])*{"":.001,"k":1,"m":1000,"g":1000000}[rate[2].lower()])
        p=int(pid[1])
        if p not in result or item["tcp_sendq"]>result[p]["tcp_sendq"]:result[p]=item
    return result

def tcp_snapshot():
    try:
        return parse_tcp_snapshot(subprocess.check_output(
            ["ss","-H","-t","-i","-n","-p","state","established"],
            stderr=subprocess.DEVNULL,text=True,errors="replace",timeout=.5))
    except (OSError,ValueError,subprocess.SubprocessError):
        return {}
