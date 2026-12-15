"""Faculty-chosen videos: turn a pasted link into something the browser can play. Nothing is downloaded, stored or generated."""
import re
from urllib.parse import parse_qs, urlparse

YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
DRIVE = re.compile(r"^/file/d/([A-Za-z0-9_-]{10,})")


def parse(url: str, start: int | None = None, end: int | None = None) -> dict:
    """YouTube and Google Drive links play inside the page; any other https link opens in a new tab.
    Raises ValueError with a message for staff."""
    u = urlparse(url.strip())
    if u.scheme != "https" or not u.hostname:
        raise ValueError("Paste the full link, starting with https://")
    host = u.hostname.lower().removeprefix("www.").removeprefix("m.")
    q = parse_qs(u.query)
    vid = None
    if host == "youtu.be":
        vid = u.path.strip("/").split("/")[0]
    elif host in ("youtube.com", "youtube-nocookie.com"):
        parts = u.path.strip("/").split("/")
        vid = q.get("v", [""])[0] if parts[0] == "watch" else parts[1] if len(parts) > 1 and parts[0] in ("embed", "shorts", "live") else ""
    if start is None and (t := q.get("t", [""])[0].removesuffix("s")).isdigit():
        start = int(t)
    if end is not None and end <= (start or 0):
        raise ValueError("The end time must be after the start time")
    if vid is not None:
        if not YT_ID.match(vid):
            raise ValueError("This YouTube link has no video in it")
        params = "&".join(f"{k}={v}" for k, v in (("start", start), ("end", end)) if v)
        return {"provider": "youtube", "embed": f"https://www.youtube-nocookie.com/embed/{vid}" + (f"?{params}" if params else ""),
                "start": start, "end": end}
    if host == "drive.google.com" and (m := DRIVE.match(u.path)):
        return {"provider": "drive", "embed": f"https://drive.google.com/file/d/{m.group(1)}/preview", "start": start, "end": end}
    return {"provider": "link", "embed": None, "start": start, "end": end}
