#!/usr/bin/env bash
# Build a browser version of BeatStrike with pygbag.
#
#   ./build_web.sh            build into web_stage/build/web
#   ./build_web.sh --serve    build, then serve at http://localhost:8000
#
# Only the files the game needs are staged (no .git history, no root-level
# duplicate sprites, no debug frames). Music is NOT included by default:
# assets/music/ holds commercial recordings, which shouldn't be published.
# To ship music, put .ogg (or .mp3/.wav, converted automatically if ffmpeg is
# installed) files you have the rights to in ./web_music/.
set -euo pipefail
cd "$(dirname "$0")"

STAGE=web_stage
rm -rf "$STAGE"
mkdir -p "$STAGE/assets" "$STAGE/music" "$STAGE/charts"

cp main.py fp.py bp.py character.py timing.py webcompat.py dialogue.json "$STAGE/"
# Everything in assets/ except music and debug frames.
for entry in assets/*; do
  case "$(basename "$entry")" in music|frame_debug) continue ;; esac
  cp -r "$entry" "$STAGE/assets/"
done

if compgen -G "web_music/*" > /dev/null; then
  for f in web_music/*; do
    base="$(basename "${f%.*}")"
    case "${f##*.}" in
      ogg) cp "$f" "$STAGE/music/" ;;
      *)   if command -v ffmpeg >/dev/null; then
             ffmpeg -loglevel error -y -i "$f" -c:a libvorbis -q:a 4 "$STAGE/music/$base.ogg"
           else
             echo "skipping $f (needs ffmpeg to convert to .ogg)" >&2
           fi ;;
    esac
  done
fi

python3 -m pip install --quiet --user pygbag 2>/dev/null || true
if [ "${1:-}" = "--serve" ]; then
  python3 -m pygbag "$STAGE"
else
  python3 -m pygbag --build "$STAGE"
  echo
  echo "Built: $STAGE/build/web  (upload this folder, or $STAGE/build/web.zip, to GitHub Pages / itch.io)"
fi
