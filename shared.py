"""The group's shared ship list: a Google Sheet, read and added to through its link.

Two kinds of link work. A web app link (from ui/google-sheet.gs, set up once by the sheet's owner) reads and saves.
A plain link to the sheet only reads, and only when anyone with the link may view it."""
import io, json, re, urllib.error, urllib.request
from urllib.parse import urlparse
import openpyxl
from design import Problem

WEB_APP, SHEET = "script.google.com", "docs.google.com"
WAIT = 45                                       # a web app that has been idle can take a while to answer


class Unreachable(Problem):
    """The sheet could not be reached, which may pass."""


def kind(link):
    """"app" for a web app link, "sheet" for a link to the spreadsheet itself."""
    u = urlparse(link)
    if u.scheme == "https" and u.netloc == WEB_APP and u.path.rstrip("/").endswith("/exec"): return "app"
    if u.scheme == "https" and u.netloc == SHEET and re.search(r"/spreadsheets/d/[\w-]{20,}", u.path): return "sheet"
    raise Problem("That is not a link the viewer can use. It needs the web app link that ends in /exec, or a link to the Google Sheet.")


def export(link): return re.match(r"https://[^/]+/spreadsheets/(?:u/\d+/)?d/[\w-]+", link)[0] + "/export?format=xlsx"


def fetch(url, body=None):
    q = urllib.request.Request(url, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json", "User-Agent": "JAGS-Combat-Viewer"})
    try:
        with urllib.request.urlopen(q, timeout=WAIT) as r: return r.read(30_000_000)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404): return b""      # a sign-in page or nothing there
        raise Unreachable(f"Google answered with an error ({e.code}). Try again in a minute.")
    except (urllib.error.URLError, OSError): raise Unreachable("Google could not be reached. Check the internet connection, then try again.")


def ask(link, body=None):
    """Asks a web app link. Returns (the sheet as .xlsx, the address of the sheet)."""
    raw = fetch(link, body)
    try: got = json.loads(raw)
    except ValueError: raise Unreachable("The shared list's link did not answer the viewer. Whoever set it up should check that the web app's “Who has access” is set to Anyone.")
    if got.get("error"): raise Problem(got["error"])
    return workbook(got["tabs"]), got.get("url") or ""


def download(link):
    """A sheet that anyone with the link may view, as .xlsx, or None if it is private."""
    raw = fetch(export(link)); return raw if raw[:2] == b"PK" else None


def workbook(tabs):
    wb = openpyxl.Workbook(); wb.remove(wb.active)
    for name, rows in tabs.items():
        ws = wb.create_sheet(name)
        for r, row in enumerate(rows, 1):
            for c, v in enumerate(row, 1):
                if v in ("", None): continue
                cell = ws.cell(r, c, v)
                if isinstance(v, str): cell.data_type = "s"      # text, even if it starts with =
    out = io.BytesIO(); wb.save(out); return out.getvalue()
