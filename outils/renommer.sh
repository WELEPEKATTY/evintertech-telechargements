#!/bin/sh
# Renomme des publications (titres, notes, fichiers) sans les republier : outils/renommer.sh <dossier>
# Le dossier contient titres.txt, fichiers.txt, retirer.txt et notes/<étiquette>.md (voir .github/workflows/renommer.yml).
set -e
DEPOT=$(cd "$(dirname "$0")/.." && pwd)
SOURCE=$(cd "$1" && pwd)
TRAVAIL=$(mktemp -d)
cd "$DEPOT"
git fetch -q origin main
git worktree prune
git worktree add -q --detach "$TRAVAIL/arbre" origin/main
cd "$TRAVAIL/arbre"
git checkout -q --orphan renommage
git rm -rq --cached . >/dev/null 2>&1 || true
git clean -fdxq -e .github
cp -r "$SOURCE"/. .
git add .github .
git commit -qm "Renommage de publications"
git push -q -f origin renommage
cd "$DEPOT" && git worktree remove --force "$TRAVAIL/arbre"
rm -rf "$TRAVAIL"
echo "Demandé (fait sur GitHub dans une minute)"
