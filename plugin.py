"""Repo Orbit adapter (standalone third-party ihub plugin).

Local & SSH Git workspace radar:
- Discovers Git repositories across configured local roots and SSH hosts (via the
  local ssh command, reusing ~/.ssh/config aliases, keys and agent), folding satellite
  worktrees under their parent repository so workspaces stay clean and legible.
- Visualizes repository recency, commit velocity, and working-tree health in an
  interactive concentric Orbital Radar + Linear-style Matrix table.
- Provides a live slide-over Inspector (git status, diff --stat, recent commits,
  branches, worktrees) and safe one-click Git/OS actions (fetch, pull --ff-only,
  Finder, Terminal, VS Code).
"""

from __future__ import annotations

import importlib.util
import json
import mimetypes
import pathlib
import sys
from typing import Any

from fastapi import Body
from fastapi.responses import FileResponse, JSONResponse

from ihub.plugin_api import ToolError, clip, ok, translator

_HERE = pathlib.Path(__file__).resolve().parent
_PANEL_DIR = _HERE / "panel"


def _load_impl(name: str):
    spec = importlib.util.spec_from_file_location(f"ihub_plugin_repo_orbit_{name}", _HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


_SCAN_MOD = _load_impl("repo_orbit_scan")
_SCANNER = _SCAN_MOD.RepoOrbitScanner()
t = translator("repo-orbit")

_ASSET_TYPES = {
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
}
_ALLOWED_ASSETS = frozenset({"style.css", "orbit.js", "app.js"})


# ---------------------------------------------------------------- Wall card


HERO = """<!doctype html><meta charset="utf-8">
<style>
  :root { color-scheme: dark light; }
  * { box-sizing: border-box; }
  body {
    margin: 0; padding: 2px 1px 0; color: #e8ecf1; background: transparent;
    font: 12px/1.35 system-ui, -apple-system, "PingFang SC", sans-serif;
    -webkit-font-smoothing: antialiased; overflow: hidden;
    display: flex; flex-direction: column; height: 100vh; justify-content: space-between;
  }
  body.light { color: #111827; }
  .top { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
  .hero-num { font-size: 24px; font-weight: 600; letter-spacing: -0.6px; font-variant-numeric: tabular-nums; }
  .hero-sub { font-size: 10.5px; color: #94a3b8; margin-left: 4px; }
  body.light .hero-sub, body.light .meta, body.light .sub { color: #64748b; }
  .pills { display: flex; gap: 6px; align-items: center; }
  .chip { font-size: 10.5px; padding: 2px 7px; border-radius: 99px; font-variant-numeric: tabular-nums; font-weight: 500; }
  .chip.dirty { background: rgba(245,158,11,.18); color: #fbbf24; }
  .chip.sync { background: rgba(167,139,250,.18); color: #c4b5fd; }
  .chip.clean { background: rgba(52,211,153,.16); color: #34d399; }
  body.light .chip.dirty { color: #b45309; background: rgba(245,158,11,.15); }
  body.light .chip.sync { color: #6d28d9; background: rgba(139,92,246,.14); }
  body.light .chip.clean { color: #059669; background: rgba(16,185,129,.14); }
  .bars { display: flex; align-items: flex-end; gap: 2.5px; height: 22px; margin: 3px 0; }
  .bar { flex: 1; border-radius: 2px; background: rgba(56,189,248,.32); min-height: 2px; }
  .bar.today { background: #38bdf8; }
  .list { display: flex; flex-direction: column; gap: 3px; overflow: hidden; }
  .row { display: flex; align-items: center; justify-content: space-between; gap: 6px; font-size: 11px; white-space: nowrap; }
  .left { display: flex; align-items: center; gap: 5px; min-width: 0; }
  .dot { width: 6px; height: 6px; border-radius: 50%; flex: 0 0 auto; }
  .dot.conflict { background: #f43f5e; }
  .dot.dirty { background: #f59e0b; }
  .dot.unsynced { background: #a78bfa; }
  .dot.clean { background: #38bdf8; }
  .dot.dormant { background: #64748b; }
  .name { overflow: hidden; text-overflow: ellipsis; font-weight: 500; }
  .meta { font-size: 10.5px; color: #94a3b8; font-variant-numeric: tabular-nums; flex: 0 0 auto; }
  .sub { font-size: 11px; color: #94a3b8; }
</style>
<div class="top">
  <div>
    <span class="hero-num" id="vTotal">0</span>
    <span class="hero-sub" id="lRepos"></span>
  </div>
  <div class="pills" id="pills"></div>
</div>
<div class="bars" id="bars"></div>
<div class="list" id="list"></div>
<script>
  const $ = (id) => document.getElementById(id)
  const paint = (msg) => {
    const d = msg.data || {}
    document.body.classList.toggle('light', msg.theme === 'light')
    const L = d.labels || {}
    $('vTotal').textContent = String(d.total ?? 0)
    $('lRepos').textContent = L.repos || 'Repos'

    const pills = $('pills')
    pills.innerHTML = ''
    if ((d.dirty || 0) > 0) {
      const c = document.createElement('span')
      c.className = 'chip dirty'
      c.textContent = `${d.dirty} ${L.dirty || 'Dirty'}`
      pills.append(c)
    }
    if ((d.ahead || 0) > 0 || (d.behind || 0) > 0) {
      const c = document.createElement('span')
      c.className = 'chip sync'
      c.textContent = `↑${d.ahead || 0} ↓${d.behind || 0}`
      pills.append(c)
    }
    if (!pills.children.length && (d.total || 0) > 0) {
      const c = document.createElement('span')
      c.className = 'chip clean'
      c.textContent = `${d.commits14d || 0} ${L.commits14d || '14d'}`
      pills.append(c)
    }

    const bars = $('bars')
    bars.innerHTML = ''
    const series = Array.isArray(d.pulse) ? d.pulse : []
    const maxV = Math.max(1, ...series)
    series.forEach((v, i) => {
      const b = document.createElement('div')
      b.className = 'bar' + (i === series.length - 1 ? ' today' : '')
      b.style.height = `${v > 0 ? Math.max(16, Math.round((v / maxV) * 100)) : 8}%`
      bars.append(b)
    })

    const list = $('list')
    list.innerHTML = ''
    const items = Array.isArray(d.items) ? d.items : []
    if (!items.length) {
      const p = document.createElement('div')
      p.className = 'sub'
      p.textContent = d.total ? (L.clean || '') : (L.empty || '')
      list.append(p)
      return
    }
    for (const it of items.slice(0, 3)) {
      const row = document.createElement('div')
      row.className = 'row'
      const left = document.createElement('span')
      left.className = 'left'
      const dot = document.createElement('span')
      dot.className = `dot ${it.health || 'clean'}`
      const nm = document.createElement('span')
      nm.className = 'name'
      nm.textContent = it.name || ''
      left.append(dot, nm)
      const mt = document.createElement('span')
      mt.className = 'meta'
      mt.textContent = it.meta || ''
      row.append(left, mt)
      list.append(row)
    }
  }
  addEventListener('message', (event) => {
    const msg = event.data
    if (!msg || msg.type !== 'ihub:cell') return
    paint(msg)
  })
</script>
"""


def _status() -> str:
    snap = _SCANNER.snapshot()
    s = snap["summary"]
    if not s["total"]:
        return t("status.empty")
    if s["dirty"] == 0 and s["ahead_commits"] == 0 and s["behind_commits"] == 0:
        return t("status.clean", total=s["total"])
    return t(
        "status.summary",
        total=s["total"],
        dirty=s["dirty"],
        ahead=s["ahead_commits"],
        behind=s["behind_commits"],
    )


def _tiles() -> list[dict[str, Any]]:
    return [
        {
            "id": "repo-orbit.live",
            "zone": "status",
            "order": 58,
            "title": t("tile.orbit.title"),
            "source": "repo-orbit:live",
            "stale_after": 120,
            "refresh": 30,
            "href": "/?tool=repo-orbit",
            "group": "repo-orbit",
            "critical": False,
            "enabled": True,
            "params": {},
            "fetch": _fetch_tiles,
            "span": "md",
            "page": 1,
        }
    ]


def _repo_meta_tag(r: dict[str, Any]) -> str:
    parts: list[str] = [clip(r.get("branch") or "HEAD", 14)]
    if r.get("dirty_total"):
        parts.append(f"*{r['dirty_total']}")
    if r.get("ahead"):
        parts.append(f"↑{r['ahead']}")
    if r.get("behind"):
        parts.append(f"↓{r['behind']}")
    return " ".join(parts)


def _fetch_tiles(specs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    snap = _SCANNER.snapshot()
    s = snap["summary"]
    repos = snap["repos"]

    if not s["total"]:
        summary = t("tile.orbit.empty")
    elif s["dirty"] == 0 and s["ahead_commits"] == 0 and s["behind_commits"] == 0:
        summary = t("tile.orbit.clean")
    else:
        summary = t(
            "status.summary",
            total=s["total"],
            dirty=s["dirty"],
            ahead=s["ahead_commits"],
            behind=s["behind_commits"],
        )

    def _display_name(r: dict[str, Any]) -> str:
        prefix = f"{r['host']}:" if r.get("host") else ""
        return f"{prefix}{r['name']}"

    hero_items = [
        {
            "name": clip(_display_name(r), 24),
            "health": r["health"],
            "meta": _repo_meta_tag(r),
        }
        for r in repos[:3]
    ]
    detail = [{"text": f"{clip(_display_name(r), 24)} · {_repo_meta_tag(r)}"} for r in repos[:4]]

    status_level = "err" if s["conflicts"] > 0 else ("warn" if s["dirty"] > 0 else "ok")
    payload = ok(
        clip(summary, 80),
        status=status_level,
        detail=detail,
        updated_at=None,
        blocks=[
            {"label": t("tile.orbit.repos"), "value": str(s["total"])},
            {"label": t("tile.orbit.dirty"), "value": str(s["dirty"])},
            {"label": t("tile.orbit.commits14d"), "value": str(s["commits_14d"])},
        ],
        embed={
            "html": HERO,
            "data": {
                "total": s["total"],
                "dirty": s["dirty"],
                "ahead": s["ahead_commits"],
                "behind": s["behind_commits"],
                "commits14d": s["commits_14d"],
                "worktrees": s["worktrees"],
                "pulse": s["pulse_14d"],
                "items": hero_items,
                "labels": {
                    "repos": t("tile.orbit.repos"),
                    "dirty": t("tile.orbit.dirty"),
                    "commits14d": t("tile.orbit.commits14d"),
                    "clean": t("tile.orbit.clean"),
                    "empty": t("tile.orbit.empty"),
                },
            },
        },
    )
    return {spec["id"]: payload for spec in specs}


TOOL_META = {
    "ready": lambda: True,
    "status": _status,
    "tiles": _tiles,
}


# ---------------------------------------------------------------- HTTP routes


def _route_snapshot(refresh: int = 0) -> dict[str, Any]:
    return _SCANNER.snapshot(force=bool(refresh))


def _route_inspect(repo: str) -> dict[str, Any]:
    res = _SCANNER.inspect_repo(repo)
    if res is None:
        raise ToolError(t("error.repo_not_found"))
    return res


def _route_action(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ToolError(t("error.invalid_action"))
    action = str(payload.get("action") or "").strip()
    repo = str(payload.get("repo") or "").strip()
    res = _SCANNER.run_action(action, repo)
    code = res.get("error")
    if not res.get("ok") and code:
        error_keys = {
            "repo_not_found": "error.repo_not_found",
            "invalid_action": "error.invalid_action",
            "remote_unsupported": "error.remote_unsupported",
            "code_not_found": "error.code_not_found",
        }
        key = error_keys.get(str(code))
        if key:
            if code in ("repo_not_found", "invalid_action"):
                raise ToolError(t(key))
            return {"ok": False, "error": t(key), "code": code}
    return res


def _route_roots_get() -> dict[str, Any]:
    cfg = _SCAN_MOD.load_config()
    return {
        "ok": True,
        "roots": cfg["roots"],
        "max_depth": cfg["max_depth"],
        "ssh": cfg.get("ssh") or [],
        "config_path": str(_SCAN_MOD.config_path()),
    }


def _route_roots_save(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ToolError(t("error.invalid_action"))
    roots = payload.get("roots") or []
    if not isinstance(roots, list):
        raise ToolError(t("error.invalid_action"))
    try:
        depth = int(payload.get("max_depth") or 3)
    except (TypeError, ValueError):
        depth = 3
    if "ssh" in payload:
        ssh_entries = payload.get("ssh")
        if not isinstance(ssh_entries, list):
            raise ToolError(t("error.invalid_ssh"))
    else:
        ssh_entries = _SCAN_MOD.load_config().get("ssh") or []
    try:
        saved = _SCAN_MOD.save_config([str(r) for r in roots], max_depth=depth, ssh=ssh_entries)
    except ValueError:
        raise ToolError(t("error.invalid_ssh"))
    _SCANNER.invalidate()
    return {
        "ok": True,
        "roots": saved["roots"],
        "max_depth": saved["max_depth"],
        "ssh": saved.get("ssh") or [],
    }


def _route_asset(name: str):
    if not name or "/" in name or "\\" in name or ".." in name or name not in _ALLOWED_ASSETS:
        return JSONResponse(status_code=404, content={"ok": False, "error": t("error.invalid_asset")})
    target = (_PANEL_DIR / name).resolve()
    if _PANEL_DIR.resolve() not in target.parents or not target.is_file():
        return JSONResponse(status_code=404, content={"ok": False, "error": t("error.invalid_asset")})
    media = _ASSET_TYPES.get(target.suffix.lower()) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    return FileResponse(target, media_type=media)


# ---------------------------------------------------------------- MCP face


def mcp_status(refresh: int = 0) -> dict[str, Any]:
    snap = _SCANNER.snapshot(force=bool(refresh))
    return {
        "ok": True,
        "summary": snap["summary"],
        "roots": snap["roots"],
        "repos": [
            {
                "id": r["id"],
                "name": r["name"],
                "path": r["path"],
                "host": r.get("host") or "",
                "remote": bool(r.get("remote")),
                "branch": r["branch"],
                "health": r["health"],
                "dirty_total": r["dirty_total"],
                "ahead": r["ahead"],
                "behind": r["behind"],
                "worktrees": len(r["worktrees"]),
                "commits_14d": r["commits_14d"],
                "last_commit_subject": r["last_commit_subject"],
            }
            for r in snap["repos"][:40]
        ],
    }


def mcp_dirty() -> dict[str, Any]:
    snap = _SCANNER.snapshot()
    flagged = [
        {
            "id": r["id"],
            "name": r["name"],
            "path": r["path"],
            "host": r.get("host") or "",
            "remote": bool(r.get("remote")),
            "branch": r["branch"],
            "health": r["health"],
            "staged": r["staged"],
            "modified": r["modified"],
            "untracked": r["untracked"],
            "conflicts": r["conflicts"],
            "ahead": r["ahead"],
            "behind": r["behind"],
            "worktrees": r["worktrees"],
        }
        for r in snap["repos"]
        if r["health"] in ("conflict", "dirty", "unsynced")
    ]
    return {"ok": True, "count": len(flagged), "repos": flagged}


# ---------------------------------------------------------------- CLI face


def _cli_status() -> int:
    snap = _SCANNER.snapshot()
    s = snap["summary"]
    if not s["total"]:
        print(t("status.empty"))
        return 0
    print(
        t(
            "status.summary",
            total=s["total"],
            dirty=s["dirty"],
            ahead=s["ahead_commits"],
            behind=s["behind_commits"],
        )
    )
    for r in snap["repos"][:25]:
        wt = f"  wt={len(r['worktrees'])}" if r["worktrees"] else ""
        shown = f"{r['host']}:{r['name']}" if r.get("host") else r["name"]
        print(
            f"  [{r['health'][:4].upper():4s}] {clip(shown, 30):30s}  "
            f"{clip(r['branch'], 16):16s}  dirty={r['dirty_total']:<3d} "
            f"↑{r['ahead']} ↓{r['behind']}  14d={r['commits_14d']}{wt}"
        )
    return 0


def _cli_dirty() -> int:
    res = mcp_dirty()
    if not res["count"]:
        print(t("tile.orbit.clean"))
        return 0
    for r in res["repos"]:
        shown = f"{r['host']}:{r['name']}" if r.get("host") else r["name"]
        print(
            f"  [{r['health'].upper():8s}] {clip(shown, 30):30s}  {clip(r['branch'], 16):16s}  "
            f"+{r['staged']} ~{r['modified']} ?{r['untracked']}  ↑{r['ahead']} ↓{r['behind']}"
        )
    return 0


def _cli_fetch() -> int:
    res = _SCANNER.run_action("fetch_all")
    print(json.dumps(res, ensure_ascii=False))
    return 0
