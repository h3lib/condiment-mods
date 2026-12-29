#!/usr/bin/env python3
"""Fetches the newest release of every mod in mods.json and writes index.json, the list that Condiment's patcher reads.

    python3 update.py

In mods.json: "repo" and "asset" say which file of which GitHub releases (pre-releases count), "also" names files that go with it, such as
licences. The rest is what the patcher shows; it can also have "needs" and "conflicts", lists of ids. The asset is a .qmod with one .so.
"""
import hashlib
import io
import json
import os
import re
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SHOWN = "name", "author", "description", "home", "license", "tags", "needs", "conflicts"
FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._ -]{0,127}")   # the patcher leaves out a mod with another name


def get(url):
    headers = {"User-Agent": "h3lib-condiment-mods"}
    if url.startswith("https://api.github.com/") and os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=120) as r:
        return r.read()


def download(release, name):
    asset = next(a for a in release["assets"] if a["name"] == name)
    data = get(asset["browser_download_url"])
    if asset.get("digest") != "sha256:" + hashlib.sha256(data).hexdigest():
        raise SystemExit(f"{name}: the download isn't what GitHub says it is")
    return data


def entry(mod, old):
    releases = json.loads(get(f"https://api.github.com/repos/{mod['repo']}/releases"))
    ready = [r for r in releases if not r["draft"] and mod["asset"] in [a["name"] for a in r["assets"]]]
    if not ready:
        raise SystemExit(f"{mod['repo']} has no release with {mod['asset']}")
    release = max(ready, key=lambda r: r["published_at"])
    version = release["tag_name"].removeprefix("v")
    folder = ROOT / "mods" / mod["id"]
    shown = {k: mod[k] for k in SHOWN if k in mod}
    if (folder / "icon.png").exists():
        shown["icon"] = f"mods/{mod['id']}/icon.png"
    if old and old["version"] == version:
        kept = {k: old[k] for k in ("id", "version", "file", "path", "size", "sha256", "game")}
        return kept | shown

    qmod = zipfile.ZipFile(io.BytesIO(download(release, mod["asset"])))
    about = json.loads(qmod.read("mod.json"))
    if len(about["modFiles"]) != 1 or about.get("lateModFiles") or about.get("libraryFiles") or about.get("fileCopies"):
        raise SystemExit(f"{mod['asset']}: Condiment takes one .so and nothing else")
    name = about["modFiles"][0]
    if not FILE.fullmatch(name) or not name.endswith(".so"):
        raise SystemExit(f"{name}: not a name the patcher takes")
    if old and old["file"] != name:
        raise SystemExit(f"{old['file']} is now called {name}: the patcher would keep both")
    data = qmod.read(name)
    if len(data) > 95 * 1024 * 1024:
        raise SystemExit(f"{name}: too big for GitHub")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(data)
    for f in mod.get("also", []):
        (folder / f).write_bytes(download(release, f))
    print(f"{mod['id']} {version}")
    return {"id": mod["id"], "version": version, "file": name, "path": f"mods/{mod['id']}/{name}", "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(), "game": about["packageVersion"]} | shown


index = ROOT / "index.json"
before = {m["id"]: m for m in json.loads(index.read_text(encoding="utf-8"))["mods"]} if index.exists() else {}
mods = [entry(m, before.get(m["id"])) for m in json.loads((ROOT / "mods.json").read_text(encoding="utf-8"))]
index.write_text(json.dumps({"format": 1, "mods": mods}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
