package main

import (
	_ "embed"
	"encoding/json"
	"fmt"
	"math"
	"strings"

	kit "ihub-plugin-repo-orbit/kit"
)

//go:embed locales/zh-CN.json
var zhRaw []byte

//go:embed locales/en.json
var enRaw []byte

//go:embed hero.html
var heroHTML string

//go:embed ssh_discover.sh
var sshDiscoverScript string

//go:embed ssh_summary.sh
var sshSummaryScript string

//go:embed ssh_detail.sh
var sshDetailScript string

//go:embed ssh_git.sh
var sshGitScript string

var catZH, catEN map[string]string

func init() {
	_ = json.Unmarshal(zhRaw, &catZH)
	_ = json.Unmarshal(enRaw, &catEN)
}

func tr(locale, key string, vars map[string]any) string {
	s := ""
	if kit.IsZh(locale) {
		s = catZH[key]
	}
	if s == "" {
		s = catEN[key]
	}
	if s == "" {
		s = key
	}
	for k, v := range vars {
		s = strings.ReplaceAll(s, "{"+k+"}", fmt.Sprint(v))
	}
	return s
}

func clipRO(s string, limit int) string {
	r := []rune(s)
	if len(r) <= limit {
		return s
	}
	return string(r[:maxI(limit-1, 0)]) + "…"
}

func pyRound(v float64) int { return int(math.RoundToEven(v)) }

func roundDigits(v float64, n int) float64 {
	p := math.Pow10(n)
	return math.RoundToEven(v*p) / p
}

func maxI(a, b int) int {
	if a > b {
		return a
	}
	return b
}

func minI(a, b int) int {
	if a < b {
		return a
	}
	return b
}
