# Repo Orbit (`repo-orbit`)

Standalone third-party ihub plugin (`schema: 1`, `min_ihub: 0.1.0`) — a local & SSH Git workspace observatory that maps all your repositories onto an interactive concentric orbital radar and Linear-style matrix table.

## Features

- **Concentric Orbital Radar (`Orbit` view)**: Repos are placed across 4 recency rings (`<24h`, `1–7d`, `7–30d`, `30d+`), sized by 14-day commit velocity, color-coded by working-tree health (`conflict`, `dirty`, `unsynced`, `clean`, `dormant`), with orbiting moon dots for satellite `git worktree` checkouts.
- **Matrix Table (`Matrix` view)**: Dense engineering list with branch pills, `+staged / ~modified / ?untracked` counters, `↑ahead ↓behind` sync badges, inline 14-day commit pulse sparklines, and hover quick actions.
- **Automatic Worktree Folding**: Satellite `git worktree` checkouts are folded under their parent repository via `git worktree list --porcelain` (with per-worktree dirty counts) instead of cluttering the workspace list.
- **Slide-Over Repo Inspector**: Click any planet or table row to inspect live `git status --short`, `git diff --stat`, recent 10 commits, local branches, and satellite worktrees, with safe one-click actions (`Fetch`, `Pull --ff-only`, `VS Code`, `Terminal`, `Finder`, and `Open Remote`).
- **Configurable SSH Projects**: Scan and operate repositories on any machine reachable via your local `ssh` command (reusing `~/.ssh/config` aliases, keys and ssh-agent). Configure one or more `host + remote root` entries in the Scan Roots & SSH dialog or config file. Remote repos are merged into the same radar/matrix and support Inspect, Fetch, Pull, Fetch All and remote VS Code (`code --remote`).
- **ihub Native Surfaces**: Live wall card (`HERO` embed), HTTP API (`/api/repo-orbit/*`), MCP tools (`repo_orbit_status`, `repo_orbit_dirty`), and CLI subcommands (`ihub repo-orbit status | dirty | fetch`).

## SSH Configuration

In the panel's **Scan Roots & SSH** dialog, add entries with an SSH host alias (from `~/.ssh/config`, or `user@host`) and an absolute remote directory. Settings are stored in `~/.ihub/repo-orbit.json`:

```json
{
  "roots": ["/Users/me/Projects"],
  "max_depth": 3,
  "ssh": [
    { "host": "helix", "root": "/home/todd/Projects", "max_depth": 3 }
  ]
}
```

You can also override SSH targets with the `REPO_ORBIT_SSH` environment variable: `host:/absolute/root;otherhost:~/Projects`.

Notes:
- Discovery, inspection and git actions run through non-interactive `ssh` (`BatchMode=yes`, connection multiplexing enabled), so key-based auth is required. Remote repositories appear with an `SSH · host` tag and use `ssh://host/path` as their repository id.
- Launching Finder/Terminal is local-only; for remote repositories, Fetch, Pull and remote VS Code are available (VS Code CLI `code` required for remote open).
- On hosts that cannot be reached, the panel still shows local repositories and lists the failed hosts in the dialog.

## Install into ihub

```bash
ihub plugin install /Users/yifeitao/Projects/ihub/ihub-plugin-repo-orbit --id repo-orbit --force
```

## Verify Locally

```bash
python3 scripts/verify.py
```

## License

MIT
