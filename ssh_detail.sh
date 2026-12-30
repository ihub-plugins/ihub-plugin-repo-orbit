
repo=$1
cd "$repo" 2>/dev/null || exit 91
export GIT_TERMINAL_PROMPT=0 LC_ALL=C GIT_OPTIONAL_LOCKS=0
echo "@@STATUS"; git status --short 2>/dev/null
echo "@@DIFF"
if git diff --stat HEAD 2>/dev/null; then :; else git diff --stat 2>/dev/null; fi
echo "@@LOG"; git log -n 10 --format='%h%x1f%ct%x1f%an%x1f%s' 2>/dev/null
echo "@@BRANCHES"; git branch --format='%(refname:short)' 2>/dev/null
echo "@@END"
