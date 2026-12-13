# Repo Orbit (`repo-orbit`)

Standalone third-party ihub plugin (`schema: 1`, `min_ihub: 0.1.0`) — a local Git workspace observatory that maps all your local repositories onto an interactive concentric orbital radar and Linear-style matrix table.

## Features

- **Concentric Orbital Radar (`Orbit` view)**: Repos are placed across 4 recency rings (`<24h`, `1–7d`, `7–30d`, `30d+`), sized by 14-day commit velocity, color-coded by working-tree health (`conflict`, `dirty`, `unsynced`, `clean`, `dormant`), with orbiting moon dots for satellite `git worktree` checkouts.
- **Matrix Table (`Matrix` view)**: Dense engineering list with branch pills, `+staged / ~modified / ?untracked` counters, `↑ahead ↓behind` sync badges, inline 14-day commit pulse sparklines, and hover quick actions.
- **Automatic Worktree Folding**: Satellite `git worktree` checkouts are folded under their parent repository via `git worktree list --porcelain` (with per-worktree dirty counts) instead of cluttering the workspace list.
- **Slide-Over Repo Inspector**: Click any planet or table row to inspect live `git status --short`, `git diff --stat`, recent 10 commits, local branches, and satellite worktrees, with safe one-click actions (`Fetch`, `Pull --ff-only`, `VS Code`, `Terminal`, `Finder`, and `Open Remote`).
- **ihub Native Surfaces**: Live wall card (`HERO` embed), HTTP API (`/api/repo-orbit/*`), MCP tools (`repo_orbit_status`, `repo_orbit_dirty`), and CLI subcommands (`ihub repo-orbit status | dirty | fetch`).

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
