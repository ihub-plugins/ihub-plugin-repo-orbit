"""Local Git workspace scanner, worktree folder, and safe action runner for repo-orbit."""

from __future__ import annotations

import concurrent.futures
import datetime
import json
import os
import pathlib
import re
import shutil
import subprocess
import threading
import time
from typing import Any

_SKIP_DIRS = frozenset({
    ".git", "node_modules", ".venv", "venv", ".env", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "dist", "build", "target", ".next", ".nuxt",
    ".output", ".cache", ".turbo", "Pods", "DerivedData", ".Trash", "Library",
    "vendor", "coverage", ".idea", ".vscode",
})

_DEFAULT_ROOT_CANDIDATES = ("Projects", "Code", "Workspace", "Workspaces", "Developer", "src")


# ---------------- Config & Host Theme ----------------


def config_dir() -> pathlib.Path:
    root = os.environ.get("IHUB_CONFIG_DIR") or str(pathlib.Path.home() / ".ihub")
    p = pathlib.Path(root).expanduser()
    p.mkdir(parents=True, exist_ok=True)
    return p


def config_path() -> pathlib.Path:
    return config_dir() / "repo-orbit.json"


def host_theme() -> str:
    sf = config_dir() / "settings.json"
    if not sf.is_file():
        return "dark"
    try:
        data = json.loads(sf.read_text(encoding="utf-8"))
        t = str(data.get("theme") or data.get("ui_theme") or "dark").lower()
        return "light" if t == "light" else "dark"
    except Exception:
        return "dark"


def default_roots() -> list[str]:
    env_roots = (os.environ.get("REPO_ORBIT_ROOTS") or "").strip()
    if env_roots:
        out = []
        for raw in env_roots.split(os.pathsep):
            p = pathlib.Path(raw.strip()).expanduser()
            if p.is_dir():
                out.append(str(p.resolve()))
        if out:
            return out
    home = pathlib.Path.home()
    found = []
    for name in _DEFAULT_ROOT_CANDIDATES:
        p = home / name
        if p.is_dir():
            found.append(str(p.resolve()))
    return found


def load_config() -> dict[str, Any]:
    env_roots = (os.environ.get("REPO_ORBIT_ROOTS") or "").strip()
    if env_roots:
        return {"roots": default_roots(), "max_depth": 3}
    path = config_path()
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                roots = [
                    str(pathlib.Path(r).expanduser())
                    for r in (raw.get("roots") or [])
                    if isinstance(r, str) and r.strip()
                ]
                depth = max(1, min(5, int(raw.get("max_depth") or 3)))
                if roots:
                    return {"roots": roots, "max_depth": depth}
        except Exception:
            pass
    return {"roots": default_roots(), "max_depth": 3}


def save_config(roots: list[str], max_depth: int = 3) -> dict[str, Any]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for r in roots:
        if not isinstance(r, str) or not r.strip():
            continue
        p = pathlib.Path(r.strip()).expanduser()
        if not p.is_dir():
            continue
        resolved = str(p.resolve())
        if resolved not in seen:
            seen.add(resolved)
            cleaned.append(resolved)
    cfg = {"roots": cleaned, "max_depth": max(1, min(5, int(max_depth)))}
    config_path().write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


# ---------------- Git Helpers ----------------


def _run_git(cwd: pathlib.Path, args: list[str], timeout: float = 4.0) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"},
        )
        return proc.returncode, proc.stdout, proc.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, "", str(exc)


def _normalize_remote_url(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    if s.startswith("git@"):
        # git@github.com:user/repo.git -> https://github.com/user/repo
        m = re.match(r"^git@([^:]+):(.+?)(?:\.git)?$", s)
        if m:
            return f"https://{m.group(1)}/{m.group(2)}"
    if s.startswith(("https://", "http://")):
        return re.sub(r"\.git$", "", s)
    return ""


def _parse_porcelain_v2(out: str) -> dict[str, Any]:
    branch = ""
    oid = ""
    upstream = ""
    ahead = behind = 0
    staged = modified = untracked = conflicts = 0
    files: list[dict[str, str]] = []

    for line in out.splitlines():
        if line.startswith("# branch.head "):
            branch = line[len("# branch.head ") :].strip()
        elif line.startswith("# branch.oid "):
            oid = line[len("# branch.oid ") :].strip()
        elif line.startswith("# branch.upstream "):
            upstream = line[len("# branch.upstream ") :].strip()
        elif line.startswith("# branch.ab "):
            parts = line[len("# branch.ab ") :].split()
            for p in parts:
                if p.startswith("+"):
                    try:
                        ahead = int(p[1:])
                    except ValueError:
                        pass
                elif p.startswith("-"):
                    try:
                        behind = int(p[1:])
                    except ValueError:
                        pass
        elif line.startswith(("1 ", "2 ")):
            # Ordinary or renamed entry: "1 XY sub ..."
            xy = line[2:4]
            x, y = xy[0], xy[1]
            if x != ".":
                staged += 1
            if y != ".":
                modified += 1
            path_part = line.split("\t")[0].split(" ")[-1]
            if len(files) < 16:
                files.append({"code": xy, "path": path_part})
        elif line.startswith("u "):
            conflicts += 1
            path_part = line.split(" ")[-1]
            if len(files) < 16:
                files.append({"code": "UU", "path": path_part})
        elif line.startswith("? "):
            untracked += 1
            if len(files) < 16:
                files.append({"code": "??", "path": line[2:]})

    if branch == "(detached)":
        branch = f"@{oid[:7]}" if oid and oid != "(initial)" else "detached"

    return {
        "branch": branch or "HEAD",
        "oid": oid[:7] if oid and oid != "(initial)" else "",
        "upstream": upstream,
        "ahead": ahead,
        "behind": behind,
        "staged": staged,
        "modified": modified,
        "untracked": untracked,
        "conflicts": conflicts,
        "dirty_total": staged + modified + untracked + conflicts,
        "files": files,
    }


def _parse_worktrees(repo_path: pathlib.Path) -> list[dict[str, Any]]:
    rc, out, _ = _run_git(repo_path, ["worktree", "list", "--porcelain"], timeout=3.0)
    if rc != 0 or not out:
        return []
    blocks = [b.strip() for b in out.strip().split("\n\n") if b.strip()]
    main_real = str(repo_path.resolve())
    wts: list[dict[str, Any]] = []
    for blk in blocks:
        wt_path = ""
        branch = ""
        detached = False
        for ln in blk.splitlines():
            if ln.startswith("worktree "):
                wt_path = ln[len("worktree ") :].strip()
            elif ln.startswith("branch "):
                ref = ln[len("branch ") :].strip()
                branch = ref.replace("refs/heads/", "")
            elif ln == "detached":
                detached = True
        if not wt_path:
            continue
        try:
            wt_real = str(pathlib.Path(wt_path).resolve())
        except OSError:
            wt_real = wt_path
        if wt_real == main_real:
            continue
        # Quick dirty check on satellite worktree
        wt_dirty = 0
        if pathlib.Path(wt_path).is_dir():
            wrc, wout, _ = _run_git(pathlib.Path(wt_path), ["status", "--porcelain"], timeout=2.0)
            if wrc == 0 and wout:
                wt_dirty = len([x for x in wout.splitlines() if x.strip()])
        wts.append({
            "name": pathlib.Path(wt_path).name,
            "path": wt_path,
            "branch": branch or ("detached" if detached else "HEAD"),
            "dirty": wt_dirty,
        })
    return wts


def _inspect_repo_summary(repo_path: pathlib.Path, root_label: str) -> dict[str, Any] | None:
    rc, status_out, _ = _run_git(repo_path, ["status", "--porcelain=v2", "--branch"], timeout=4.0)
    if rc != 0:
        return None
    st = _parse_porcelain_v2(status_out)

    # Latest commit metadata
    last_hash = last_author = last_subject = ""
    last_ts = 0
    rc_l, log_out, _ = _run_git(repo_path, ["log", "-n", "1", "--format=%h%x1f%ct%x1f%an%x1f%s"], timeout=3.0)
    if rc_l == 0 and log_out.strip():
        parts = log_out.strip().split("\x1f", 3)
        if len(parts) == 4:
            last_hash = parts[0]
            try:
                last_ts = int(parts[1]) * 1000
            except ValueError:
                last_ts = 0
            last_author = parts[2]
            last_subject = parts[3]

    # 14-day commit pulse (array of 14 ints, oldest -> today)
    now_dt = datetime.datetime.now()
    today_date = now_dt.date()
    pulse = [0] * 14
    rc_p, pulse_out, _ = _run_git(
        repo_path,
        ["log", "--since=14 days ago", "--format=%ct", "-n", "300"],
        timeout=3.0,
    )
    if rc_p == 0 and pulse_out:
        for ln in pulse_out.splitlines():
            ln = ln.strip()
            if not ln.isdigit():
                continue
            d = datetime.date.fromtimestamp(int(ln))
            delta = (today_date - d).days
            if 0 <= delta < 14:
                pulse[13 - delta] += 1

    # Stash count
    stashes = 0
    rc_s, stash_out, _ = _run_git(repo_path, ["stash", "list"], timeout=2.0)
    if rc_s == 0 and stash_out.strip():
        stashes = len(stash_out.splitlines())

    # Remote URL
    remote_web = ""
    rc_r, rem_out, _ = _run_git(repo_path, ["remote", "get-url", "origin"], timeout=2.0)
    if rc_r == 0 and rem_out.strip():
        remote_web = _normalize_remote_url(rem_out.strip())

    # Satellite worktrees
    worktrees = _parse_worktrees(repo_path)

    now_ms = int(time.time() * 1000)
    age_hours = (now_ms - last_ts) / 3_600_000.0 if last_ts > 0 else 9999.0
    if age_hours <= 24:
        orbit_ring = 0  # Hot (<24h)
    elif age_hours <= 24 * 7:
        orbit_ring = 1  # Warm (1-7d)
    elif age_hours <= 24 * 30:
        orbit_ring = 2  # Cool (7-30d)
    else:
        orbit_ring = 3  # Dormant (30d+)

    if st["conflicts"] > 0:
        health = "conflict"
    elif st["dirty_total"] > 0:
        health = "dirty"
    elif st["ahead"] > 0 or st["behind"] > 0:
        health = "unsynced"
    elif orbit_ring == 3:
        health = "dormant"
    else:
        health = "clean"

    return {
        "name": repo_path.name,
        "path": str(repo_path),
        "root": root_label,
        "branch": st["branch"],
        "oid": st["oid"] or last_hash,
        "upstream": st["upstream"],
        "ahead": st["ahead"],
        "behind": st["behind"],
        "staged": st["staged"],
        "modified": st["modified"],
        "untracked": st["untracked"],
        "conflicts": st["conflicts"],
        "dirty_total": st["dirty_total"],
        "files": st["files"],
        "stashes": stashes,
        "worktrees": worktrees,
        "last_commit_ts": last_ts,
        "last_commit_hash": last_hash,
        "last_commit_author": last_author,
        "last_commit_subject": last_subject,
        "age_hours": round(age_hours, 1),
        "orbit_ring": orbit_ring,
        "pulse_14d": pulse,
        "commits_14d": sum(pulse),
        "remote_url": remote_web,
        "health": health,
    }


def _discover_repos(roots: list[str], max_depth: int = 3) -> list[tuple[pathlib.Path, str]]:
    found: list[tuple[pathlib.Path, str]] = []
    seen: set[str] = set()

    def _walk(cur: pathlib.Path, depth: int, root_label: str) -> None:
        dot_git = cur / ".git"
        if dot_git.is_dir():
            # Main Git repository
            real = str(cur.resolve())
            if real not in seen:
                seen.add(real)
                found.append((cur.resolve(), root_label))
            return
        if dot_git.is_file():
            # Worktree checkout — skip as top-level repo (folded under its parent via git worktree list)
            return
        if depth <= 0:
            return
        try:
            entries = sorted(os.scandir(cur), key=lambda e: e.name.lower())
        except OSError:
            return
        for entry in entries:
            name = entry.name
            if name in _SKIP_DIRS or (name.startswith(".") and name != ".github"):
                continue
            try:
                if not entry.is_dir(follow_symlinks=False):
                    continue
            except OSError:
                continue
            _walk(pathlib.Path(entry.path), depth - 1, root_label)

    for raw in roots:
        p = pathlib.Path(raw).expanduser()
        if not p.is_dir():
            continue
        _walk(p, max_depth, p.name)
    return found


# ---------------- Main Scanner & Actions ----------------


class RepoOrbitScanner:
    """Thread-safe local Git workspace scanner with TTL cache and safe action execution."""

    def __init__(self, ttl_sec: float = 20.0) -> None:
        self._ttl = ttl_sec
        self._lock = threading.Lock()
        self._cache_ts = 0.0
        self._cache_snap: dict[str, Any] | None = None
        self._known_paths: set[str] = set()

    def invalidate(self) -> None:
        with self._lock:
            self._cache_ts = 0.0

    def snapshot(self, *, force: bool = False) -> dict[str, Any]:
        now = time.time()
        with self._lock:
            if not force and self._cache_snap is not None and (now - self._cache_ts) < self._ttl:
                return self._cache_snap

        cfg = load_config()
        roots = cfg["roots"]
        max_depth = cfg["max_depth"]
        discovered = _discover_repos(roots, max_depth=max_depth)

        repos: list[dict[str, Any]] = []
        if discovered:
            workers = min(8, max(1, len(discovered)))
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
                futs = [ex.submit(_inspect_repo_summary, p, rlabel) for p, rlabel in discovered]
                for fut in concurrent.futures.as_completed(futs):
                    try:
                        item = fut.result()
                        if item is not None:
                            repos.append(item)
                    except Exception:
                        pass

        # Sort by urgency (conflict > dirty > unsynced) then recency
        priority = {"conflict": 0, "dirty": 1, "unsynced": 2, "clean": 3, "dormant": 4}
        repos.sort(key=lambda r: (priority.get(r["health"], 9), -r["last_commit_ts"], r["name"].lower()))

        total_dirty = sum(1 for r in repos if r["dirty_total"] > 0)
        total_conflicts = sum(1 for r in repos if r["conflicts"] > 0)
        total_ahead = sum(r["ahead"] for r in repos)
        total_behind = sum(r["behind"] for r in repos)
        total_worktrees = sum(len(r["worktrees"]) for r in repos)
        total_stashes = sum(r["stashes"] for r in repos)
        pulse_total = [0] * 14
        for r in repos:
            for i in range(14):
                pulse_total[i] += r["pulse_14d"][i]

        snap = {
            "ok": True,
            "ts": int(time.time() * 1000),
            "theme": host_theme(),
            "roots": roots,
            "max_depth": max_depth,
            "summary": {
                "total": len(repos),
                "dirty": total_dirty,
                "conflicts": total_conflicts,
                "unsynced": sum(1 for r in repos if r["ahead"] > 0 or r["behind"] > 0),
                "clean": sum(1 for r in repos if r["health"] == "clean"),
                "dormant": sum(1 for r in repos if r["health"] == "dormant"),
                "ahead_commits": total_ahead,
                "behind_commits": total_behind,
                "worktrees": total_worktrees,
                "stashes": total_stashes,
                "commits_14d": sum(pulse_total),
                "pulse_14d": pulse_total,
            },
            "repos": repos,
        }

        with self._lock:
            self._cache_snap = snap
            self._cache_ts = time.time()
            self._known_paths = {r["path"] for r in repos}
            for r in repos:
                for wt in r["worktrees"]:
                    self._known_paths.add(wt["path"])
        return snap

    def _validate_repo(self, repo_path: str) -> pathlib.Path | None:
        if not self._known_paths:
            self.snapshot()
        try:
            resolved = str(pathlib.Path(repo_path).expanduser().resolve())
        except OSError:
            return None
        with self._lock:
            allowed = resolved in self._known_paths or repo_path in self._known_paths
        if not allowed:
            return None
        p = pathlib.Path(resolved)
        return p if p.is_dir() else None

    def inspect_repo(self, repo_path: str) -> dict[str, Any] | None:
        p = self._validate_repo(repo_path)
        if p is None:
            return None
        rc_s, st_short, _ = _run_git(p, ["status", "--short"], timeout=3.0)
        rc_d, diff_stat, _ = _run_git(p, ["diff", "--stat", "HEAD"], timeout=3.0)
        if rc_d != 0:
            _, diff_stat, _ = _run_git(p, ["diff", "--stat"], timeout=3.0)
        rc_l, log_out, _ = _run_git(p, ["log", "-n", "10", "--format=%h%x1f%ct%x1f%an%x1f%s"], timeout=3.0)
        commits: list[dict[str, Any]] = []
        if rc_l == 0 and log_out:
            for ln in log_out.splitlines():
                parts = ln.split("\x1f", 3)
                if len(parts) == 4:
                    commits.append({
                        "hash": parts[0],
                        "ts": int(parts[1]) * 1000 if parts[1].isdigit() else 0,
                        "author": parts[2],
                        "subject": parts[3],
                    })
        _, branches_out, _ = _run_git(p, ["branch", "--format=%(refname:short)"], timeout=2.0)
        branches = [b.strip() for b in branches_out.splitlines() if b.strip()][:12]
        return {
            "ok": True,
            "path": str(p),
            "status_short": st_short.strip() if rc_s == 0 else "",
            "diff_stat": diff_stat.strip(),
            "commits": commits,
            "branches": branches,
        }

    def run_action(self, action: str, repo_path: str = "") -> dict[str, Any]:
        act = (action or "").strip().lower()
        if act == "fetch_all":
            snap = self.snapshot()
            repos = [pathlib.Path(r["path"]) for r in snap["repos"]]
            ok_cnt = fail_cnt = 0
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, max(1, len(repos)))) as ex:
                futs = [ex.submit(_run_git, p, ["fetch", "--all", "--prune"], 15.0) for p in repos]
                for fut in concurrent.futures.as_completed(futs):
                    rc, _, _ = fut.result()
                    if rc == 0:
                        ok_cnt += 1
                    else:
                        fail_cnt += 1
            self.invalidate()
            return {"ok": True, "action": "fetch_all", "fetched": ok_cnt, "failed": fail_cnt}

        p = self._validate_repo(repo_path)
        if p is None:
            return {"ok": False, "error": "repo_not_found"}

        if act == "fetch":
            rc, out, err = _run_git(p, ["fetch", "--all", "--prune"], timeout=20.0)
            self.invalidate()
            return {"ok": rc == 0, "action": "fetch", "output": (out or err).strip()[:400]}

        if act == "pull":
            rc, out, err = _run_git(p, ["pull", "--ff-only"], timeout=20.0)
            self.invalidate()
            return {"ok": rc == 0, "action": "pull", "output": (out or err).strip()[:400]}

        if act == "open_finder":
            subprocess.Popen(["open", str(p)])
            return {"ok": True, "action": "open_finder", "target": str(p)}

        if act == "open_terminal":
            subprocess.Popen(["open", "-a", "Terminal", str(p)])
            return {"ok": True, "action": "open_terminal", "target": str(p)}

        if act == "open_vscode":
            if shutil.which("code"):
                subprocess.Popen(["code", str(p)])
            else:
                subprocess.Popen(["open", "-a", "Visual Studio Code", str(p)])
            return {"ok": True, "action": "open_vscode", "target": str(p)}

        return {"ok": False, "error": "invalid_action"}
