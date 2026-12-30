
repo=$1; shift
cd "$repo" 2>/dev/null || exit 91
export GIT_TERMINAL_PROMPT=0 LC_ALL=C GIT_OPTIONAL_LOCKS=0
exec git "$@"
