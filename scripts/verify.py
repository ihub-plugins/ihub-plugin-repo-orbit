#!/usr/bin/env python3
"""End-to-end self-verification for ihub-plugin-repo-orbit."""

from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _load_module(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _check_manifest_and_locales() -> None:
    manifest = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["schema"] == 1, "schema must be 1"
    assert manifest["id"] == "repo-orbit", "id mismatch"
    assert manifest["icon"] == "folder", "icon must be folder"
    assert manifest["min_ihub"] == "0.1.0", "min_ihub must be 0.1.0"

    en = json.loads((ROOT / "locales" / "en.json").read_text(encoding="utf-8"))
    zh = json.loads((ROOT / "locales" / "zh-CN.json").read_text(encoding="utf-8"))
    assert set(en.keys()) == set(zh.keys()), f"Locale key mismatch: {set(en) ^ set(zh)}"

    for lang, loc in (("en", en), ("zh-CN", zh)):
        assert len(loc["name"]) <= 30, f"{lang} name too long"
        assert len(loc["description"]) <= 120, f"{lang} description too long"
        assert len(loc["tile.orbit.title"]) <= 16, f"{lang} tile.orbit.title too long"

    # Verify every @key in plugin.json exists in locales
    def _walk_at(obj):
        if isinstance(obj, str) and obj.startswith("@"):
            key = obj[1:]
            assert key in en, f"Missing @{key} in en.json"
            assert key in zh, f"Missing @{key} in zh-CN.json"
        elif isinstance(obj, dict):
            for v in obj.values():
                _walk_at(v)
        elif isinstance(obj, list):
            for v in obj:
                _walk_at(v)

    _walk_at(manifest)

    # Verify every t("...") in plugin.py exists in locales
    plugin_src = (ROOT / "plugin.py").read_text(encoding="utf-8")
    for m in re.finditer(r'\bt\(\s*"([^"]+)"', plugin_src):
        key = m.group(1)
        assert key in en, f'Missing t("{key}") in en.json'
        assert key in zh, f'Missing t("{key}") in zh-CN.json'

    # Verify every handler referenced in plugin.json exists in plugin.py
    handlers: list[str] = []
    for r in manifest["faces"]["routes"]:
        handlers.append(r["handler"])
    for m in manifest["faces"]["mcp"]:
        handlers.append(m["handler"])
    for c in manifest["faces"]["cli"]["subcommands"]:
        handlers.append(c["handler"])
    for h in handlers:
        assert re.search(rf"\bdef\s+{re.escape(h)}\s*\(", plugin_src), f"Missing handler {h} in plugin.py"

    print("[OK] Manifest, locales (100% parity & length limits), and handler bindings")


def _check_offline_panel() -> None:
    panel = ROOT / "panel"
    for fn in ("index.html", "style.css", "orbit.js", "app.js"):
        p = panel / fn
        assert p.is_file() and p.stat().st_size > 200, f"Missing or empty panel asset: {fn}"
        txt = p.read_text(encoding="utf-8")
        assert not re.search(r"https?://", txt), f"External URL found in offline panel asset {fn}"
    print("[OK] Offline CSP-safe panel assets (0 external URLs)")


def _git(cwd: pathlib.Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        check=True,
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "Verify Bot",
            "GIT_AUTHOR_EMAIL": "verify@example.com",
            "GIT_COMMITTER_NAME": "Verify Bot",
            "GIT_COMMITTER_EMAIL": "verify@example.com",
        },
    )


def _check_scanner_e2e() -> None:
    scan_mod = _load_module("repo_orbit_scan_verify", ROOT / "repo_orbit_scan.py")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = pathlib.Path(tmp)
        ws = tmp_path / "workspace"
        ws.mkdir()
        cfg_dir = tmp_path / "cfg"
        cfg_dir.mkdir()

        # 1) Create alpha-app with a commit, a dirty change, an untracked file, and a satellite worktree
        alpha = ws / "alpha-app"
        alpha.mkdir()
        _git(alpha, "init", "-b", "main")
        (alpha / "README.md").write_text("# Alpha\n", encoding="utf-8")
        _git(alpha, "add", "README.md")
        _git(alpha, "commit", "-m", "feat: initial alpha")

        wt_dir = ws / "alpha-wt-radar"
        _git(alpha, "worktree", "add", str(wt_dir), "-b", "feat/radar")
        (wt_dir / "wip.txt").write_text("worktree change\n", encoding="utf-8")

        (alpha / "README.md").write_text("# Alpha updated\n", encoding="utf-8")
        (alpha / "scratch.log").write_text("untracked\n", encoding="utf-8")

        # 2) Create beta-lib (clean repo)
        beta = ws / "beta-lib"
        beta.mkdir()
        _git(beta, "init", "-b", "main")
        (beta / "lib.py").write_text("VALUE = 42\n", encoding="utf-8")
        _git(beta, "add", "lib.py")
        _git(beta, "commit", "-m", "chore: init beta")

        old_roots = os.environ.get("REPO_ORBIT_ROOTS")
        old_cfg = os.environ.get("IHUB_CONFIG_DIR")
        try:
            os.environ["IHUB_CONFIG_DIR"] = str(cfg_dir)
            os.environ["REPO_ORBIT_ROOTS"] = str(ws)

            scanner = scan_mod.RepoOrbitScanner(ttl_sec=60.0)
            snap = scanner.snapshot(force=True)
            assert snap["ok"] is True
            s = snap["summary"]
            assert s["total"] == 2, f"Expected 2 main repos (worktree folded), got {s['total']}"
            assert s["dirty"] == 1, f"Expected 1 dirty repo, got {s['dirty']}"
            assert s["worktrees"] == 1, f"Expected 1 folded worktree, got {s['worktrees']}"
            assert s["commits_14d"] >= 2, f"Expected >=2 recent commits, got {s['commits_14d']}"

            by_name = {r["name"]: r for r in snap["repos"]}
            a = by_name["alpha-app"]
            b = by_name["beta-lib"]
            assert a["health"] == "dirty"
            assert a["modified"] == 1 and a["untracked"] == 1
            assert a["orbit_ring"] == 0
            assert len(a["worktrees"]) == 1
            assert a["worktrees"][0]["branch"] == "feat/radar"
            assert a["worktrees"][0]["dirty"] == 1
            assert b["health"] == "clean"

            # Inspect allowed repo
            detail = scanner.inspect_repo(a["path"])
            assert detail and detail["ok"] is True
            assert "README.md" in detail["status_short"]
            assert len(detail["commits"]) >= 1
            assert "main" in detail["branches"]

            # Reject unknown path
            assert scanner.inspect_repo("/tmp/definitely-not-discovered") is None
            bad = scanner.run_action("rm_rf", a["path"])
            assert bad["ok"] is False and bad["error"] == "invalid_action"

            # Config save/load roundtrip (without env override)
            os.environ.pop("REPO_ORBIT_ROOTS", None)
            saved = scan_mod.save_config([str(ws)], max_depth=4)
            loaded = scan_mod.load_config()
            assert loaded["roots"] == saved["roots"] and loaded["max_depth"] == 4
        finally:
            if old_roots is None:
                os.environ.pop("REPO_ORBIT_ROOTS", None)
            else:
                os.environ["REPO_ORBIT_ROOTS"] = old_roots
            if old_cfg is None:
                os.environ.pop("IHUB_CONFIG_DIR", None)
            else:
                os.environ["IHUB_CONFIG_DIR"] = old_cfg

    print("[OK] End-to-end Git scanner, worktree folding, inspector & security checks")


def _check_ssh_support() -> None:
    scan_mod = _load_module("repo_orbit_scan_ssh_verify", ROOT / "repo_orbit_scan.py")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = pathlib.Path(tmp)
        local_ws = tmp_path / "local"
        remote_ws = tmp_path / "remote"
        cfg_dir = tmp_path / "cfg"
        bin_dir = tmp_path / "bin"
        for d in (local_ws, remote_ws, cfg_dir, bin_dir):
            d.mkdir()

        # Fake local ssh client: strip ssh options/host and run the remote command locally.
        shim = bin_dir / "ssh"
        shim.write_text(
            "#!/bin/sh\n"
            "while [ $# -gt 0 ]; do\n"
            "  case \"$1\" in\n"
            "    -o) shift 2 ;;\n"
            "    -*) shift ;;\n"
            "    *) break ;;\n"
            "  esac\n"
            "done\n"
            "host=$1; shift\n"
            "if [ \"$host\" = \"offline\" ]; then\n"
            "  echo 'ssh: connect to host offline: Connection refused' >&2\n"
            "  exit 255\n"
            "fi\n"
            "exec sh -c \"$*\"\n",
            encoding="utf-8",
        )
        shim.chmod(0o755)

        # Local repo
        local_repo = local_ws / "local-repo"
        local_repo.mkdir()
        _git(local_repo, "init", "-b", "main")
        (local_repo / "a.txt").write_text("local\n", encoding="utf-8")
        _git(local_repo, "add", "a.txt")
        _git(local_repo, "commit", "-m", "feat: local")

        # Remote repo with a satellite worktree and dirty files
        remote_repo = remote_ws / "gamma-remote"
        remote_repo.mkdir()
        _git(remote_repo, "init", "-b", "main")
        (remote_repo / "remote.txt").write_text("remote\n", encoding="utf-8")
        _git(remote_repo, "add", "remote.txt")
        _git(remote_repo, "commit", "-m", "feat: remote initial")
        wt_dir = remote_ws / "gamma-wt"
        _git(remote_repo, "worktree", "add", str(wt_dir), "-b", "feat/remote")
        (wt_dir / "wip.txt").write_text("wt dirty\n", encoding="utf-8")
        (remote_repo / "remote.txt").write_text("remote changed\n", encoding="utf-8")

        old_env = {k: os.environ.get(k) for k in ("IHUB_CONFIG_DIR", "PATH", "REPO_ORBIT_ROOTS", "REPO_ORBIT_SSH")}
        try:
            os.environ["IHUB_CONFIG_DIR"] = str(cfg_dir)
            os.environ["PATH"] = str(bin_dir) + os.pathsep + (old_env["PATH"] or "")
            os.environ.pop("REPO_ORBIT_ROOTS", None)
            os.environ.pop("REPO_ORBIT_SSH", None)

            saved = scan_mod.save_config(
                [str(local_ws)],
                max_depth=3,
                ssh=[
                    {"host": "fakehost", "root": str(remote_ws), "max_depth": 3},
                    {"host": "offline", "root": "/srv/repos", "max_depth": 2},
                ],
            )
            assert len(saved["ssh"]) == 2 and saved["ssh"][0]["host"] == "fakehost"
            loaded = scan_mod.load_config()
            assert loaded["ssh"][0]["root"] == str(remote_ws)
            assert loaded["ssh"][1]["max_depth"] == 2

            for bad in (
                [{"host": "bad host", "root": "/tmp"}],
                [{"host": "fakehost", "root": "relative/path"}],
                [{"host": "-oProxyCommand=x", "root": "/tmp"}],
            ):
                try:
                    scan_mod.save_config([str(local_ws)], ssh=bad)
                    raise AssertionError(f"Invalid ssh entry accepted: {bad}")
                except ValueError:
                    pass

            scanner = scan_mod.RepoOrbitScanner(ttl_sec=60.0)
            snap = scanner.snapshot(force=True)
            assert snap["ok"] is True
            assert len(snap["ssh"]) == 2
            assert any(e["host"] == "offline" for e in snap["ssh_errors"])
            assert not any(e["host"] == "fakehost" for e in snap["ssh_errors"])

            by_name = {r["name"]: r for r in snap["repos"]}
            assert "local-repo" in by_name and "gamma-remote" in by_name
            assert snap["summary"]["total"] == 2, f"Expected 2 repos, got {snap['summary']['total']}"
            local_r = by_name["local-repo"]
            remote_r = by_name["gamma-remote"]
            assert local_r["host"] == "" and local_r["remote"] is False
            assert local_r["id"] == local_r["path"]
            assert remote_r["host"] == "fakehost" and remote_r["remote"] is True
            assert remote_r["id"] == f"ssh://fakehost{remote_repo}"
            assert remote_r["root"] == remote_ws.name
            assert remote_r["health"] == "dirty"
            assert remote_r["modified"] == 1
            assert len(remote_r["worktrees"]) == 1
            wt = remote_r["worktrees"][0]
            assert wt["branch"] == "feat/remote" and wt["dirty"] == 1
            assert wt["path"].endswith("gamma-wt")
            assert wt["id"] == f"ssh://fakehost{wt['path']}"
            assert snap["summary"]["worktrees"] == 1

            detail = scanner.inspect_repo(remote_r["id"])
            assert detail and detail["ok"] is True and detail["host"] == "fakehost"
            assert "remote.txt" in detail["status_short"]
            assert len(detail["commits"]) >= 1 and "main" in detail["branches"]

            assert scanner.inspect_repo("ssh://fakehost/not-discovered") is None
            assert scanner.run_action("fetch", remote_r["id"])["ok"] is True
            assert scanner.run_action("open_finder", remote_r["id"])["error"] == "remote_unsupported"
            assert scanner.run_action("open_terminal", remote_r["id"])["error"] == "remote_unsupported"
            assert scanner.run_action("open_finder", wt["id"])["error"] == "remote_unsupported"

            fetch_all = scanner.run_action("fetch_all")
            assert fetch_all["ok"] is True and fetch_all["fetched"] == 2 and fetch_all["failed"] == 0
        finally:
            for k, v in old_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    print("[OK] SSH project config, discovery, worktree folding, inspector & actions")


def main() -> int:
    _check_manifest_and_locales()
    _check_offline_panel()
    _check_scanner_e2e()
    _check_ssh_support()
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
