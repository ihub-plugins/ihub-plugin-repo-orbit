package main

import (
	"encoding/json"
	"io"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	kit "ihub-plugin-repo-orbit/kit"
)

var roAllowedAssets = map[string]string{
	"style.css": "text/css; charset=utf-8",
	"orbit.js":  "text/javascript; charset=utf-8",
	"app.js":    "text/javascript; charset=utf-8",
}

func localeForRO(r *http.Request) string { return kit.Locale(r) }

func metaTagRO(item map[string]any) string {
	branch := strVal(item["branch"])
	if branch == "" {
		branch = "HEAD"
	}
	parts := []string{clipRO(branch, 14)}
	if v := intVal(item["dirty_total"]); v > 0 {
		parts = append(parts, "*"+strconv.Itoa(v))
	}
	if v := intVal(item["ahead"]); v > 0 {
		parts = append(parts, "↑"+strconv.Itoa(v))
	}
	if v := intVal(item["behind"]); v > 0 {
		parts = append(parts, "↓"+strconv.Itoa(v))
	}
	return strings.Join(parts, " ")
}

func NewHandler() http.Handler {
	mux := http.NewServeMux()

	mux.HandleFunc("GET /api/settings", func(w http.ResponseWriter, r *http.Request) {
		kit.WriteJSON(w, http.StatusOK, map[string]any{"ok": true, "settings": map[string]any{"ui_language": kit.ConfiguredLocale()}})
	})

	mux.HandleFunc("GET /tile/cells", func(w http.ResponseWriter, r *http.Request) {
		locale := localeForRO(r)
		snap := globalROScanner.Snapshot(false)
		s := snap["summary"].(map[string]any)
		total := intVal(s["total"])
		dirty := intVal(s["dirty"])
		ahead := intVal(s["ahead_commits"])
		behind := intVal(s["behind_commits"])
		conflicts := intVal(s["conflicts"])
		commits14 := intVal(s["commits_14d"])

		var summary string
		switch {
		case total == 0:
			summary = tr(locale, "tile.orbit.empty", nil)
		case dirty == 0 && ahead == 0 && behind == 0:
			summary = tr(locale, "tile.orbit.clean", nil)
		default:
			summary = tr(locale, "status.summary", map[string]any{"total": total, "dirty": dirty, "ahead": ahead, "behind": behind})
		}
		statusLevel := "ok"
		if conflicts > 0 {
			statusLevel = "alert"
		} else if dirty > 0 {
			statusLevel = "warn"
		}

		repos, _ := snap["repos"].([]map[string]any)
		detail := []kit.DetailItem{}
		for i, item := range repos {
			if i >= 4 {
				break
			}
			dname := strVal(item["name"])
			if host := strVal(item["host"]); host != "" {
				dname = host + ":" + dname
			}
			detail = append(detail, kit.DetailItem{Text: clipRO(dname, 24) + " · " + metaTagRO(item)})
		}
		heroItems := []map[string]any{}
		for i, item := range repos {
			if i >= 3 {
				break
			}
			dname := strVal(item["name"])
			if host := strVal(item["host"]); host != "" {
				dname = host + ":" + dname
			}
			heroItems = append(heroItems, map[string]any{"name": clipRO(dname, 24), "health": item["health"], "meta": metaTagRO(item)})
		}
		if repos == nil {
			repos = []map[string]any{}
		}
		cell := kit.Cell{
			ID:         "repo-orbit.live",
			Title:      tr(locale, "tile.orbit.title", nil),
			Status:     statusLevel,
			Summary:    clipRO(summary, 80),
			UpdatedAt:  time.Now().Unix(),
			Href:       "/?tool=repo-orbit",
			Zone:       "status",
			Order:      58,
			StaleAfter: 120,
			Source:     "repo-orbit:live",
			Detail:     detail,
			Blocks: []kit.Block{
				{Label: tr(locale, "tile.orbit.repos", nil), Value: strconv.Itoa(total)},
				{Label: tr(locale, "tile.orbit.dirty", nil), Value: strconv.Itoa(dirty)},
				{Label: tr(locale, "tile.orbit.commits14d", nil), Value: strconv.Itoa(commits14)},
			},
			Embed: &kit.CellEmbed{HTML: heroHTML, Data: map[string]any{
				"total": total, "dirty": dirty, "ahead": ahead, "behind": behind, "commits14d": commits14,
				"worktrees": intVal(s["worktrees"]), "pulse": s["pulse_14d"], "items": heroItems,
				"labels": map[string]any{
					"repos": tr(locale, "tile.orbit.repos", nil), "dirty": tr(locale, "tile.orbit.dirty", nil),
					"commits14d": tr(locale, "tile.orbit.commits14d", nil), "clean": tr(locale, "tile.orbit.clean", nil),
					"empty": tr(locale, "tile.orbit.empty", nil),
				},
			}},
		}
		kit.WriteJSON(w, http.StatusOK, map[string]any{"cells": []kit.Cell{cell}})
	})

	mux.HandleFunc("GET /api/repo-orbit/snapshot", func(w http.ResponseWriter, r *http.Request) {
		force := r.URL.Query().Get("refresh") != "" && r.URL.Query().Get("refresh") != "0" && r.URL.Query().Get("refresh") != "false"
		kit.WriteJSON(w, http.StatusOK, globalROScanner.Snapshot(force))
	})

	mux.HandleFunc("GET /api/repo-orbit/inspect", func(w http.ResponseWriter, r *http.Request) {
		locale := localeForRO(r)
		res := globalROScanner.InspectRepo(r.URL.Query().Get("repo"))
		if res == nil {
			kit.WriteJSON(w, http.StatusBadRequest, map[string]any{"ok": false, "error": tr(locale, "error.repo_not_found", nil)})
			return
		}
		kit.WriteJSON(w, http.StatusOK, res)
	})

	mux.HandleFunc("POST /api/repo-orbit/action", func(w http.ResponseWriter, r *http.Request) {
		locale := localeForRO(r)
		var body map[string]any
		if err := json.NewDecoder(io.LimitReader(r.Body, 64*1024)).Decode(&body); err != nil {
			kit.WriteJSON(w, http.StatusBadRequest, map[string]any{"ok": false, "error": tr(locale, "error.invalid_action", nil)})
			return
		}
		action := strings.TrimSpace(strVal(body["action"]))
		repo := strings.TrimSpace(strVal(body["repo"]))
		res := globalROScanner.RunAction(action, repo)
		code := strVal(res["error"])
		if !boolVal(res["ok"]) && code != "" {
			keys := map[string]string{
				"repo_not_found": "error.repo_not_found", "invalid_action": "error.invalid_action",
				"remote_unsupported": "error.remote_unsupported", "code_not_found": "error.code_not_found",
			}
			if key, ok := keys[code]; ok {
				if code == "repo_not_found" || code == "invalid_action" {
					kit.WriteJSON(w, http.StatusBadRequest, map[string]any{"ok": false, "error": tr(locale, key, nil)})
					return
				}
				kit.WriteJSON(w, http.StatusOK, map[string]any{"ok": false, "error": tr(locale, key, nil), "code": code})
				return
			}
		}
		kit.WriteJSON(w, http.StatusOK, res)
	})

	mux.HandleFunc("GET /api/repo-orbit/roots", func(w http.ResponseWriter, r *http.Request) {
		cfg := loadConfigRO()
		kit.WriteJSON(w, http.StatusOK, map[string]any{
			"ok": true, "roots": cfg.Roots, "max_depth": cfg.MaxDepth, "ssh": cfg.SSH, "config_path": configPathRO(),
		})
	})

	mux.HandleFunc("POST /api/repo-orbit/roots", func(w http.ResponseWriter, r *http.Request) {
		locale := localeForRO(r)
		var body map[string]any
		if !decodeROBody(w, r, &body) {
			return
		}
		cfg := loadConfigRO()
		roots := cfg.Roots
		if rl, ok := body["roots"].([]any); ok {
			roots = []string{}
			for _, x := range rl {
				if s, ok := x.(string); ok {
					roots = append(roots, s)
				}
			}
		}
		depth := cfg.MaxDepth
		if d, ok := toIntRO(body["max_depth"]); ok {
			depth = d
		}
		var sshList any = cfg.SSH
		if sshAny, exists := body["ssh"]; exists {
			sshList = sshAny
		}
		saved, err := saveConfigWithSSHRo(roots, depth, sshList)
		if err != nil {
			kit.WriteJSON(w, http.StatusBadRequest, map[string]any{"ok": false, "error": tr(locale, "error.invalid_ssh", nil)})
			return
		}
		globalROScanner.invalidate()
		kit.WriteJSON(w, http.StatusOK, map[string]any{"ok": true, "roots": saved.Roots, "max_depth": saved.MaxDepth, "ssh": saved.SSH})
	})

	mux.HandleFunc("GET /api/repo-orbit/assets/{name}", func(w http.ResponseWriter, r *http.Request) {
		locale := localeForRO(r)
		name := r.PathValue("name")
		ct, ok := roAllowedAssets[name]
		if !ok {
			kit.WriteJSON(w, http.StatusNotFound, map[string]any{"ok": false, "error": tr(locale, "error.invalid_asset", nil)})
			return
		}
		dir := os.Getenv("IHUB_PLUGIN_DIR")
		if dir == "" {
			dir = "."
		}
		raw, err := os.ReadFile(filepath.Join(dir, "panel", name))
		if err != nil {
			kit.WriteJSON(w, http.StatusNotFound, map[string]any{"ok": false, "error": tr(locale, "error.invalid_asset", nil)})
			return
		}
		w.Header().Set("Content-Type", ct)
		w.Header().Set("Cache-Control", "no-store")
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write(raw)
	})

	return mux
}

func saveConfigWithSSHRo(roots []string, depth int, sshList any) (roConfig, error) {
	// Convert typed []sshEntry into []any for normalizer
	switch t := sshList.(type) {
	case []sshEntry:
		arr := make([]any, len(t))
		for i, e := range t {
			arr[i] = map[string]any{"host": e.Host, "root": e.Root, "max_depth": e.MaxDepth}
		}
		return saveConfigRO(roots, depth, arr, true)
	default:
		return saveConfigRO(roots, depth, sshList, true)
	}
}

func decodeROBody(w http.ResponseWriter, r *http.Request, dst any) bool {
	if err := json.NewDecoder(io.LimitReader(r.Body, 128*1024)).Decode(dst); err != nil {
		kit.WriteJSON(w, http.StatusBadRequest, map[string]any{"ok": false, "error": err.Error()})
		return false
	}
	return true
}

func main() {
	if err := kit.Run("repo-orbit", NewHandler()); err != nil {
		log.Fatal(err)
	}
}
