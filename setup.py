"""Generate per-installation credentials; never commit the resulting files."""
import base64
import os
import secrets
from branding import public_panel_url
from pathlib import Path

os.umask(0o077)
env = Path(".env")
directory = Path("runtime")
config = directory / "mediamtx.yml"
if env.exists() or config.exists():
    raise SystemExit("Existing configuration found. Refusing to overwrite credentials.")
directory.mkdir(mode=0o700, exist_ok=True)
password = secrets.token_hex(24)
publish = secrets.token_hex(24)
reader = secrets.token_hex(24)
key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
csrf = secrets.token_hex(32)
with env.open("x") as f:
    f.write(f"PANEL_PASSWORD={password}\nPUBLISH_PASSWORD={publish}\nREADER_PASSWORD={reader}\nENCRYPTION_KEY={key}\nCSRF_SECRET={csrf}\nPUBLIC_PANEL_URL={public_panel_url()}\n")
with config.open("x") as f:
    f.write(f"""logLevel: warn
authMethod: internal
authInternalUsers:
  - user: publisher
    pass: "{publish}"
    permissions:
      - action: publish
        path: live/input
  - user: reader
    pass: "{reader}"
    permissions:
      - action: read
        path: live/input
      - action: api
api: true
apiAddress: :9997
rtsp: true
rtspTransports: [tcp]
rtmp: true
hls: false
webrtc: false
srt: false
moq: false
paths:
  live/input:
    source: publisher
""")
config.chmod(0o644)  # private parent directory; readable inside the media container
print("Credentials generated. Keep .env and runtime private.")
print("Panel username: admin; password: see PANEL_PASSWORD in .env")
