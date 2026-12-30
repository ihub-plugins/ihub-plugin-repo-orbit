package main

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"

	kit "ihub-plugin-repo-orbit/kit"
)

var skipDirs = map[string]bool{
	".git": true, "node_modules": true, ".venv": true, "venv": true, ".env": true, "__pycache__": true, ".pytest_cache": true,
	".mypy_cache": true, ".ruff_cache": true, "dist": true, "build": true, "target": true, ".next": true, ".nuxt": true,
	".output": true, ".cache": true, ".turbo": true, "Pods": true, "DerivedData": true, ".Trash": true, "Library": true,
	"vendor": true, "coverage": true, ".idea": true, ".vscode": true,
}

var defaultRootCandidates = []string{"Projects", "Code", "Workspace", "Workspaces", "Developer", "src"}
var sshHostRe = regexp.MustCompile(`^[A-Za-z0-9_][A-Za-z0-9_.@\-:\[\]]*$`)

type sshEntry struct {
	Host     string `json:"host"`
	Root     string `json:"root"`
	MaxDepth int    `json:"max_depth"`
}

type roConfig struct {
	Roots    []string   `json:"roots"`
	MaxDepth int        `json:"max_depth"`
	SSH      []sshEntry `json:"ssh"`
}

func configDirRO() string {
	if v := strings.TrimSpace(os.Getenv("IHUB_CONFIG_DIR")); v != "" {
		return v
	}
	h, _ := os.UserHomeDir()
	return filepath.Join(h, ".ihub")
}

func configPathRO() string { return pluginDataPath("repo-orbit.json") }

func hostThemeRO() string {
	if b, err := os.ReadFile(filepath.Join(configDirRO(), "ihub.yaml")); err == nil {
		for _, line := range strings.Split(string(b), "\n") {
			t := strings.TrimSpace(strings.SplitN(line, "#", 2)[0])
			if strings.HasPrefix(t, "theme:") {
				v := strings.ToLower(strings.Trim(strings.TrimSpace(t[6:]), "'\""))
				if v == "light" || v == "dark" {
					return v
				}
			}
		}
	}
	return "dark"
}

func defaultRoots() []string {
	if env := strings.TrimSpace(os.Getenv("REPO_ORBIT_ROOTS")); env != "" {
		out := []string{}
		for _, raw := range strings.Split(env, string(os.PathListSeparator)) {
			p := expandHomeR(strings.TrimSpace(raw))
			if fi, err := os.Stat(p); err == nil && fi.IsDir() {
				if abs, err := filepath.Abs(p); err == nil {
					p = abs
				}
				out = append(out, p)
			}
		}
		if len(out) > 0 {
			return out
		}
	}
	home, _ := os.UserHomeDir()
	found := []string{}
	for _, name := range defaultRootCandidates {
		p := filepath.Join(home, name)
		if fi, err := os.Stat(p); err == nil && fi.IsDir() {
			abs, _ := filepath.Abs(p)
			found = append(found, abs)
		}
	}
	return found
}

func expandHomeR(p string) string {
	if p == "~" || strings.HasPrefix(p, "~/") {
		if h, err := os.UserHomeDir(); err == nil {
			if p == "~" {
				return h
			}
			return filepath.Join(h, p[2:])
		}
	}
	return p
}

func validSSHHost(host string) bool {
	return host != "" && len(host) <= 200 && !strings.HasPrefix(host, "-") && sshHostRe.MatchString(host)
}

func normalizeSSHRoot(raw any) (string, error) {
	s, ok := raw.(string)
	if !ok {
		return "", errors.New("ssh root must be a string")
	}
	s = strings.TrimSpace(s)
	if s == "" {
		return "", errors.New("invalid ssh root")
	}
	for _, r := range s {
		if r < 32 {
			return "", errors.New("invalid ssh root")
		}
	}
	if !(strings.HasPrefix(s, "/") || s == "~" || strings.HasPrefix(s, "~/")) {
		return "", errors.New("ssh root must be absolute or start with ~/")
	}
	s = strings.TrimRight(s, "/")
	if s == "" {
		s = "/"
	}
	return s, nil
}

func normalizeSSHEntries(raw any, defaultDepth int) ([]sshEntry, error) {
	out := []sshEntry{}
	if raw == nil {
		return out, nil
	}
	var items []any
	switch v := raw.(type) {
	case []any:
		items = v
	case map[string]any:
		items = []any{v}
	default:
		return nil, errors.New("ssh config must be a list")
	}
	seen := map[string]bool{}
	for _, it := range items {
		m, ok := it.(map[string]any)
		if !ok {
			return nil, errors.New("ssh entry must be an object")
		}
		host, _ := m["host"].(string)
		host = strings.TrimSpace(host)
		if !validSSHHost(host) {
			return nil, errors.New("invalid ssh host")
		}
		var rawRoots []any
		switch rr := m["roots"].(type) {
		case []any:
			rawRoots = rr
		case string:
			rawRoots = []any{rr}
		default:
			if r, ok := m["root"].(string); ok && r != "" {
				rawRoots = []any{r}
			}
		}
		if len(rawRoots) == 0 {
			return nil, errors.New("ssh root required")
		}
		depth := defaultDepth
		if dv, exists := m["max_depth"]; exists && dv != nil {
			switch n := dv.(type) {
			case float64:
				depth = int(n)
			case int:
				depth = n
			case string:
				if p, err := strconv.Atoi(n); err == nil {
					depth = p
				}
			}
		}
		depth = maxI(1, minI(5, depth))
		for _, r := range rawRoots {
			root, err := normalizeSSHRoot(r)
			if err != nil {
				return nil, err
			}
			key := host + "\x00" + root
			if seen[key] {
				continue
			}
			seen[key] = true
			out = append(out, sshEntry{Host: host, Root: root, MaxDepth: depth})
		}
	}
	return out, nil
}

func parseEnvSSH(defaultDepth int) []sshEntry {
	raw := strings.TrimSpace(os.Getenv("REPO_ORBIT_SSH"))
	entries := []sshEntry{}
	seen := map[string]bool{}
	for _, part := range strings.Split(raw, ";") {
		part = strings.TrimSpace(part)
		if part == "" || !strings.Contains(part, ":") {
			continue
		}
		h, r, _ := strings.Cut(part, ":")
		h, r = strings.TrimSpace(h), strings.TrimSpace(r)
		if !validSSHHost(h) {
			continue
		}
		root, err := normalizeSSHRoot(r)
		if err != nil {
			continue
		}
		k := h + "\x00" + root
		if seen[k] {
			continue
		}
		seen[k] = true
		entries = append(entries, sshEntry{Host: h, Root: root, MaxDepth: maxI(1, minI(5, defaultDepth))})
	}
	return entries
}

func loadConfigRO() roConfig {
	roots := defaultRoots()
	depth := 3
	ssh := []sshEntry{}
	if raw, err := os.ReadFile(configPathRO()); err == nil {
		var doc map[string]any
		if json.Unmarshal(raw, &doc) == nil {
			if fr, ok := doc["roots"].([]any); ok && len(fr) > 0 {
				cand := []string{}
				for _, item := range fr {
					if s, ok := item.(string); ok && strings.TrimSpace(s) != "" {
						cand = append(cand, expandHomeR(s))
					}
				}
				if len(cand) > 0 {
					roots = cand
				}
			}
			if md, ok := toIntRO(doc["max_depth"]); ok {
				depth = maxI(1, minI(5, md))
			}
			sshRaw := doc["ssh"]
			if sshRaw == nil {
				sshRaw = doc["ssh_targets"]
			}
			if sshRaw != nil {
				if parsed, err := normalizeSSHEntries(sshRaw, depth); err == nil {
					ssh = parsed
				} else {
					ssh = []sshEntry{}
				}
			}
		}
	}
	if strings.TrimSpace(os.Getenv("REPO_ORBIT_ROOTS")) != "" {
		if envRoots := defaultRoots(); len(envRoots) > 0 {
			roots = envRoots
		}
	}
	if strings.TrimSpace(os.Getenv("REPO_ORBIT_SSH")) != "" {
		if parsed := parseEnvSSH(depth); len(parsed) > 0 {
			ssh = parsed
		}
	}
	if roots == nil {
		roots = []string{}
	}
	return roConfig{Roots: roots, MaxDepth: depth, SSH: ssh}
}

func toIntRO(v any) (int, bool) {
	switch n := v.(type) {
	case float64:
		return int(n), true
	case int:
		return n, true
	case string:
		p, err := strconv.Atoi(strings.TrimSpace(n))
		return p, err == nil
	default:
		return 0, false
	}
}

func saveConfigRO(roots []string, maxDepth int, sshRaw any, hasSSH bool) (roConfig, error) {
	cleaned := []string{}
	seen := map[string]bool{}
	for _, r := range roots {
		if strings.TrimSpace(r) == "" {
			continue
		}
		p := expandHomeR(strings.TrimSpace(r))
		fi, err := os.Stat(p)
		if err != nil || !fi.IsDir() {
			continue
		}
		resolved := p
		if abs, err := filepath.EvalSymlinks(p); err == nil {
			resolved = abs
		} else if abs2, err2 := filepath.Abs(p); err2 == nil {
			resolved = abs2
		}
		if !seen[resolved] {
			seen[resolved] = true
			cleaned = append(cleaned, resolved)
		}
	}
	depth := maxI(1, minI(5, maxDepth))
	var rawSSH any = []any{}
	if hasSSH {
		rawSSH = sshRaw
	} else {
		cur := loadConfigRO()
		rawSSH = cur.SSH
	}
	sshEntries, err := normalizeSSHEntries(rawSSH, depth)
	if err != nil {
		return roConfig{}, err
	}
	if cleaned == nil {
		cleaned = []string{}
	}
	cfg := roConfig{Roots: cleaned, MaxDepth: depth, SSH: sshEntries}
	raw, err := json.MarshalIndent(cfg, "", "  ")
	if err != nil {
		return cfg, err
	}
	err = kit.WriteFileAtomic(configPathRO(), raw, 0o644)
	return cfg, err
}

func pluginDataPath(fileName string) string {
	dir := strings.TrimSpace(os.Getenv("IHUB_DATA_DIR"))
	if dir == "" {
		dir = filepath.Join(kit.ConfigRoot(), "data", "repo-orbit")
	}
	target := filepath.Join(dir, fileName)
	if _, err := os.Stat(target); os.IsNotExist(err) {
		legacy := filepath.Join(kit.ConfigRoot(), fileName)
		if fi, lerr := os.Stat(legacy); lerr == nil && !fi.IsDir() {
			if os.MkdirAll(filepath.Dir(target), 0o755) == nil {
				_ = os.Rename(legacy, target)
			}
		}
	}
	return target
}
