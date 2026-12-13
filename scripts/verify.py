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


def main() -> int:
    _check_manifest_and_locales()
    _check_offline_panel()
    _check_scanner_e2e()
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
