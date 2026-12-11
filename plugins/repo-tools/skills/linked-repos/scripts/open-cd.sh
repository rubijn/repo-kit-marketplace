# open-cd: cd to a repo linked by context.json (bash and zsh).
#
# Source this file from your shell rc, through the link that
# the `linked-repos` skill (`install`) creates (it survives plugin updates):
#
#   source ~/.local/share/linked-repos/open-cd.sh
#
# The picker is the open-cd script on PATH; it writes the chosen path to a
# temporary file, and this function cds to it. `open-cd --list` moves nowhere.

open-cd() {
  local _open_cd_file _open_cd_rc
  _open_cd_file=$(mktemp "${TMPDIR:-/tmp}/open-cd.XXXXXX") || return 1
  command open-cd --output "$_open_cd_file" "$@"
  _open_cd_rc=$?
  if [ "$_open_cd_rc" -eq 0 ] && [ -s "$_open_cd_file" ]; then
    cd -- "$(cat "$_open_cd_file")" || _open_cd_rc=$?
  fi
  rm -f "$_open_cd_file"
  return "$_open_cd_rc"
}
