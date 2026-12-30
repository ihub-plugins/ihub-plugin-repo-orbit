# Repo Orbit plugin for ihub (Go)

Standalone pure-Go external plugin for ihub: local & SSH Git workspace radar across configured roots
and SSH hosts (reusing ~/.ssh/config aliases, keys and agent via ControlMaster multiplexing), folding
worktrees and visualizing repository recency, commit velocity and working-tree health.

独立的纯 Go 外部插件（标准库零第三方依赖），通过标准插件协议与 ihub 通信。

## Build, test, install

```bash
make test       # porcelain parser tests + local temp git repo snapshot/inspect tests
make build      # bundle in dist/repo-orbit/
make install    # installs to ~/.ihub/plugins/repo-orbit via ihub plugin install
```

## Endpoints

- `GET /api/repo-orbit/snapshot?refresh=` — repos (local + SSH), summary & 14-day commit pulse
- `GET /api/repo-orbit/inspect?repo=` — status, diff stat, commits and branches
- `POST /api/repo-orbit/action` — `fetch_all`, `fetch`, `pull` (`--ff-only`), `open_vscode`, `open_finder`, `open_terminal`
- `GET/POST /api/repo-orbit/roots` — roots, `max_depth` and SSH host/root entries
- `GET /api/repo-orbit/assets/{style.css|orbit.js|app.js}`

Wall tile: `repo-orbit.live` (live HTML embed radar). Config: `~/.ihub/repo-orbit.json` (unchanged).

## License

MIT.
