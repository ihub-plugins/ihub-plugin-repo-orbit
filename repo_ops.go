package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

func (s *repoScanner) validateRepo(repoRef string) map[string]string {
	repoRef = strings.TrimSpace(repoRef)
	if repoRef == "" {
		return nil
	}
	s.mu.Lock()
	if len(s.targets) == 0 {
		s.mu.Unlock()
		s.Snapshot(false)
		s.mu.Lock()
	}
	t := s.targets[repoRef]
	s.mu.Unlock()
	return t
}

func (s *repoScanner) InspectRepo(repoRef string) map[string]any {
	target := s.validateRepo(repoRef)
	if target == nil {
		return nil
	}
	host, p := target["host"], target["path"]
	if host != "" {
		return s.remoteDetail(host, p)
	}
	rcS, stShort, _ := s.runGit(p, 3*time.Second, "status", "--short")
	rcD, diffStat, _ := s.runGit(p, 3*time.Second, "diff", "--stat", "HEAD")
	if rcD != 0 {
		_, diffStat, _ = s.runGit(p, 3*time.Second, "diff", "--stat")
	}
	rcL, logOut, _ := s.runGit(p, 3*time.Second, "log", "-n", "10", "--format=%h%x1f%ct%x1f%an%x1f%s")
	commits := []map[string]any{}
	if rcL == 0 {
		commits = parseCommitsRO(logOut, 10)
	}
	_, brOut, _ := s.runGit(p, 2*time.Second, "branch", "--format=%(refname:short)")
	branches := []string{}
	for _, b := range strings.Split(brOut, "\n") {
		b = strings.TrimSpace(b)
		if b != "" {
			branches = append(branches, b)
			if len(branches) >= 12 {
				break
			}
		}
	}
	if rcS != 0 {
		stShort = ""
	}
	return map[string]any{
		"ok": true, "path": p, "host": "", "status_short": strings.TrimSpace(stShort),
		"diff_stat": strings.TrimSpace(diffStat), "commits": commits, "branches": branches,
	}
}

func (s *repoScanner) runGitTimeout(dir string, timeout time.Duration, args ...string) (int, string, string) {
	return runGitRO(dir, timeout, args...)
}

func (s *repoScanner) RunAction(action, repoRef string) map[string]any {
	act := strings.ToLower(strings.TrimSpace(action))
	if act == "fetch_all" {
		snap := s.Snapshot(false)
		repos, _ := snap["repos"].([]map[string]any)
		type tgt struct{ host, path string }
		targets := []tgt{}
		for _, r := range repos {
			targets = append(targets, tgt{strVal(r["host"]), strVal(r["path"])})
		}
		oks := int64(0)
		var mu sync.Mutex
		jobs := make(chan tgt)
		var wg sync.WaitGroup
		for w := 0; w < 8; w++ {
			wg.Add(1)
			go func() {
				defer wg.Done()
				for t := range jobs {
					var rc int
					if t.host != "" {
						rc, _, _ = s.runSSH(t.host, sshGitScript, []string{t.path, "fetch", "--all", "--prune"}, 30*time.Second)
					} else {
						rc, _, _ = s.runGitTimeout(t.path, 15*time.Second, "fetch", "--all", "--prune")
					}
					if rc == 0 {
						mu.Lock()
						oks++
						mu.Unlock()
					}
				}
			}()
		}
		for _, t := range targets {
			jobs <- t
		}
		close(jobs)
		wg.Wait()
		okN := int(oks)
		s.invalidate()
		return map[string]any{"ok": okN == len(targets), "action": "fetch_all", "succeeded": okN, "failed": len(targets) - okN, "total": len(targets)}
	}

	target := s.validateRepo(repoRef)
	if target == nil {
		return map[string]any{"ok": false, "error": "repo_not_found"}
	}
	host, p := target["host"], target["path"]
	if act == "fetch" || act == "pull" {
		gitArgs := []string{"fetch", "--all", "--prune"}
		if act == "pull" {
			gitArgs = []string{"pull", "--ff-only"}
		}
		var rc int
		var out, errStr string
		if host != "" {
			args := append([]string{p}, gitArgs...)
			rc, out, errStr = s.runSSH(host, sshGitScript, args, 30*time.Second)
		} else {
			rc, out, errStr = s.runGitTimeout(p, 20*time.Second, gitArgs...)
		}
		s.invalidate()
		text := out
		if text == "" {
			text = errStr
		}
		text = strings.TrimSpace(text)
		if len(text) > 400 {
			text = text[:400]
		}
		return map[string]any{"ok": rc == 0, "action": act, "output": text}
	}
	if act == "open_vscode" {
		openCmd, _ := exec.LookPath("open")
		if openCmd == "" {
			openCmd = "/usr/bin/open"
		}
		if host != "" {
			codeBin, err1 := exec.LookPath("code")
			if err1 != nil {
				codeBin, err1 = exec.LookPath("code-insiders")
			}
			if err1 != nil {
				return map[string]any{"ok": false, "error": "code_not_found"}
			}
			go func() { _ = exec.Command(codeBin, "--remote", "ssh-remote+"+host, p).Run() }()
			return map[string]any{"ok": true, "action": "open_vscode", "target": "ssh://" + host + p, "host": host}
		}
		if cb, err := exec.LookPath("code"); err == nil {
			go func() { _ = exec.Command(cb, p).Run() }()
		} else {
			go func() { _ = exec.Command(openCmd, "-a", "Visual Studio Code", p).Run() }()
		}
		return map[string]any{"ok": true, "action": "open_vscode", "target": p}
	}
	if host != "" {
		if act == "open_finder" || act == "open_terminal" {
			return map[string]any{"ok": false, "error": "remote_unsupported"}
		}
		return map[string]any{"ok": false, "error": "invalid_action"}
	}
	if fi, err := os.Stat(p); err != nil || !fi.IsDir() {
		return map[string]any{"ok": false, "error": "repo_not_found"}
	}
	openBin := "/usr/bin/open"
	switch act {
	case "open_finder":
		go func() { _ = exec.Command(openBin, p).Run() }()
		return map[string]any{"ok": true, "action": "open_finder", "target": p}
	case "open_terminal":
		go func() { _ = exec.Command(openBin, "-a", "Terminal", p).Run() }()
		return map[string]any{"ok": true, "action": "open_terminal", "target": p}
	}
	return map[string]any{"ok": false, "error": "invalid_action"}
}

func (s *repoScanner) snapshotReposList(force bool) []map[string]any {
	snap := s.Snapshot(force)
	repos, _ := snap["repos"].([]map[string]any)
	return repos
}

func expandPathBase(p string) string { return filepath.Base(strings.TrimRight(p, "/")) }
