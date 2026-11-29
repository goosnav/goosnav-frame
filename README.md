# Goosnav Frame

Create framed photo and video ads with a top caption and shop link. Launch with **Start Goosnav Frame.command** on macOS (or the matching Windows/Linux launcher).

New work uses a four-pixel, hard-edged text grid with Tahoma Bold on macOS and Windows and a bundled bold sans fallback. The Retro text switch restores smooth lettering.

Photos now default to PNG, with the full image centered between the title and link. Videos default to MP4. Under Layout and media placement, enable **Add image border** for a fixed color, or **Random primary colour** for red, green, blue, turquoise or orange chosen per ad. The width is adjustable. Adding a border is off by default. With it enabled, **Skip existing colored frames** detects continuous colored rectangles even with white padding outside them. This is a heuristic, not a guarantee: switch it off to force a border. Videos are checked once at the trim start. The preview and single export keep the same selected color, and each batch item gets an independent choice that stays constant across video frames; full-frame overlay, crop, scale and offsets remain available. Captions wrap at word boundaries and shrink when needed. Load **Reference ad** under Presets for the supplied example's pixelated type and gray text shadow.

## Export products, photos and videos

Choose **Single** or **Batch**. Open **Goosnav products** to preview a floating product. In Batch, click individual tiles or **Select all products**. You can also choose files or a folder. A folder includes its immediate images and videos.

**Posts** defaults to one per source. Choose **Choose a unique count** and enter a quantity to sample fewer sources or cycle through them with different captions. Frame treats a distinct visual and visible caption as one combination. Duplicate image content and equivalent caption lines collapse in the count. Frame checks the available combinations before starting and compares rendered visuals before saving. If you choose one product and a fixed caption, the available count is one. Each run is independent.

Choose **Same title** or **Random phrasebook line**. The bundled phrasebook is the default. Under **Caption files**, add one or more UTF-8 text files, or paste their paths on the host computer. Frame pools nonblank lines from all selected files and accepts up to 400 characters per line.

Under **Output**, choose automatic, PNG photo, or MP4 video. **Video seconds** sets the duration for every MP4, including videos made from photos. Zero uses the source or existing trim settings. Short motion clips repeat. **Soundtrack** offers original audio, silence, a specific library song or uploaded audio file, and a random library song per video. A replacement song starts at its first audible passage. Longer songs end with the video and shorter songs finish in silence. Choosing PNG always produces a photo.

Click **Export** at the bottom. Each batch saves automatically to a new **goosnav_frame_YYYY-MM-DD_HH-MM-SS** folder. **Save to** selects its parent. Folder batches default to the input folder. Product and upload batches default to the app's exports folder.

## Command line

Run `./frame` with no arguments to give every supported image in the current folder a random Goosnav caption and save the results in a timestamped subfolder. You can invoke the launcher by absolute path, via a symlink, or from your PATH. Use `--music-start SECONDS` and `--music-fade SECONDS` to pick a passage and soften its ending. Direct arguments such as `frame photo.jpg --caption "I made this."` also work. The explicit `frame batch` command retains the bundled product workflow.

Video sources sit 2.5% of the canvas height lower by default (about 34 px on 4:5). The Layout control or `--video-drop 0` restores the previous position. Stacked layouts reserve clearance for text. Title has separate switches for a gentle bounce, stepped vertical columns and animated headline pixels. At the default XP size a moving column shifts by one four-pixel step. Most columns hold still. With `--aura`, full-size pieces break off the stroke edges in the text colour and travel radially in eight directions. Opposite edges release in staggered pairs, including on short captions. Select a monitor palette with `--aura-color ega`, `phosphor` or `amber`. **Glow spread** switches between the tight coloured contour (the default for saved colour presets) and the original broad pixel highlight. The CLI accepts `--aura-spread tight|wide`. For a passing reflection inside the letterforms, turn on **Sweep a subtle shine across letters** or use `--shine`. Shine works alone or alongside the pixel and column effects. Use `--no-shine` to disable it in a preset. The `--particles` alias still works. In Subtitle above link, choose custom text or a bundled ad-script line from Goosnav Brain. The subtitle uses Times New Roman when installed and bundled Times-compatible TeX Gyre Termes elsewhere. An automatically selected subtitle stays consistent between preview and export for the same source and title.

```sh
./frame product.mp4 --caption "I made this." --subtitle "Goosnav Brick" --bounce --duration 16 --audio "chictapi - Computer Shop"
./frame ./photos --auto-subtitle --seed 42
```

Run from the repository root with uv installed. On macOS and Linux use `./frame`. On Windows use `uv run --project app app/frame.py` followed by the same arguments.

```sh
./frame list
./frame list music
./frame batch
./frame batch --count 100 --format video --duration 5 --audio random --output ./ads
./frame batch --asset book-two --asset zine-10 --format photo --count 12
./frame batch ./photos --format video --duration 12 --audio ./song.wav --captions phrases.txt --captions headlines.txt
./frame batch hero.png --caption "ALL OF THIS CAN BE YOURS" --format photo
```

With no inputs, `frame batch` makes one six-second video per bundled product with a random caption and soundtrack. Positional inputs can mix files and folders with repeated `--asset` options. Use `--audio off` for silent videos, `--audio source` for the original sound, or pass a song ID from `frame list music`. Use `--seed` to repeat the selections, `--preset` for a GUI preset or `--settings` for a full settings JSON file. The CLI prints the destination and exits with an error if any ads failed.

Names use a filesystem-safe caption followed by the local date and timestamp, including microseconds, e.g. `ALL-OF-THIS-CAN-BE-YOURS_20261102-143052-123456.png`. Punctuation becomes hyphens and the caption portion is limited to 80 characters. Source files remain intact. Each batch also saves a JSON report containing original captions, source/output paths and errors. Failed files do not stop the remaining files. Cancel stops queued work and the current video render; an image already rendering may finish.

Single-file exports appear under **Export** with **View** and **Download** links. Batch results show their saved paths. Refreshing the browser reconnects to its last batch while the server is still running; restarting the server does not resume interrupted work.

Existing browser settings receive the centered layout and automatic output defaults once; saved presets remain available. Pasted filesystem paths are available on the host. Other devices can upload media, captions and songs.

## Development checks

```sh
uv run --project app --group dev pytest app/tests/test_core.py -q
node --check app/static/app.js
```

## Retro media looks

Choose **Single** for one file or **Batch** for several files. **Media look** applies to the preview and final export, including every batch item. Choose Early 3D dither, 1996 web GIF, CRT scanlines, four-tone handheld, photocopied zine, clean pixels, or poster color. Adjust pixel size and effect strength; Original leaves the media untouched. Output stays at the selected canvas resolution. Text and borders are processed separately.

## Updated launcher

The header shows version 0.3.0. Start scripts now reuse only a server running the same source build. If another version occupies port 8787, the updated copy opens on a free port and prints its address; existing renders are not terminated. Subsequent launches reuse the updated copy. macOS scripts find uv in Homebrew and user install locations even with Finder's limited PATH, and keep startup errors visible. These changes were exercised on macOS; Windows/Linux native binaries were not rebuilt or certified by this update. Folder chooser dialogs are available on macOS; other systems can paste paths.

## Batch uploads

The **Single** and **Batch** tabs are always visible. In Batch, use **Choose files** to select multiple images/videos, or **Choose folder…** to process a folder directly on the host. Remote browsers also have an **Upload folder** picker. Click a queued filename to preview it; × removes it from the queue. **Export batch** at the bottom automatically saves every file in a timestamped subfolder of the chosen Save to directory. With Save to left blank, uploaded batches use the application's exports directory. No download step is required. The queue survives a page refresh.

On the host, **Choose folder…** is the primary folder action; **Folder path** also accepts pasted paths. Remote connections can upload batches and phrasebooks and select the bundled products and music.

## Settings between sessions

Settings save automatically into the application config file, including the title/link, media look, border options, layout, caption source, workflow mode and output folder. They restore after quitting and relaunching, even on a new server port or in a fresh browser. Existing browser-stored settings migrate on first opening the updated app at the same address. Changes are shared by connected browser sessions. Browser storage also retains a local copy.

Export folder names begin `goosnav_frame_` followed by local date/time (including microseconds to keep quick successive exports distinct). Filenames inside keep their caption and timestamp. The result panel shows the actual saved path; Open folder is optional. Previously saved files remain on disk after restart; interrupted renders do not resume automatically.
