package main

import (
	"os"
	"path"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"
)

func runGitRO(cwd string, timeout time.Duration, args ...string) (int, string, string) {
	gitBin := findGitRO()
	cmdArgs := append([]string{}, args...)
	code, out, errStr, _ := runProcRO(timeout, cwd, map[string]string{
		"GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C", "GIT_OPTIONAL_LOCKS": "0",
	}, gitBin, cmdArgs...)
	return code, out, errStr
}

func normalizeRemoteURL(raw string) string {
	s := strings.TrimSpace(raw)
	if strings.HasPrefix(s, "git@") {
		m := regexp.MustCompile(`^git@([^:]+):(.+?)(?:\.git)?$`).FindStringSubmatch(s)
		if m != nil {
			return "https://" + m[1] + "/" + m[2]
		}
	}
	if strings.HasPrefix(s, "https://") || strings.HasPrefix(s, "http://") {
		return regexp.MustCompile(`\.git$`).ReplaceAllString(s, "")
	}
	return ""
}

type porcelainResult struct {
	Branch, OID, Upstream                  string
	Ahead, Behind                          int
	Staged, Modified, Untracked, Conflicts int
	DirtyTotal                             int
	Files                                  []map[string]any
}

func parsePorcelainV2(out string) porcelainResult {
	r := porcelainResult{Files: []map[string]any{}}
	for _, line := range strings.Split(out, "\n") {
		switch {
		case strings.HasPrefix(line, "# branch.head "):
			r.Branch = strings.TrimSpace(line[len("# branch.head "):])
		case strings.HasPrefix(line, "# branch.oid "):
			r.OID = strings.TrimSpace(line[len("# branch.oid "):])
		case strings.HasPrefix(line, "# branch.upstream "):
			r.Upstream = strings.TrimSpace(line[len("# branch.upstream "):])
		case strings.HasPrefix(line, "# branch.ab "):
			for _, p := range strings.Fields(line[len("# branch.ab "):]) {
				if strings.HasPrefix(p, "+") {
					if n, err := strconv.Atoi(p[1:]); err == nil {
						r.Ahead = n
					}
				} else if strings.HasPrefix(p, "-") {
					if n, err := strconv.Atoi(p[1:]); err == nil {
						r.Behind = n
					}
				}
			}
		case strings.HasPrefix(line, "1 ") || strings.HasPrefix(line, "2 "):
			xy := line[2:4]
			if xy[0] != '.' {
				r.Staged++
			}
			if xy[1] != '.' {
				r.Modified++
			}
			beforeTab := strings.SplitN(line, "\t", 2)[0]
			fs := strings.Split(beforeTab, " ")
			pathPart := fs[len(fs)-1]
			if len(r.Files) < 16 {
				r.Files = append(r.Files, map[string]any{"code": xy, "path": pathPart})
			}
		case strings.HasPrefix(line, "u "):
			r.Conflicts++
			fs := strings.Split(line, " ")
			pathPart := fs[len(fs)-1]
			if len(r.Files) < 16 {
				r.Files = append(r.Files, map[string]any{"code": "UU", "path": pathPart})
			}
		case strings.HasPrefix(line, "? "):
			r.Untracked++
			if len(r.Files) < 16 {
				r.Files = append(r.Files, map[string]any{"code": "??", "path": line[2:]})
			}
		}
	}
	if r.Branch == "(detached)" {
		if r.OID != "" && r.OID != "(initial)" {
			r.Branch = "@" + clipStr(r.OID, 7)
		} else {
			r.Branch = "detached"
		}
	}
	if r.Branch == "" {
		r.Branch = "HEAD"
	}
	if r.OID != "" && r.OID != "(initial)" {
		r.OID = clipStr(r.OID, 7)
	} else {
		r.OID = ""
	}
	r.DirtyTotal = r.Staged + r.Modified + r.Untracked + r.Conflicts
	return r
}

func clipStr(s string, n int) string {
	if len(s) <= n {
		return s
	}
	return s[:n]
}

func parsePulseRO(pulseOut string) []int {
	pulse := make([]int, 14)
	now := time.Now()
	today := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, time.Local)
	for _, ln := range strings.Split(pulseOut, "\n") {
		s := strings.TrimSpace(ln)
		if !isDigitsStr(s) {
			continue
		}
		n, err := strconv.ParseInt(s, 10, 64)
		if err != nil {
			continue
		}
		d := time.Unix(n, 0).In(time.Local)
		dDay := time.Date(d.Year(), d.Month(), d.Day(), 0, 0, 0, 0, time.Local)
		delta := int(today.Sub(dDay).Hours() / 24)
		if delta >= 0 && delta < 14 {
			pulse[13-delta]++
		}
	}
	return pulse
}

func isDigitsStr(s string) bool {
	if s == "" {
		return false
	}
	for i := 0; i < len(s); i++ {
		if s[i] < '0' || s[i] > '9' {
			return false
		}
	}
	return true
}

func parseCommitsRO(logOut string, limit int) []map[string]any {
	commits := []map[string]any{}
	for _, ln := range strings.Split(logOut, "\n") {
		parts := strings.SplitN(ln, "\x1f", 4)
		if len(parts) != 4 {
			continue
		}
		ts := int64(0)
		if isDigitsStr(parts[1]) {
			ts, _ = strconv.ParseInt(parts[1], 10, 64)
			ts *= 1000
		}
		commits = append(commits, map[string]any{"hash": parts[0], "ts": ts, "author": parts[2], "subject": parts[3]})
		if len(commits) >= limit {
			break
		}
	}
	return commits
}

func parseWorktreesLocal(repoPath string) []map[string]any {
	wts := []map[string]any{}
	_, out, _ := runGitRO(repoPath, 3*time.Second, "worktree", "list", "--porcelain")
	if strings.TrimSpace(out) == "" {
		return wts
	}
	mainReal, _ := filepath.EvalSymlinks(repoPath)
	for _, blk := range strings.Split(strings.TrimSpace(out), "\n\n") {
		blk = strings.TrimSpace(blk)
		if blk == "" {
			continue
		}
		wtPath, branch := "", ""
		detached := false
		for _, ln := range strings.Split(blk, "\n") {
			if strings.HasPrefix(ln, "worktree ") {
				wtPath = strings.TrimSpace(ln[len("worktree "):])
			} else if strings.HasPrefix(ln, "branch ") {
				branch = strings.ReplaceAll(strings.TrimSpace(ln[len("branch "):]), "refs/heads/", "")
			} else if ln == "detached" {
				detached = true
			}
		}
		if wtPath == "" {
			continue
		}
		wtReal := wtPath
		if resolved, err := filepath.EvalSymlinks(wtPath); err == nil {
			wtReal = resolved
		}
		if wtReal == mainReal {
			continue
		}
		wtDirty := 0
		if fi, err := os.Stat(wtPath); err == nil && fi.IsDir() {
			_, wout, _ := runGitRO(wtPath, 2*time.Second, "status", "--porcelain")
			for _, l := range strings.Split(wout, "\n") {
				if strings.TrimSpace(l) != "" {
					wtDirty++
				}
			}
		}
		b := branch
		if b == "" {
			if detached {
				b = "detached"
			} else {
				b = "HEAD"
			}
		}
		wts = append(wts, map[string]any{"id": wtPath, "name": filepath.Base(wtPath), "path": wtPath, "branch": b, "dirty": wtDirty})
	}
	return wts
}

func parseWorktreesRemote(text, canonicalPath, host string) []map[string]any {
	wts := []map[string]any{}
	main := strings.TrimRight(canonicalPath, "/")
	if main == "" {
		main = "/"
	}
	for _, ln := range strings.Split(text, "\n") {
		if !strings.HasPrefix(ln, "WT\t") {
			continue
		}
		parts := strings.Split(ln, "\t")
		if len(parts) < 4 {
			continue
		}
		wtPath := strings.TrimSpace(parts[1])
		if wtPath == "" {
			continue
		}
		pNorm := strings.TrimRight(wtPath, "/")
		if pNorm == "" {
			pNorm = "/"
		}
		if pNorm == main {
			continue
		}
		branch := firstNonEmptyRO(strings.TrimSpace(parts[2]), "HEAD")
		dirty, _ := strconv.Atoi(strings.TrimSpace(parts[3]))
		wts = append(wts, map[string]any{
			"id": "ssh://" + host + wtPath, "name": path.Base(pNorm), "path": wtPath, "branch": branch, "dirty": dirty,
		})
	}
	return wts
}

var sectionRe = regexp.MustCompile(`^@@[A-Z0-9_]+$`)

func parseSectionsRO(out string) map[string]string {
	sections := map[string]string{}
	cur := ""
	buf := []string{}
	flush := func() {
		if cur != "" {
			sections[cur] = strings.Join(buf, "\n")
		}
	}
	for _, line := range strings.Split(out, "\n") {
		if sectionRe.MatchString(line) {
			flush()
			cur = line[2:]
			buf = []string{}
		} else if cur != "" {
			buf = append(buf, line)
		}
	}
	flush()
	return sections
}

func buildSummaryRO(pathStr, name, rootLabel, host, statusOut, logOut, pulseOut, stashOut, remoteOut string, worktrees []map[string]any) map[string]any {
	st := parsePorcelainV2(statusOut)
	lastHash, lastAuthor, lastSubject := "", "", ""
	var lastTS int64
	for _, ln := range strings.Split(logOut, "\n") {
		if strings.TrimSpace(ln) == "" {
			continue
		}
		parts := strings.SplitN(ln, "\x1f", 4)
		if len(parts) == 4 {
			lastHash = parts[0]
			sec, _ := strconv.ParseInt(strings.TrimSpace(parts[1]), 10, 64)
			lastTS = sec * 1000
			lastAuthor = parts[2]
			lastSubject = parts[3]
		}
		break
	}
	pulse := parsePulseRO(pulseOut)
	stashes := 0
	for _, x := range strings.Split(stashOut, "\n") {
		if strings.TrimSpace(x) != "" {
			stashes++
		}
	}
	remoteWeb := normalizeRemoteURL(strings.TrimSpace(remoteOut))
	nowMS := time.Now().UnixMilli()
	ageHours := 9999.0
	if lastTS > 0 {
		ageHours = float64(nowMS-lastTS) / 3600000.0
	}
	orbitRing := 3
	if ageHours <= 24 {
		orbitRing = 0
	} else if ageHours <= 24*7 {
		orbitRing = 1
	} else if ageHours <= 24*30 {
		orbitRing = 2
	}
	health := "clean"
	switch {
	case st.Conflicts > 0:
		health = "conflict"
	case st.DirtyTotal > 0:
		health = "dirty"
	case st.Ahead > 0 || st.Behind > 0:
		health = "unsynced"
	case orbitRing == 3:
		health = "dormant"
	}
	repoID := pathStr
	if host != "" {
		repoID = "ssh://" + host + pathStr
	}
	oid := st.OID
	if oid == "" {
		oid = lastHash
	}
	sumPulse := 0
	for _, v := range pulse {
		sumPulse += v
	}
	files := st.Files
	if files == nil {
		files = []map[string]any{}
	}
	if worktrees == nil {
		worktrees = []map[string]any{}
	}
	return map[string]any{
		"id": repoID, "name": name, "path": pathStr, "host": host, "remote": host != "", "root": rootLabel,
		"branch": st.Branch, "oid": oid, "upstream": st.Upstream,
		"ahead": st.Ahead, "behind": st.Behind, "staged": st.Staged, "modified": st.Modified, "untracked": st.Untracked,
		"conflicts": st.Conflicts, "dirty_total": st.DirtyTotal, "files": files, "stashes": stashes,
		"worktrees": worktrees, "last_commit_ts": lastTS, "last_commit_hash": lastHash,
		"last_commit_author": lastAuthor, "last_commit_subject": lastSubject,
		"age_hours": roundDigits(ageHours, 1), "orbit_ring": orbitRing, "pulse_14d": pulse,
		"commits_14d": sumPulse, "remote_url": remoteWeb, "health": health,
	}
}

func firstNonEmptyRO(vals ...string) string {
	for _, s := range vals {
		if s != "" {
			return s
		}
	}
	return ""
}
