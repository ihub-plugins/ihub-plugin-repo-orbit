
repo=$1
cd "$repo" 2>/dev/null || exit 91
export GIT_TERMINAL_PROMPT=0 LC_ALL=C GIT_OPTIONAL_LOCKS=0
echo "@@REAL"; pwd -P
echo "@@STATUS"; git status --porcelain=v2 --branch 2>/dev/null
echo "@@LOG1"; git log -n 1 --format='%h%x1f%ct%x1f%an%x1f%s' 2>/dev/null
echo "@@PULSE"; git log --since="14 days ago" --format='%ct' -n 300 2>/dev/null
echo "@@STASH"; git stash list 2>/dev/null
echo "@@REMOTE"; git remote get-url origin 2>/dev/null
echo "@@WORKTREES"
wt_out=$(git worktree list --porcelain 2>/dev/null)
if [ -n "$wt_out" ]; then
  printf '%s\n' "$wt_out" | {
    p=""; b=""; det=0
    emit() {
      [ -n "$p" ] || return 0
      n=$(git -C "$p" status --porcelain 2>/dev/null | wc -l | tr -d ' ')
      bb=$b
      if [ -z "$bb" ]; then
        if [ "$det" = 1 ]; then bb=detached; else bb=HEAD; fi
      fi
      printf 'WT\t%s\t%s\t%s\n' "$p" "$bb" "$n"
    }
    while IFS= read -r ln; do
      case "$ln" in
        "worktree "*) p=${ln#worktree }; b=""; det=0 ;;
        "branch "*) b=${ln#branch }; b=${b#refs/heads/} ;;
        detached) det=1 ;;
        "") emit; p=""; b=""; det=0 ;;
      esac
    done
    emit
  }
fi
echo "@@END"
