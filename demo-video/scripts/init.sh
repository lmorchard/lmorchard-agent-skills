#!/usr/bin/env bash
# Start a demo-video project from the templates.
#   init.sh <project dir>
# Creates the folders, copies the templates (never over an existing file), and makes
# the project a local git repository (media folders ignored). Then run doctor.sh.
set -euo pipefail
[ $# -eq 1 ] || { echo "usage: init.sh <project dir>" >&2; exit 2; }
SKILL="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
T="$SKILL/templates"
P="$1"
mkdir -p "$P"/{assets/music,captures,narration,out,takes,tapes}
copy() {  # copy <template> <dest>, unless dest exists
  if [ -e "$P/$2" ]; then echo "  keep  $2"; else cp "$T/$1" "$P/$2" && echo "  new   $2"; fi
}
copy beats.md beats.md
copy Makefile Makefile
copy takes.json takes/takes.json
copy pages.json pages.json
copy decor.html assets/decor.html
copy env.sh env.sh
copy gitignore .gitignore
copy assets/theme.css assets/theme.css
copy assets/title-card.html assets/title-card.html
copy assets/outro-card.html assets/outro-card.html
copy tapes/common.tape tapes/common.tape
copy tapes/01-example.tape tapes/01-example.tape
if [ ! -d "$P/.git" ]; then git -C "$P" init -q && echo "  git   local repository (no remote)"; fi
echo "next: $SKILL/scripts/doctor.sh, then the day-1 checklist in SKILL.md"
