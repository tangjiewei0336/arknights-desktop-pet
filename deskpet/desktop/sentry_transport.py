"""One Sentry event per envelope. No global SDK, scope, integrations or background queue."""
from dataclasses import dataclass, field
import json
import re
from uuid import uuid4

from PySide6.QtCore import QUrl
from PySide6.QtNetwork import QNetworkRequest

from deskpet.desktop import diagnostic_report as report


@dataclass(frozen=True)
class Project:
    endpoint: str
    public_key: str = field(repr=False)


def project_from_dsn(dsn):
    """Only HTTPS public DSNs on a DNS host with a root-level numeric project."""
    if not isinstance(dsn, str) or len(dsn) > 320:
        return None
    match = re.fullmatch(
        r"https://([0-9a-f]{32})@((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63})/([1-9][0-9]{0,19})",
        dsn)
    if not match:
        return None
    key, host, project = match.groups()
    endpoint = f"https://{host}/api/{project}/envelope/"
    if len(host) > 253 or bytes(QUrl(endpoint).toEncoded()) != endpoint.encode("ascii"):
        return None
    return Project(endpoint, key)


def event_bytes(item):
    """Build the final payload from validated primitives, without passing an exception to an SDK."""
    if not report.valid(item):
        raise ValueError("invalid diagnostic report")
    extra = {"schema": item["schema"], "system": item["system"], "fps": item["fps"]}
    # Random per preview, never derived from a device, session, account or previous event.
    event = {"event_id": uuid4().hex, "platform": "python", "extra": extra}
    if "error" in item:
        fault = item["error"]
        extra.update(source=fault["source"], scenes=fault["scenes"])
        event["level"] = {"fatal": "fatal", "render": "warning"}.get(fault["source"], "error")
        exception = {"type": fault["type"]}
        if fault["frames"]:
            exception["stacktrace"] = {"frames": [
                {"module": frame["module"], "lineno": frame["line"]} for frame in fault["frames"]
            ]}
        event["exception"] = {"values": [exception]}
    else:
        # A single fixed event category, never a log line or user-supplied text.
        event.update(level="info", message="desktop_fps")
    return json.dumps(event, sort_keys=True, indent=2, allow_nan=False).encode("ascii")


def daily_active_bytes():
    """No access to reports or profile data. The protocol ID belongs to one event only."""
    return json.dumps({"event_id": uuid4().hex, "level": "info", "message": "daily_active"}).encode("ascii")


def envelope(body):
    """Frame the supplied bytes unchanged. Length permits newlines inside the JSON."""
    header = json.dumps({"event_id": json.loads(body)["event_id"]}).encode("ascii")
    item = json.dumps({"type": "event", "length": len(body)}).encode("ascii")
    return b"\n".join((header, item, body, b""))


def request(project):
    req = QNetworkRequest(QUrl(project.endpoint))
    req.setRawHeader(b"Content-Type", b"application/x-sentry-envelope")
    req.setRawHeader(b"X-Sentry-Auth", b"Sentry sentry_version=7, sentry_key=" + project.public_key.encode("ascii"))
    req.setRawHeader(b"User-Agent", b"ArknightsDesktopPet")
    req.setTransferTimeout(8000)
    attr = QNetworkRequest.Attribute
    req.setAttribute(attr.RedirectPolicyAttribute, QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
    for key in (attr.CookieLoadControlAttribute, attr.CookieSaveControlAttribute, attr.AuthenticationReuseAttribute):
        req.setAttribute(key, QNetworkRequest.LoadControl.Manual)
    return req
