"""Builds the Windows download: the app with its own copy of Python, so nothing needs installing.

  python package.py        writes dist/JAGS-Combat-Viewer-Windows.zip
"""
import io, os, shutil, subprocess, sys, urllib.request, zipfile

PYTHON = "3.13.5"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "dist", "JAGS Combat Viewer")
APP = ("app.py", "design.py", "engine.py", "shared.py", "sheets.py", "simulate.py", "story.py", "tactics.py", "Ships and Battle Setup.xlsx", "Rebalance draft.xlsx")

shutil.rmtree(OUT, ignore_errors=True); os.makedirs(os.path.join(OUT, "app"))
with urllib.request.urlopen(f"https://api.nuget.org/v3-flatcontainer/python/{PYTHON}/python.{PYTHON}.nupkg") as r: raw = r.read()
with zipfile.ZipFile(io.BytesIO(raw)) as z:        # Python's own Windows package; its tools folder is a complete Python
    for n in z.namelist():
        if n.startswith("tools/") and not n.endswith("/") and "/test/" not in n:
            path = os.path.join(OUT, "python", *n.split("/")[1:]); os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f: f.write(z.read(n))
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--only-binary=:all:", "--platform", "win_amd64", "--python-version", PYTHON[:4], "--implementation", "cp",
                "--target", os.path.join(OUT, "python", "Lib", "site-packages"), "-r", os.path.join(HERE, "requirements.txt")], check=True)
for n in APP: shutil.copy(os.path.join(HERE, n), os.path.join(OUT, "app"))
shutil.copytree(os.path.join(HERE, "ui"), os.path.join(OUT, "app", "ui"))
for n in ("Start (Windows).bat", "README.md"): shutil.copy(os.path.join(HERE, n), OUT)
target = os.path.join(HERE, "dist", "JAGS-Combat-Viewer-Windows")
shutil.make_archive(target, "zip", os.path.join(HERE, "dist"), "JAGS Combat Viewer")
print(f"{target}.zip, {os.path.getsize(target + '.zip') / 1e6:.0f} MB")
