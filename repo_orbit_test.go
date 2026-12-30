package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

func gitCmd(t *testing.T, dir string, args ...string) string {
	t.Helper()
	cmd := exec.Command("/usr/bin/git", args...)
	cmd.Dir = dir
	cmd.Env = append(os.Environ(), "GIT_AUTHOR_NAME=t", "GIT_AUTHOR_EMAIL=t@t", "GIT_COMMITTER_NAME=t", "GIT_COMMITTER_EMAIL=t@t", "LC_ALL=C")
	out, err := cmd.CombinedOutput()
	if err != nil {
		t.Fatalf("git %v failed: %v %s", args, err, out)
	}
	return string(out)
}

func TestPorcelainAndShellQuote(t *testing.T) {
	out := "# branch.oid abcdef123456\n# branch.head main\n# branch.upstream origin/main\n# branch.ab +2 -3\n1 M. N... 100644 100644 100644 aaa bbb file1.go\n1 .M N... 100644 100644 100644 aaa bbb file2.go\n? untracked.txt\nu UU N... 100644 100644 100644 100644 aaa bbb ccc conflict.go\n"
	p := parsePorcelainV2(out)
	if p.Branch != "main" || p.Ahead != 2 || p.Behind != 3 || p.Staged != 1 || p.Modified != 1 || p.Untracked != 1 || p.Conflicts != 1 {
		t.Fatalf("porcelain mismatch: %+v", p)
	}
	if q := shlexQuote("a'b"); q != `'a'"'"'b'` {
		t.Fatalf("shlexQuote mismatch: %s", q)
	}
}

func TestLocalTempRepoSnapshotAndInspect(t *testing.T) {
	root := t.TempDir()
	t.Setenv("IHUB_CONFIG_DIR", t.TempDir())
	t.Setenv("REPO_ORBIT_SSH", "none-unused-invalid") // env parse skips invalid host
	// Clear env ssh effect via setting env var to spaces (no valid entries):
	t.Setenv("REPO_ORBIT_SSH", " ; ")

	repoDir := filepath.Join(root, "demo-repo")
	if err := os.MkdirAll(repoDir, 0o755); err != nil {
		t.Fatal(err)
	}
	gitCmd(t, repoDir, "init", "-b", "main")
	gitCmd(t, repoDir, "config", "user.name", "Tester")
	gitCmd(t, repoDir, "config", "user.email", "t@local")
	_ = os.WriteFile(filepath.Join(repoDir, "a.txt"), []byte("hello\n"), 0o644)
	gitCmd(t, repoDir, "add", "a.txt")
	gitCmd(t, repoDir, "commit", "-m", "initial commit")
	_ = os.WriteFile(filepath.Join(repoDir, "b.txt"), []byte("untracked\n"), 0o644)

	cfgPath := filepath.Join(t.TempDir(), "repo-orbit.json")
	t.Setenv("REPO_ORBIT_CONFIG", cfgPath) // our config path uses IHUB_CONFIG_DIR/repo-orbit.json, write there
	_ = cfgPath
	_ = os.WriteFile(filepath.Join(os.Getenv("IHUB_CONFIG_DIR"), "repo-orbit.json"), []byte(`{"roots":["`+root+`"],"max_depth":3,"ssh":[]}`), 0o644)

	s := newRepoScanner()
	snap := s.Snapshot(true)
	summ := snap["summary"].(map[string]any)
	if summ["total"] != 1 {
		t.Fatalf("expected 1 repo in temp root, got %+v", summ)
	}
	repos := snap["repos"].([]map[string]any)
	r := repos[0]
	if intVal(r["untracked"]) != 1 || strVal(r["branch"]) != "main" || intVal(r["commits_14d"]) < 1 {
		t.Fatalf("repo summary mismatch: %+v", r)
	}
	id := strVal(r["id"])
	insp := s.InspectRepo(id)
	if insp == nil || insp["ok"] != true || len(insp["commits"].([]map[string]any)) < 1 {
		t.Fatalf("inspect failed: %+v", insp)
	}
	// Outside configured repo must be rejected
	if s.validateRepo("/etc") != nil {
		t.Fatal("validateRepo must reject /etc")
	}
	// Guard invalid action
	act := s.RunAction("unknown-action", id)
	if boolVal(act["ok"]) {
		t.Fatal("invalid action must not succeed")
	}
	_ = strings.TrimSpace("")
}
