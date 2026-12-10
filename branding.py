"""Public identity and canonical web origin; never derive public links from Host."""
import os
import re
from urllib.parse import urlsplit
BRAND_NAME = "Service Gaming"
DEFAULT_PUBLIC_PANEL_URL = "https://servicegaming.ir"

def validate_origin(value):
    value=value.strip().rstrip("/")
    p=urlsplit(value)
    if p.scheme!="https" or not p.hostname or p.netloc!=p.hostname or p.path or p.query or p.fragment or not re.fullmatch(r"[a-z0-9][a-z0-9.-]*\.[a-z]{2,63}",p.hostname) or ".." in p.hostname:
        raise ValueError("Invalid public HTTPS origin")
    return value

def public_panel_url(legacy_site=""):
    """Explicit deployment config wins; retain the saved website on existing installs."""
    explicit=os.getenv("PUBLIC_PANEL_URL")
    if explicit is not None:
        return validate_origin(explicit)
    if legacy_site:
        try:return validate_origin(legacy_site)
        except ValueError:pass
    return DEFAULT_PUBLIC_PANEL_URL
