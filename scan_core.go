package main

import (
	"context"
	"os"
	"os/exec"
	"path"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"
)

type repoTask struct{ kind, host, path, label string }
type sshDiscovered struct {
	Host  string
	Path  string
	Label string
}

type repoScanner struct {
	mu      sync.Mutex
	ttl     time.Duration
	cache   map[string]any
	cacheTS time.Time
	targets map[string]map[string]string
}

func newRepoScanner() *repoScanner {
	return &repoScanner{ttl: 20 * time.Second, targets: map[string]map[string]string{}}
}

var globalROScanner = newRepoScanner()

func (s *repoScanner) invalidate() {
	s.mu.Lock()
	s.cache = nil
	s.mu.Unlock()
}

func (s *repoScanner) runGit(dir string, timeout time.Duration, args ...string) (int, string, string) {
	return runGitRO(dir, timeout, args...)
}

func runProcStdin(timeout time.Duration, stdin string, args ...string) (int, string, string) {
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	cmd := exec.CommandContext(ctx, args[0], args[1:]...)
	cmd.Env = append(os.Environ(), "LC_ALL=C")
	if stdin != "" {
		cmd.Stdin = strings.NewReader(stdin)
	}
	out, err := cmd.Output()
	if ctx.Err() == context.DeadlineExceeded {
		return 124, "", "ssh timeout"
	}
	code := 0
	var stderr string
	if err != nil {
		if ee, ok := err.(*exec.ExitError); ok {
			code = ee.ExitCode()
			stderr = string(ee.Stderr)
		} else {
			code = 1
			stderr = err.Error()
		}
	}
	return code, string(out), stderr
}

func (s *repoScanner) sshCmdArgs(host string, useControl bool) []string {
	bin := findSSHRO()
	args := []string{bin, "-o", "BatchMode=yes", "-o", "ConnectTimeout=6", "-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=2", "-o", "LogLevel=ERROR"}
	if useControl {
		ctlDir := filepath.Join(configDirRO(), "ssh")
		_ = os.MkdirAll(ctlDir, 0o700)
		_ = os.Chmod(ctlDir, 0o700)
		args = append(args, "-o", "ControlMaster=auto", "-o", "ControlPath="+filepath.Join(ctlDir, "cm-%C"), "-o", "ControlPersist=60")
	}
	return append(args, host)
}

func (s *repoScanner) runSSH(host, script string, args []string, timeout time.Duration) (int, string, string) {
	if !validSSHHost(host) {
		return 1, "", "invalid ssh host"
	}
	quoted := make([]string, len(args))
	for i, a := range args {
		quoted[i] = shlexQuote(a)
	}
	remoteCmd := "sh -s -- " + strings.Join(quoted, " ")
	for _, useControl := range []bool{true, false} {
		cmdArgs := append(s.sshCmdArgs(host, useControl), remoteCmd)
		rc, out, errStr := runProcStdin(timeout, script, cmdArgs...)
		if rc == 0 || !useControl {
			return rc, out, errStr
		}
		low := strings.ToLower(errStr)
		if !strings.Contains(low, "control") && !strings.Contains(low, "mux") && !strings.Contains(low, "multiplex") {
			return rc, out, errStr
		}
	}
	return 1, "", "ssh failed"
}

func (s *repoScanner) discoverLocal(roots []string, maxDepth int) []map[string]string {
	seen := map[string]bool{}
	found := []map[string]string{}
	var walk func(string, string, int)
	walk = func(dir, label string, depth int) {
		if fi, err := os.Stat(filepath.Join(dir, ".git")); err == nil && fi.IsDir() {
			real := dir
			if r, err := filepath.EvalSymlinks(dir); err == nil {
				real = r
			}
			if !seen[real] {
				seen[real] = true
				found = append(found, map[string]string{"path": dir, "label": label, "real": real})
			}
			return
		}
		if fi, err := os.Stat(filepath.Join(dir, ".git")); err == nil && fi.Mode().IsRegular() {
			return
		}
		if depth <= 0 {
			return
		}
		entries, err := os.ReadDir(dir)
		if err != nil {
			return
		}
		sort.Slice(entries, func(i, j int) bool { return strings.ToLower(entries[i].Name()) < strings.ToLower(entries[j].Name()) })
		for _, e := range entries {
			name := e.Name()
			if skipDirs[name] || strings.HasPrefix(name, ".") {
				continue
			}
			full := filepath.Join(dir, name)
			if fi, err := os.Lstat(full); err == nil && fi.Mode()&os.ModeSymlink != 0 {
				continue
			}
			if e.IsDir() {
				walk(full, label, depth-1)
			}
		}
	}
	for _, root := range roots {
		rp := expandHomeR(root)
		if fi, err := os.Stat(rp); err != nil || !fi.IsDir() {
			continue
		}
		label := filepath.Base(strings.TrimRight(rp, "/"))
		if label == "" || label == "/" {
			label = root
		}
		walk(rp, label, maxDepth)
	}
	return found
}

func (s *repoScanner) discoverSSH(host string, entries []sshEntry) ([]sshDiscovered, string) {
	args := []string{}
	for _, e := range entries {
		args = append(args, e.Root, strconv.Itoa(maxI(1, e.MaxDepth)))
	}
	rc, out, errStr := s.runSSH(host, sshDiscoverScript, args, 20*time.Second)
	items := []sshDiscovered{}
	seen := map[string]bool{}
	tokens := strings.Split(out, "\x00")
	for i := 0; i+1 < len(tokens); i += 2 {
		label, p := tokens[i], tokens[i+1]
		if label == "" {
			label = "/"
		}
		if p == "" || seen[p] {
			continue
		}
		seen[p] = true
		items = append(items, sshDiscovered{Host: host, Path: p, Label: label})
	}
	errMsg := ""
	if rc != 0 {
		src := errStr
		if src == "" {
			src = out
		}
		lines := strings.Split(strings.TrimSpace(src), "\n")
		line := ""
		if len(lines) > 0 {
			line = lines[0]
		}
		if line == "" {
			line = "ssh exited " + strconv.Itoa(rc)
		}
		errMsg = clipStr(line, 200)
	}
	return items, errMsg
}

func (s *repoScanner) localSummary(p, rootLabel string) map[string]any {
	rc, stOut, _ := s.runGit(p, 4*time.Second, "status", "--porcelain=v2", "--branch", "--untracked-files=normal")
	if rc != 0 {
		return nil
	}
	_, logOut, _ := s.runGit(p, 4*time.Second, "log", "-n", "200", "--format=%H%x1f%ct%x1f%an%x1f%s")
	_, pulseOut, _ := s.runGit(p, 4*time.Second, "log", "--since=14 days ago", "--format=%ct")
	_, stashOut, _ := s.runGit(p, 3*time.Second, "stash", "list", "--format=%gd")
	_, remoteOut, _ := s.runGit(p, 2*time.Second, "config", "--get", "remote.origin.url")
	wts := parseWorktreesLocal(p)
	name := filepath.Base(strings.TrimRight(p, "/"))
	return buildSummaryRO(p, name, rootLabel, "", stOut, logOut, pulseOut, stashOut, remoteOut, wts)
}

func (s *repoScanner) remoteSummary(host, repoPath, rootLabel string) map[string]any {
	_, out, _ := s.runSSH(host, sshSummaryScript, []string{repoPath}, 15*time.Second)
	if !strings.Contains(out, "@@END") {
		return nil
	}
	sec := parseSectionsRO(out)
	canonical := strings.TrimSpace(sec["REAL"])
	if canonical == "" {
		canonical = repoPath
	}
	name := path.Base(strings.TrimRight(repoPath, "/"))
	if name == "" || name == "." {
		name = repoPath
	}
	wts := parseWorktreesRemote(sec["WORKTREES"], canonical, host)
	return buildSummaryRO(repoPath, name, rootLabel, host, sec["STATUS"], sec["LOG1"], sec["PULSE"], sec["STASH"], sec["REMOTE"], wts)
}

func (s *repoScanner) remoteDetail(host, repoPath string) map[string]any {
	_, out, _ := s.runSSH(host, sshDetailScript, []string{repoPath}, 15*time.Second)
	if !strings.Contains(out, "@@END") {
		return nil
	}
	sec := parseSectionsRO(out)
	commits := parseCommitsRO(sec["LOG"], 10)
	branches := []string{}
	for _, b := range strings.Split(sec["BRANCHES"], "\n") {
		b = strings.TrimSpace(b)
		if b != "" {
			branches = append(branches, b)
			if len(branches) >= 12 {
				break
			}
		}
	}
	if commits == nil {
		commits = []map[string]any{}
	}
	return map[string]any{
		"ok": true, "path": repoPath, "host": host, "status_short": strings.TrimSpace(sec["STATUS_SHORT"]),
		"diff_stat": strings.TrimSpace(sec["DIFF_STAT"]), "commits": commits, "branches": branches,
	}
}

func (s *repoScanner) Snapshot(force bool) map[string]any {
	now := time.Now()
	s.mu.Lock()
	if !force && s.cache != nil && now.Sub(s.cacheTS) < s.ttl {
		c := s.cache
		s.mu.Unlock()
		return c
	}
	s.mu.Unlock()

	cfg := loadConfigRO()
	disc := s.discoverLocal(cfg.Roots, cfg.MaxDepth)
	byHost := map[string][]sshEntry{}
	hostOrder := []string{}
	for _, e := range cfg.SSH {
		if _, exists := byHost[e.Host]; !exists {
			hostOrder = append(hostOrder, e.Host)
		}
		byHost[e.Host] = append(byHost[e.Host], e)
	}
	sort.Strings(hostOrder)

	sshFound := []sshDiscovered{}
	sshErrors := []map[string]string{}
	var wgHost sync.WaitGroup
	type hostRes struct {
		host  string
		items []sshDiscovered
		err   string
	}
	hrCh := make(chan hostRes, len(hostOrder))
	semHost := make(chan struct{}, 4)
	for _, h := range hostOrder {
		wgHost.Add(1)
		go func(host string, ents []sshEntry) {
			defer wgHost.Done()
			semHost <- struct{}{}
			items, errStr := s.discoverSSH(host, ents)
			<-semHost
			hrCh <- hostRes{host: host, items: items, err: errStr}
		}(h, byHost[h])
	}
	wgHost.Wait()
	close(hrCh)
	hrList := []hostRes{}
	for r := range hrCh {
		hrList = append(hrList, r)
	}
	sort.Slice(hrList, func(i, j int) bool { return hrList[i].host < hrList[j].host })
	for _, r := range hrList {
		sshFound = append(sshFound, r.items...)
		if r.err != "" {
			sshErrors = append(sshErrors, map[string]string{"host": r.host, "error": r.err})
		}
	}

	tasks := []repoTask{}
	for _, d := range disc {
		tasks = append(tasks, repoTask{kind: "local", path: d["path"], label: d["label"]})
	}
	for _, d := range sshFound {
		tasks = append(tasks, repoTask{kind: "ssh", host: d.Host, path: d.Path, label: d.Label})
	}
	results := make([]map[string]any, len(tasks))
	jobs := make(chan int)
	sem := make(chan struct{}, 12)
	var wg sync.WaitGroup
	for w := 0; w < minI(12, maxI(1, len(tasks))); w++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for idx := range jobs {
				t := tasks[idx]
				sem <- struct{}{}
				var item map[string]any
				func() {
					defer func() { _ = recover() }()
					if t.kind == "ssh" {
						item = s.remoteSummary(t.host, t.path, t.label)
					} else {
						item = s.localSummary(t.path, t.label)
					}
				}()
				<-sem
				results[idx] = item
			}
		}()
	}
	for i := range tasks {
		jobs <- i
	}
	close(jobs)
	wg.Wait()
	repos := []map[string]any{}
	for _, r := range results {
		if r != nil {
			repos = append(repos, r)
		}
	}
	prio := map[string]int{"conflict": 0, "dirty": 1, "unsynced": 2, "clean": 3, "dormant": 4}
	sort.SliceStable(repos, func(i, j int) bool {
		pi, pj := 9, 9
		if v, ok := prio[strVal(repos[i]["health"])]; ok {
			pi = v
		}
		if v, ok := prio[strVal(repos[j]["health"])]; ok {
			pj = v
		}
		if pi != pj {
			return pi < pj
		}
		ti, tj := int64Val(repos[i]["last_commit_ts"]), int64Val(repos[j]["last_commit_ts"])
		if ti != tj {
			return ti > tj
		}
		return strings.ToLower(strVal(repos[i]["name"])) < strings.ToLower(strVal(repos[j]["name"]))
	})

	totalDirty, totalConflicts, totalAhead, totalBehind, totalWT, totalStash, commits14d := 0, 0, 0, 0, 0, 0, 0
	unsyncedCnt, cleanCnt, dormantCnt := 0, 0, 0
	pulseTotal := make([]int, 14)
	for _, r := range repos {
		if numInt(r["dirty_total"]) > 0 {
			totalDirty++
		}
		if numInt(r["conflicts"]) > 0 {
			totalConflicts++
		}
		a, b := numInt(r["ahead"]), numInt(r["behind"])
		totalAhead += a
		totalBehind += b
		if a > 0 || b > 0 {
			unsyncedCnt++
		}
		if strVal(r["health"]) == "clean" {
			cleanCnt++
		}
		if strVal(r["health"]) == "dormant" {
			dormantCnt++
		}
		if wts, ok := r["worktrees"].([]map[string]any); ok {
			totalWT += len(wts)
		}
		totalStash += numInt(r["stashes"])
		if pArr, ok := r["pulse_14d"].([]int); ok {
			for i := 0; i < 14 && i < len(pArr); i++ {
				pulseTotal[i] += pArr[i]
			}
		}
		commits14d += numInt(r["commits_14d"])
	}
	if sshErrors == nil {
		sshErrors = []map[string]string{}
	}
	snap := map[string]any{
		"ok": true, "ts": time.Now().UnixMilli(), "theme": hostThemeRO(), "roots": cfg.Roots,
		"max_depth": cfg.MaxDepth, "ssh": cfg.SSH, "ssh_errors": sshErrors,
		"summary": map[string]any{
			"total": len(repos), "dirty": totalDirty, "conflicts": totalConflicts, "unsynced": unsyncedCnt,
			"clean": cleanCnt, "dormant": dormantCnt, "ahead_commits": totalAhead, "behind_commits": totalBehind,
			"worktrees": totalWT, "stashes": totalStash, "commits_14d": commits14d, "pulse_14d": pulseTotal,
		},
		"repos": repos,
	}
	targets := map[string]map[string]string{}
	for _, r := range repos {
		h := strVal(r["host"])
		targets[strVal(r["id"])] = map[string]string{"host": h, "path": strVal(r["path"])}
		wts, _ := r["worktrees"].([]map[string]any)
		for _, w := range wts {
			targets[strVal(w["id"])] = map[string]string{"host": h, "path": strVal(w["path"])}
		}
	}
	s.mu.Lock()
	s.cache = snap
	s.cacheTS = time.Now()
	s.targets = targets
	s.mu.Unlock()
	return snap
}

func numInt(v any) int { return intVal(v) }

func strVal(v any) string {
	s, _ := v.(string)
	return s
}

func intVal(v any) int {
	switch x := v.(type) {
	case int:
		return x
	case float64:
		return int(x)
	case int64:
		return int(x)
	default:
		return 0
	}
}

func int64Val(v any) int64 {
	switch x := v.(type) {
	case int64:
		return x
	case int:
		return int64(x)
	case float64:
		return int64(x)
	default:
		return 0
	}
}

func boolVal(v any) bool {
	b, _ := v.(bool)
	return b
}
