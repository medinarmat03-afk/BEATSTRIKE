# BEATSTRIKE
hawak mo ang beat

## Run on desktop

```bash
python -m pip install -r requirements.txt
python main.py
```

`main.py` starts the full game (`fp.py` + `bp.py`). The small four-lane demo
that used to be `main.py` is now `prototype.py`.

Tests: `python -m unittest test_game`

## Play in the browser

The browser version is the same Python game compiled to WebAssembly with
[pygbag](https://pypi.org/project/pygbag/). It needs internet access to
download pygbag's runtime, so run it on your own machine:

```bash
./build_web.sh --serve   # build and serve at http://localhost:8000
./build_web.sh           # build only -> web_stage/build/web (and web.zip)
```

On Windows PowerShell use `.\build_web.ps1 -Serve` instead (if scripts are
blocked: `powershell -ExecutionPolicy Bypass -File .\build_web.ps1 -Serve`).

Upload `web_stage/build/web` to GitHub Pages, or `web_stage/build/web.zip` to
itch.io (HTML5 project).

Notes for the browser build:

- Progress is saved in the browser (localStorage) instead of a file.
- **Songs come from your own device.** The web page can't scan your disk, so
  on any song list (story "assign music" with `A`, Music Library, Training,
  Chart Creator) press **`U`** to open your browser's file chooser, pick an
  `.mp3`, `.ogg`, `.wav` or `.flac`, and the game copies it in and uses it.
  Added songs live in the browser's temporary storage, so they are gone when
  the page is reloaded. If a file won't play, convert it to `.ogg`.
- Levels with no song still play, using a built-in timer.
- Chart import (`I` in the chart library) is desktop-only.
- Nothing from `assets/music/` is bundled: those are commercial recordings,
  which shouldn't be published on a website. To ship music you have the rights
  to, put `.ogg` files in `web_music/` before building (`.mp3`/`.wav` are
  converted automatically if `ffmpeg` is installed).
- Browsers only start audio after a click; pygbag's start screen handles that.
