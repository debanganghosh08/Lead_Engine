#!/usr/bin/env bash
# clone.sh owner/repo  -> shallow clone into _vendor_tmp/<repo>, at most 3 there at once, logged. Big blobs are skipped.
set -e
cd "$(dirname "$0")/.."; repo="$1"; name="$(basename "$repo")"; dst="_vendor_tmp/$name"
[[ "$repo" =~ ^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$ ]] || { echo "owner/repo please"; exit 1; }
for i in $(seq 1 60); do n=$(find _vendor_tmp -mindepth 1 -maxdepth 1 -type d | wc -l); [ "$n" -lt 3 ] && break; echo "3 clones already here, waiting"; sleep 20; done
[ "$n" -lt 3 ] || { echo "still 3 clones"; exit 2; }
kb=$(curl -s --max-time 40 -A "LeadEngineBot/0.1" "https://api.github.com/repos/$repo" | grep -oE '"size": *[0-9]+' | head -1 | tr -dc 0-9)
[ -n "$kb" ] && [ "$kb" -gt 300000 ] && { echo "over 300 MB, skip"; exit 3; }
GIT_LFS_SKIP_SMUDGE=1 git -c core.hooksPath=/dev/null -c core.symlinks=false clone -q --depth 1 --filter=blob:limit=150k --no-tags --single-branch "https://github.com/$repo.git" "$dst" || true
[ -d "$dst/.git" ] || { echo "clone failed"; exit 4; }
echo "$(date -Is)|$name|https://github.com/$repo|$(git -C "$dst" rev-parse HEAD)|$(du -sm "$dst" | cut -f1)MB" >> _vendor_tmp/CLONES.log
echo "$dst  repo size ${kb}KB  here $(du -sh "$dst" | cut -f1)"
