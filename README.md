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
- No file pickers: the chart import and "pick a song from disk" features are
  desktop-only.
- **Music is not bundled.** `assets/music/` contains commercial recordings,
  which should not be published. Levels without music run on a built-in timer
  and still play. To ship music you have the rights to, put the files in
  `web_music/` (`.ogg`, or `.mp3`/`.wav` if `ffmpeg` is installed) before
  building.
- Browsers only start audio after a click; pygbag's start screen handles that.
