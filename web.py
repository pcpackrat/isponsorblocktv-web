#!/usr/bin/env python3
"""iSponsorBlockTV device manager: list, pair, rename, remove devices; restart main container."""
import html
import json
import os
import sys
from urllib.parse import urlencode

import aiohttp
from aiohttp import web

sys.path.insert(0, "/app")
from iSponsorBlockTV import api_helpers, helpers  # noqa: E402
from iSponsorBlockTV.config_setup import create_web_session  # noqa: E402

DATA_DIR = os.environ.get("DATA_DIR", "/app/data")
CONFIG_FILE = os.path.join(DATA_DIR, "config.json")
TARGET = os.environ.get("TARGET_CONTAINER", "iSponsorBlockTV")
PORT = int(os.environ.get("PORT", "8098"))
DOCKER_SOCK = "/var/run/docker.sock"


def load_cfg():
    with open(CONFIG_FILE) as f:
        return json.load(f)


def save_cfg(cfg):
    tmp = CONFIG_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=4)
    os.replace(tmp, CONFIG_FILE)


async def restart_target():
    if not os.path.exists(DOCKER_SOCK):
        return False, "docker socket not mounted"
    conn = aiohttp.UnixConnector(path=DOCKER_SOCK)
    async with aiohttp.ClientSession(connector=conn) as s:
        async with s.post(f"http://docker/containers/{TARGET}/restart?t=5") as r:
            if r.status == 204:
                return True, f"{TARGET} restarted"
            return False, f"restart failed: HTTP {r.status} {await r.text()}"


async def target_status():
    if not os.path.exists(DOCKER_SOCK):
        return "unknown"
    try:
        conn = aiohttp.UnixConnector(path=DOCKER_SOCK)
        async with aiohttp.ClientSession(connector=conn) as s:
            async with s.get(f"http://docker/containers/{TARGET}/json") as r:
                if r.status != 200:
                    return f"HTTP {r.status}"
                st = (await r.json())["State"]
                return f"{st['Status']} (since {st['StartedAt'][:19].replace('T', ' ')} UTC)"
    except Exception as e:  # noqa: BLE001
        return f"error: {e}"


async def pair(code):
    config = helpers.Config(DATA_DIR)
    session = await create_web_session(config.use_proxy)
    try:
        api = api_helpers.ApiHelper(config, session)
        return await api.pair_with_code(code)
    finally:
        await session.close()


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>iSponsorBlockTV devices</title>
<style>
body{{font-family:system-ui,sans-serif;max-width:760px;margin:2rem auto;padding:0 1rem;background:#111;color:#ddd}}
h1{{font-size:1.4rem}} h2{{font-size:1.1rem;margin-top:2rem}}
table{{width:100%;border-collapse:collapse}} td,th{{padding:.5rem;border-bottom:1px solid #333;text-align:left}}
input[type=text]{{background:#222;color:#ddd;border:1px solid #444;padding:.4rem;border-radius:4px}}
button{{background:#2a6;color:#fff;border:0;padding:.45rem .9rem;border-radius:4px;cursor:pointer}}
button.del{{background:#a33}} button.alt{{background:#446}}
.msg{{padding:.6rem;border-radius:4px;margin:1rem 0}} .ok{{background:#1d3b24}} .err{{background:#4a1d1d}}
code{{color:#9cf}} small{{color:#888}} form{{display:inline}}
</style></head><body>
<h1>iSponsorBlockTV devices</h1>
<p><small>Container <code>{target}</code>: {status}</small></p>
{msg}
<table><tr><th>Name</th><th>Screen ID</th><th></th></tr>
{rows}
</table>

<h2>Add device</h2>
<p><small>On the TV: YouTube app &rarr; Settings &rarr; Link with TV code. Enter the code shown.</small></p>
<form method="post" action="/pair">
<input type="text" name="code" placeholder="TV code" required pattern="[0-9 -]+" autocomplete="off">
<input type="text" name="name" placeholder="Name (optional)">
<button>Pair</button>
</form>

<h2>Apply</h2>
<p><small>Changes take effect after the main container restarts. Pair, rename and remove restart it automatically.</small></p>
<form method="post" action="/restart"><button class="alt">Restart {target}</button></form>
</body></html>"""

ROW = """<tr><td><form method="post" action="/rename">
<input type="hidden" name="screen_id" value="{sid}">
<input type="text" name="name" value="{name}"> <button class="alt">Rename</button></form></td>
<td><code title="{sid}">{sid_short}</code></td>
<td><form method="post" action="/remove" onsubmit="return confirm('Remove {name}?')">
<input type="hidden" name="screen_id" value="{sid}"><button class="del">Remove</button></form></td></tr>"""


async def index(request):
    if not os.path.exists(CONFIG_FILE):
        return web.Response(
            status=500, content_type="text/html",
            text=f"<p>Config not found at <code>{html.escape(CONFIG_FILE)}</code>. "
                 "Mount the same data folder iSponsorBlockTV uses at /app/data, and run its setup once first.</p>")
    cfg = load_cfg()
    rows = "".join(
        ROW.format(
            sid=html.escape(d.get("screen_id", "")),
            sid_short=html.escape(d.get("screen_id", "")[:12]) + "&hellip;",
            name=html.escape(d.get("name", "")),
        )
        for d in cfg.get("devices", [])
    ) or '<tr><td colspan="3"><small>No devices</small></td></tr>'
    m = request.query.get("msg", "")
    msg = ""
    if m:
        cls = "err" if request.query.get("err") else "ok"
        msg = f'<div class="msg {cls}">{html.escape(m)}</div>'
    body = PAGE.format(target=html.escape(TARGET), status=html.escape(await target_status()),
                       msg=msg, rows=rows)
    return web.Response(text=body, content_type="text/html")


def back(msg, err=False):
    q = {"msg": msg}
    if err:
        q["err"] = "1"
    raise web.HTTPSeeOther(location="/?" + urlencode(q))


async def do_pair(request):
    form = await request.post()
    code = "".join(ch for ch in form.get("code", "") if ch.isdigit())
    if not code:
        back("Enter the TV code", True)
    try:
        dev = await pair(code)
    except Exception as e:  # noqa: BLE001
        back(f"Pairing failed: {e}", True)
    if not dev:
        back("Pairing failed. Check the code, or restart the YouTube app on the TV and get a new code.", True)
    name = form.get("name", "").strip() or dev["name"]
    cfg = load_cfg()
    devices = cfg.setdefault("devices", [])
    for d in devices:
        if d.get("screen_id") == dev["screen_id"]:
            d["name"] = name
            break
    else:
        devices.append({"screen_id": dev["screen_id"], "name": name})
    save_cfg(cfg)
    ok, rmsg = await restart_target()
    back(f"Paired '{name}'. {rmsg}", not ok)


async def do_rename(request):
    form = await request.post()
    sid, name = form.get("screen_id", ""), form.get("name", "").strip()
    if not name:
        back("Name cannot be empty", True)
    cfg = load_cfg()
    for d in cfg.get("devices", []):
        if d.get("screen_id") == sid:
            d["name"] = name
            save_cfg(cfg)
            ok, rmsg = await restart_target()
            back(f"Renamed to '{name}'. {rmsg}", not ok)
    back("Device not found", True)


async def do_remove(request):
    form = await request.post()
    sid = form.get("screen_id", "")
    cfg = load_cfg()
    before = len(cfg.get("devices", []))
    cfg["devices"] = [d for d in cfg.get("devices", []) if d.get("screen_id") != sid]
    if len(cfg["devices"]) == before:
        back("Device not found", True)
    save_cfg(cfg)
    ok, rmsg = await restart_target()
    back(f"Removed. {rmsg}", not ok)


async def do_restart(request):
    ok, rmsg = await restart_target()
    back(rmsg, not ok)


app = web.Application()
app.add_routes([
    web.get("/", index),
    web.post("/pair", do_pair),
    web.post("/rename", do_rename),
    web.post("/remove", do_remove),
    web.post("/restart", do_restart),
])

if __name__ == "__main__":
    web.run_app(app, host="0.0.0.0", port=PORT)
