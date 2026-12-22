"""Local & SSH Git workspace scanner, worktree folder, and safe action runner for repo-orbit."""

from __future__ import annotations

import concurrent.futures
import datetime
import json
import os
import pathlib
import posixpath
import re
import shlex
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

_SSH_HOST_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.@\-:\[\]]*$")


# ---------------- Config & Host Theme ----------------


def config_dir() -> pathlib.Path:
    root = os.environ.get("IHUB_CONFIG_DIR") or str(pathlib.Path.home() / ".ihub")
    p = pathlib.Path(root).expanduser()
    p.mkdir(parents=True, exist_ok=True)
    return p


def config_path() -> pathlib.Path:
    return config_dir() / "repo-orbit.json"


def host_theme() -> str:
    """Read ihub's active wall theme (``dark`` | ``light``) from ``wall.yaml``."""
    wall = config_dir() / "wall.yaml"
    try:
        for line in wall.read_text(encoding="utf-8", errors="ignore").splitlines():
            text = line.split("#", 1)[0].strip()
            if not text.startswith("theme:"):
                continue
            value = text.split(":", 1)[1].strip().strip("'\"").lower()
            if value in ("light", "dark"):
                return value
    except OSError:
        pass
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


def _valid_ssh_host(host: str) -> bool:
    return bool(host) and len(host) <= 200 and not host.startswith("-") and bool(_SSH_HOST_RE.match(host))


def _normalize_ssh_root(raw: Any) -> str:
    if not isinstance(raw, str):
        raise ValueError("ssh root must be a string")
    s = raw.strip()
    if not s or any(ord(ch) < 32 for ch in s):
        raise ValueError("invalid ssh root")
    if not (s.startswith("/") or s == "~" or s.startswith("~/")):
        raise ValueError("ssh root must be absolute or start with ~/")
    s = s.rstrip("/") or "/"
    if s.startswith("~") and not (s == "~" or s.startswith("~/")):
        raise ValueError("invalid ssh root")
    return s


def _normalize_ssh_entries(raw: Any, default_depth: int = 3) -> list[dict[str, Any]]:
    """Normalize configured SSH scan entries into flat {host, root, max_depth} records."""
    out: list[dict[str, Any]] = []
    if raw is None:
        return out
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        raise ValueError("ssh config must be a list")
    seen: set[tuple[str, str]] = set()
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("ssh entry must be an object")
        host = str(item.get("host") or "").strip()
        if not _valid_ssh_host(host):
            raise ValueError("invalid ssh host")
        raw_roots = item.get("roots")
        if raw_roots is None:
            raw_roots = [item.get("root")] if item.get("root") else []
        if isinstance(raw_roots, str):
            raw_roots = [raw_roots]
        if not isinstance(raw_roots, list) or not raw_roots:
            raise ValueError("ssh root required")
        depth_raw = item.get("max_depth", default_depth)
        try:
            depth = int(depth_raw)
        except (TypeError, ValueError):
            depth = default_depth
        depth = max(1, min(5, depth))
        for r in raw_roots:
            root = _normalize_ssh_root(r)
            key = (host, root)
            if key in seen:
                continue
            seen.add(key)
            out.append({"host": host, "root": root, "max_depth": depth})
    return out


def _parse_env_ssh(default_depth: int = 3) -> list[dict[str, Any]]:
    raw = (os.environ.get("REPO_ORBIT_SSH") or "").strip()
    if not raw:
        return []
    entries: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for part in raw.split(";"):
        part = part.strip()
        if not part or ":" not in part:
            continue
        host, root = part.split(":", 1)
        host = host.strip()
        root = root.strip()
        if not _valid_ssh_host(host):
            continue
        try:
            root = _normalize_ssh_root(root)
        except ValueError:
            continue
        if (host, root) in seen:
            continue
        seen.add((host, root))
        entries.append({"host": host, "root": root, "max_depth": max(1, min(5, int(default_depth)))})
    return entries


def load_config() -> dict[str, Any]:
    path = config_path()
    roots = default_roots()
    depth = 3
    ssh: list[dict[str, Any]] = []

    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                file_roots = [
                    str(pathlib.Path(r).expanduser())
                    for r in (raw.get("roots") or [])
                    if isinstance(r, str) and r.strip()
                ]
                try:
                    depth = max(1, min(5, int(raw.get("max_depth") or 3)))
                except (TypeError, ValueError):
                    depth = 3
                if file_roots:
                    roots = file_roots
                ssh_raw = raw.get("ssh")
                if ssh_raw is None:
                    ssh_raw = raw.get("ssh_targets")
                try:
                    ssh = _normalize_ssh_entries(ssh_raw or [], default_depth=depth)
                except ValueError:
                    ssh = []
        except Exception:
            pass

    env_roots = (os.environ.get("REPO_ORBIT_ROOTS") or "").strip()
    if env_roots:
        env_list = default_roots()
        if env_list:
            roots = env_list
    env_ssh = (os.environ.get("REPO_ORBIT_SSH") or "").strip()
    if env_ssh:
        parsed = _parse_env_ssh(default_depth=depth)
        if parsed:
            ssh = parsed

    return {"roots": roots, "max_depth": depth, "ssh": ssh}


def save_config(roots: list[str], max_depth: int = 3, ssh: list[dict[str, Any]] | None = None) -> dict[str, Any]:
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
    depth = max(1, min(5, int(max_depth)))
    ssh_entries = _normalize_ssh_entries(ssh or [], default_depth=depth)
    cfg = {"roots": cleaned, "max_depth": depth, "ssh": ssh_entries}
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


def _parse_pulse(pulse_out: str) -> list[int]:
    today_date = datetime.date.today()
    pulse = [0] * 14
    for ln in (pulse_out or "").splitlines():
        ln = ln.strip()
        if not ln.isdigit():
            continue
        try:
            d = datetime.date.fromtimestamp(int(ln))
        except (OverflowError, OSError, ValueError):
            continue
        delta = (today_date - d).days
        if 0 <= delta < 14:
            pulse[13 - delta] += 1
    return pulse


def _parse_commits(log_out: str, limit: int = 10) -> list[dict[str, Any]]:
    commits: list[dict[str, Any]] = []
    for ln in (log_out or "").splitlines():
        parts = ln.split("\x1f", 3)
        if len(parts) == 4:
            commits.append({
                "hash": parts[0],
                "ts": int(parts[1]) * 1000 if parts[1].isdigit() else 0,
                "author": parts[2],
                "subject": parts[3],
            })
            if len(commits) >= limit:
                break
    return commits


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
            "id": wt_path,
            "name": pathlib.Path(wt_path).name,
            "path": wt_path,
            "branch": branch or ("detached" if detached else "HEAD"),
            "dirty": wt_dirty,
        })
    return wts


def _parse_remote_worktrees(text: str, canonical_path: str, host: str) -> list[dict[str, Any]]:
    wts: list[dict[str, Any]] = []
    main = canonical_path.rstrip("/") or "/"
    for ln in (text or "").splitlines():
        if not ln.startswith("WT\t"):
            continue
        parts = ln.split("\t")
        if len(parts) < 4:
            continue
        wt_path = parts[1].strip()
        if not wt_path:
            continue
        if (wt_path.rstrip("/") or "/") == main:
            continue
        branch = parts[2].strip() or "HEAD"
        try:
            dirty = int(parts[3].strip() or 0)
        except ValueError:
            dirty = 0
        wts.append({
            "id": f"ssh://{host}{wt_path}",
            "name": posixpath.basename(wt_path.rstrip("/")) or wt_path,
            "path": wt_path,
            "branch": branch,
            "dirty": dirty,
        })
    return wts


def _parse_sections(out: str) -> dict[str, str]:
    sections: dict[str, str] = {}
    cur: str | None = None
    buf: list[str] = []
    for line in (out or "").splitlines():
        if re.match(r"^@@[A-Z0-9_]+$", line):
            if cur is not None:
                sections[cur] = "\n".join(buf)
            cur = line[2:]
            buf = []
        elif cur is not None:
            buf.append(line)
    if cur is not None:
        sections[cur] = "\n".join(buf)
    return sections


def _build_summary(
    *,
    path_str: str,
    name: str,
    root_label: str,
    host: str,
    status_out: str,
    log_out: str,
    pulse_out: str,
    stash_out: str,
    remote_out: str,
    worktrees: list[dict[str, Any]],
) -> dict[str, Any]:
    st = _parse_porcelain_v2(status_out)

    last_hash = last_author = last_subject = ""
    last_ts = 0
    first_log = next((ln for ln in (log_out or "").splitlines() if ln.strip()), "")
    if first_log:
        parts = first_log.split("\x1f", 3)
        if len(parts) == 4:
            last_hash = parts[0]
            try:
                last_ts = int(parts[1]) * 1000
            except ValueError:
                last_ts = 0
            last_author = parts[2]
            last_subject = parts[3]

    pulse = _parse_pulse(pulse_out)
    stashes = len([x for x in (stash_out or "").splitlines() if x.strip()])
    remote_web = _normalize_remote_url((remote_out or "").strip())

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

    repo_id = f"ssh://{host}{path_str}" if host else path_str
    return {
        "id": repo_id,
        "name": name,
        "path": path_str,
        "host": host,
        "remote": bool(host),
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


def _inspect_repo_summary(repo_path: pathlib.Path, root_label: str) -> dict[str, Any] | None:
    rc, status_out, _ = _run_git(repo_path, ["status", "--porcelain=v2", "--branch"], timeout=4.0)
    if rc != 0:
        return None
    _, log_out, _ = _run_git(repo_path, ["log", "-n", "1", "--format=%h%x1f%ct%x1f%an%x1f%s"], timeout=3.0)
    _, pulse_out, _ = _run_git(
        repo_path,
        ["log", "--since=14 days ago", "--format=%ct", "-n", "300"],
        timeout=3.0,
    )
    _, stash_out, _ = _run_git(repo_path, ["stash", "list"], timeout=2.0)
    _, rem_out, _ = _run_git(repo_path, ["remote", "get-url", "origin"], timeout=2.0)
    worktrees = _parse_worktrees(repo_path)
    return _build_summary(
        path_str=str(repo_path),
        name=repo_path.name,
        root_label=root_label,
        host="",
        status_out=status_out,
        log_out=log_out,
        pulse_out=pulse_out,
        stash_out=stash_out,
        remote_out=rem_out,
        worktrees=worktrees,
    )


# ---------------- SSH Helpers ----------------


def _ssh_cmd(host: str, *, use_control: bool) -> list[str]:
    cmd = [
        "ssh",
        "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=6",
        "-o", "ServerAliveInterval=5",
        "-o", "ServerAliveCountMax=2",
        "-o", "LogLevel=ERROR",
    ]
    if use_control:
        ctl_dir = config_dir() / "ssh"
        try:
            ctl_dir.mkdir(parents=True, exist_ok=True)
            os.chmod(ctl_dir, 0o700)
        except OSError:
            pass
        cmd += [
            "-o", "ControlMaster=auto",
            "-o", f"ControlPath={ctl_dir / 'cm-%C'}",
            "-o", "ControlPersist=60",
        ]
    cmd.append(host)
    return cmd


def _run_ssh(host: str, script: str, args: list[str] | tuple[str, ...] = (), timeout: float = 12.0) -> tuple[int, str, str]:
    if not _valid_ssh_host(host):
        return 1, "", "invalid ssh host"
    remote_cmd = "sh -s -- " + " ".join(shlex.quote(str(a)) for a in args)
    last = (1, "", "ssh failed")
    for use_control in (True, False):
        cmd = _ssh_cmd(host, use_control=use_control) + [remote_cmd]
        try:
            proc = subprocess.run(
                cmd,
                input=script,
                capture_output=True,
                text=True,
                timeout=timeout,
                encoding="utf-8",
                errors="replace",
                env={**os.environ, "LC_ALL": "C"},
            )
        except subprocess.TimeoutExpired:
            return 124, "", "ssh timeout"
        except OSError as exc:
            return 1, "", str(exc)
        last = (proc.returncode, proc.stdout or "", proc.stderr or "")
        if proc.returncode == 0 or not use_control:
            return last
        err_l = last[2].lower()
        if not any(k in err_l for k in ("control", "mux", "multiplex")):
            return last
    return last


_SSH_DISCOVER_SCRIPT = r'''
export LC_ALL=C
walk() {
  d=$1; dep=$2; lbl=$3
  if [ -d "$d/.git" ]; then
    printf '%s\0%s\0' "$lbl" "$d"
    return 0
  fi
  if [ -e "$d/.git" ]; then
    return 0
  fi
  [ "$dep" -le 0 ] && return 0
  for e in "$d"/*; do
    [ -e "$e" ] || continue
    [ -L "$e" ] && continue
    [ -d "$e" ] || continue
    n=${e##*/}
    case "$n" in
      node_modules|venv|dist|build|target|vendor|coverage|__pycache__|Library|Pods|DerivedData|.git|.venv|.next|.nuxt|.output|.cache|.turbo|.Trash|.idea|.vscode|.pytest_cache|.mypy_cache|.ruff_cache|.env) continue ;;
    esac
    case "$n" in
      .*) continue ;;
    esac
    walk "$e" $((dep - 1)) "$lbl"
  done
}
while [ "$#" -ge 2 ]; do
  root=$1; dep=$2; shift 2
  case "$root" in
    "~") root=$HOME ;;
    "~/"*) root="$HOME/${root#??}" ;;
  esac
  [ -d "$root" ] || continue
  lbl=${root%/}; lbl=${lbl##*/}
  [ -n "$lbl" ] || lbl="/"
  walk "$root" "$dep" "$lbl"
done
'''

_SSH_SUMMARY_SCRIPT = r'''
repo=$1
cd "$repo" 2>/dev/null || exit 91
export GIT_TERMINAL_PROMPT=0 LC_ALL=C GIT_OPTIONAL_LOCKS=0
echo "@@REAL"; pwd -P
echo "@@STATUS"; git status --porcelain=v2 --branch 2>/dev/null
echo "@@LOG1"; git log -n 1 --format='%h%x1f%ct%x1f%an%x1f%s' 2>/dev/null
echo "@@PULSE"; git log --since="14 days ago" --format='%ct' -n 300 2>/dev/null
echo "@@STASH"; git stash list 2>/dev/null
echo "@@REMOTE"; git remote get-url origin 2>/dev/null
echo "@@WORKTREES"
wt_out=$(git worktree list --porcelain 2>/dev/null)
if [ -n "$wt_out" ]; then
  printf '%s\n' "$wt_out" | {
    p=""; b=""; det=0
    emit() {
      [ -n "$p" ] || return 0
      n=$(git -C "$p" status --porcelain 2>/dev/null | wc -l | tr -d ' ')
      bb=$b
      if [ -z "$bb" ]; then
        if [ "$det" = 1 ]; then bb=detached; else bb=HEAD; fi
      fi
      printf 'WT\t%s\t%s\t%s\n' "$p" "$bb" "$n"
    }
    while IFS= read -r ln; do
      case "$ln" in
        "worktree "*) p=${ln#worktree }; b=""; det=0 ;;
        "branch "*) b=${ln#branch }; b=${b#refs/heads/} ;;
        detached) det=1 ;;
        "") emit; p=""; b=""; det=0 ;;
      esac
    done
    emit
  }
fi
echo "@@END"
'''

_SSH_DETAIL_SCRIPT = r'''
repo=$1
cd "$repo" 2>/dev/null || exit 91
export GIT_TERMINAL_PROMPT=0 LC_ALL=C GIT_OPTIONAL_LOCKS=0
echo "@@STATUS"; git status --short 2>/dev/null
echo "@@DIFF"
if git diff --stat HEAD 2>/dev/null; then :; else git diff --stat 2>/dev/null; fi
echo "@@LOG"; git log -n 10 --format='%h%x1f%ct%x1f%an%x1f%s' 2>/dev/null
echo "@@BRANCHES"; git branch --format='%(refname:short)' 2>/dev/null
echo "@@END"
'''

_SSH_GIT_SCRIPT = r'''
repo=$1; shift
cd "$repo" 2>/dev/null || exit 91
export GIT_TERMINAL_PROMPT=0 LC_ALL=C GIT_OPTIONAL_LOCKS=0
exec git "$@"
'''


def _discover_ssh_repos(host: str, entries: list[dict[str, Any]]) -> tuple[list[tuple[str, str, str]], str | None]:
    args: list[str] = []
    for e in entries:
        args.extend([str(e["root"]), str(int(e.get("max_depth") or 3))])
    rc, out, err = _run_ssh(host, _SSH_DISCOVER_SCRIPT, args, timeout=20.0)
    items: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    tokens = out.split("\0")
    if tokens and tokens[-1] == "":
        tokens.pop()
    for i in range(0, len(tokens) - 1, 2):
        label = tokens[i] or "/"
        path = tokens[i + 1]
        if not path or path in seen:
            continue
        seen.add(path)
        items.append((host, path, label))
    error: str | None = None
    if rc != 0:
        lines = (err or out or "").strip().splitlines()
        error = (lines[0] if lines else f"ssh exited {rc}")[:200]
    return items, error


def _inspect_remote_summary(host: str, repo_path: str, root_label: str) -> dict[str, Any] | None:
    rc, out, err = _run_ssh(host, _SSH_SUMMARY_SCRIPT, [repo_path], timeout=15.0)
    if "@@END" not in out:
        return None
    sec = _parse_sections(out)
    canonical = (sec.get("REAL") or repo_path).strip()
    name = posixpath.basename(repo_path.rstrip("/")) or repo_path
    worktrees = _parse_remote_worktrees(sec.get("WORKTREES", ""), canonical, host)
    return _build_summary(
        path_str=repo_path,
        name=name,
        root_label=root_label,
        host=host,
        status_out=sec.get("STATUS", ""),
        log_out=sec.get("LOG1", ""),
        pulse_out=sec.get("PULSE", ""),
        stash_out=sec.get("STASH", ""),
        remote_out=sec.get("REMOTE", ""),
        worktrees=worktrees,
    )


def _inspect_remote_detail(host: str, repo_path: str) -> dict[str, Any] | None:
    rc, out, err = _run_ssh(host, _SSH_DETAIL_SCRIPT, [repo_path], timeout=15.0)
    if "@@END" not in out:
        return None
    sec = _parse_sections(out)
    commits = _parse_commits(sec.get("LOG", ""), limit=10)
    branches = [b.strip() for b in sec.get("BRANCHES", "").splitlines() if b.strip()][:12]
    return {
        "ok": True,
        "path": repo_path,
        "host": host,
        "status_short": sec.get("STATUS", "").strip(),
        "diff_stat": sec.get("DIFF", "").strip(),
        "commits": commits,
        "branches": branches,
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
    """Thread-safe local + SSH Git workspace scanner with TTL cache and safe action execution."""

    def __init__(self, ttl_sec: float = 20.0) -> None:
        self._ttl = ttl_sec
        self._lock = threading.Lock()
        self._cache_ts = 0.0
        self._cache_snap: dict[str, Any] | None = None
        self._known_targets: dict[str, dict[str, str]] = {}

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
        ssh_entries = cfg.get("ssh") or []
        discovered = _discover_repos(roots, max_depth=max_depth)

        by_host: dict[str, list[dict[str, Any]]] = {}
        for entry in ssh_entries:
            by_host.setdefault(entry["host"], []).append(entry)

        ssh_discovered: list[tuple[str, str, str]] = []
        ssh_errors: list[dict[str, str]] = []
        if by_host:
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, len(by_host))) as ex:
                futs = {ex.submit(_discover_ssh_repos, host, entries): host for host, entries in by_host.items()}
                for fut in concurrent.futures.as_completed(futs):
                    host = futs[fut]
                    try:
                        items, err = fut.result()
                    except Exception as exc:
                        items, err = [], str(exc)
                    ssh_discovered.extend(items)
                    if err:
                        ssh_errors.append({"host": host, "error": err[:200]})

        tasks: list[tuple[str, str, str, str]] = []
        for p, rlabel in discovered:
            tasks.append(("local", "", str(p), rlabel))
        for host, path, rlabel in ssh_discovered:
            tasks.append(("ssh", host, path, rlabel))

        repos: list[dict[str, Any]] = []
        if tasks:
            workers = min(12, max(1, len(tasks)))
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
                fut_map: dict[concurrent.futures.Future, tuple[str, str, str, str]] = {}

                def _inspect(kind: str, host: str, path: str, rlabel: str) -> dict[str, Any] | None:
                    if kind == "ssh":
                        return _inspect_remote_summary(host, path, rlabel)
                    return _inspect_repo_summary(pathlib.Path(path), rlabel)

                for task in tasks:
                    fut_map[ex.submit(_inspect, *task)] = task
                for fut in concurrent.futures.as_completed(fut_map):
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
            "ssh": ssh_entries,
            "ssh_errors": sorted(ssh_errors, key=lambda e: e["host"]),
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

        known: dict[str, dict[str, str]] = {}
        for r in repos:
            host = r.get("host") or ""
            known[r["id"]] = {"host": host, "path": r["path"]}
            for wt in r["worktrees"]:
                wt_id = wt.get("id") or (f"ssh://{host}{wt['path']}" if host else wt["path"])
                known[wt_id] = {"host": host, "path": wt["path"]}

        with self._lock:
            self._cache_snap = snap
            self._cache_ts = time.time()
            self._known_targets = known
        return snap

    def _validate_repo(self, repo_ref: str) -> dict[str, str] | None:
        if not self._known_targets:
            self.snapshot()
        key = str(repo_ref or "").strip()
        if not key:
            return None
        with self._lock:
            target = self._known_targets.get(key)
        if target is None and not key.startswith("ssh://"):
            try:
                resolved = str(pathlib.Path(key).expanduser().resolve())
            except OSError:
                resolved = ""
            if resolved:
                with self._lock:
                    target = self._known_targets.get(resolved)
        if target is None:
            return None
        if not target.get("host") and not pathlib.Path(target["path"]).is_dir():
            return None
        return target

    def inspect_repo(self, repo_ref: str) -> dict[str, Any] | None:
        target = self._validate_repo(repo_ref)
        if target is None:
            return None
        host = target.get("host") or ""
        path = target["path"]
        if host:
            return _inspect_remote_detail(host, path)

        p = pathlib.Path(path)
        rc_s, st_short, _ = _run_git(p, ["status", "--short"], timeout=3.0)
        rc_d, diff_stat, _ = _run_git(p, ["diff", "--stat", "HEAD"], timeout=3.0)
        if rc_d != 0:
            _, diff_stat, _ = _run_git(p, ["diff", "--stat"], timeout=3.0)
        rc_l, log_out, _ = _run_git(p, ["log", "-n", "10", "--format=%h%x1f%ct%x1f%an%x1f%s"], timeout=3.0)
        commits = _parse_commits(log_out, limit=10) if rc_l == 0 else []
        _, branches_out, _ = _run_git(p, ["branch", "--format=%(refname:short)"], timeout=2.0)
        branches = [b.strip() for b in branches_out.splitlines() if b.strip()][:12]
        return {
            "ok": True,
            "path": str(p),
            "host": "",
            "status_short": st_short.strip() if rc_s == 0 else "",
            "diff_stat": diff_stat.strip(),
            "commits": commits,
            "branches": branches,
        }

    def run_action(self, action: str, repo_ref: str = "") -> dict[str, Any]:
        act = (action or "").strip().lower()
        if act == "fetch_all":
            snap = self.snapshot()
            targets = [(r.get("host") or "", r["path"]) for r in snap["repos"]]
            ok_cnt = fail_cnt = 0

            def _fetch_one(host: str, path: str) -> int:
                if host:
                    rc, _, _ = _run_ssh(host, _SSH_GIT_SCRIPT, [path, "fetch", "--all", "--prune"], timeout=30.0)
                    return rc
                rc, _, _ = _run_git(pathlib.Path(path), ["fetch", "--all", "--prune"], 15.0)
                return rc

            if targets:
                with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, max(1, len(targets)))) as ex:
                    futs = [ex.submit(_fetch_one, host, path) for host, path in targets]
                    for fut in concurrent.futures.as_completed(futs):
                        try:
                            rc = fut.result()
                        except Exception:
                            rc = 1
                        if rc == 0:
                            ok_cnt += 1
                        else:
                            fail_cnt += 1
            self.invalidate()
            return {"ok": True, "action": "fetch_all", "fetched": ok_cnt, "failed": fail_cnt}

        target = self._validate_repo(repo_ref)
        if target is None:
            return {"ok": False, "error": "repo_not_found"}
        host = target.get("host") or ""
        path = target["path"]

        if act in ("fetch", "pull"):
            if host:
                git_args = ["fetch", "--all", "--prune"] if act == "fetch" else ["pull", "--ff-only"]
                rc, out, err = _run_ssh(host, _SSH_GIT_SCRIPT, [path, *git_args], timeout=30.0)
            else:
                git_args = ["fetch", "--all", "--prune"] if act == "fetch" else ["pull", "--ff-only"]
                rc, out, err = _run_git(pathlib.Path(path), git_args, timeout=20.0)
            self.invalidate()
            return {"ok": rc == 0, "action": act, "output": (out or err).strip()[:400]}

        if act == "open_vscode":
            if host:
                code_bin = shutil.which("code") or shutil.which("code-insiders")
                if not code_bin:
                    return {"ok": False, "error": "code_not_found"}
                subprocess.Popen([code_bin, "--remote", f"ssh-remote+{host}", path])
                return {"ok": True, "action": "open_vscode", "target": f"ssh://{host}{path}", "host": host}
            if shutil.which("code"):
                subprocess.Popen(["code", path])
            else:
                subprocess.Popen(["open", "-a", "Visual Studio Code", path])
            return {"ok": True, "action": "open_vscode", "target": path}

        if host:
            if act in ("open_finder", "open_terminal"):
                return {"ok": False, "error": "remote_unsupported"}
            return {"ok": False, "error": "invalid_action"}

        if act == "open_finder":
            subprocess.Popen(["open", path])
            return {"ok": True, "action": "open_finder", "target": path}

        if act == "open_terminal":
            subprocess.Popen(["open", "-a", "Terminal", path])
            return {"ok": True, "action": "open_terminal", "target": path}

        return {"ok": False, "error": "invalid_action"}
