
export LC_ALL=C
walk() {
  d=$1; dep=$2; lbl=$3
  if [ -d "$d/.git" ]; then
    printf '%s\0%s\0' "$lbl" "$d"
    return 0
  fi
  if [ -e "$d/.git" ]; then
    return 0
  fi
  [ "$dep" -le 0 ] && return 0
  for e in "$d"/*; do
    [ -e "$e" ] || continue
    [ -L "$e" ] && continue
    [ -d "$e" ] || continue
    n=${e##*/}
    case "$n" in
      node_modules|venv|dist|build|target|vendor|coverage|__pycache__|Library|Pods|DerivedData|.git|.venv|.next|.nuxt|.output|.cache|.turbo|.Trash|.idea|.vscode|.pytest_cache|.mypy_cache|.ruff_cache|.env) continue ;;
    esac
    case "$n" in
      .*) continue ;;
    esac
    walk "$e" $((dep - 1)) "$lbl"
  done
}
while [ "$#" -ge 2 ]; do
  root=$1; dep=$2; shift 2
  case "$root" in
    "~") root=$HOME ;;
    "~/"*) root="$HOME/${root#??}" ;;
  esac
  [ -d "$root" ] || continue
  lbl=${root%/}; lbl=${lbl##*/}
  [ -n "$lbl" ] || lbl="/"
  walk "$root" "$dep" "$lbl"
done
