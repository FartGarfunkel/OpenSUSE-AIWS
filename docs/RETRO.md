# AIWS Retro

AIWS Retro is a second desktop next to openSUSE Plasma: an 80s/90s phosphor
workstation. It is built on KDE Plasma, so every app, setting and update works the same,
but it has its own bar, launcher, window frames, login, lock and boot screens, and it
makes everything you run match it. Your openSUSE Plasma desktop keeps its own look; the
two never mix.

Switch in the Control Center (**AIWS Retro → Your desktop**), from the launcher
(**PLASMA**), at the login screen (**F1**), or with `aiws retro on|off`. Switching logs
out and straight back in, because both desktops are KDE Plasma. Hyprland runs next to
either one.

## What it looks like

- **Bar**: `☰ APPS`, the four desktops (2 × 2), your pinned apps and open windows as text
  buttons, the tray, `AIWS` and `AI` (AI Performance), memory, status and the clock.
  The era's colour stripe runs along its top. The bar is always drawn in pure phosphor,
  so every tray icon matches, even one an app sends as a picture.
- **Launcher** (`☰ APPS` or the Meta key): sections on the left, apps on the right; type
  to search, arrows to move, Enter to start. Right-click an app for its own actions
  (New Window…), favourites, **Add to Desktop**, **Pin to bar**, **Edit Application…**
  and **Uninstall or Manage…**.
- **The desk** (desktop 1): Desktop Shell, STRATA, AIWS CORE and the CPU / GPU / MEM
  monitors as titled panes. They are part of the desktop, so they have no `_ □ X`;
  they close by themselves when you log out.
- **Window frames**: square, one-pixel phosphor outlines, the IBM VGA font for titles.
- **Login** (WELCOME BACK!), **lock** (SYSTEM LOCKED) and **boot** screens in the same
  style, with the UNIX PC's soft keys F1–F8 on the login screen.
- **The Control Center** wears the desktop's own look: dark phosphor panels, VGA
  headings with the stripe, a phosphor glow.

## Every app and every icon matches

- **Apps**: each app's interface is drawn in the phosphor by the CRT effect, whatever the
  app is made with (Qt, GTK, Electron, Steam, Flatpak, custom-drawn like Zed), including
  anything you install later, with its own logos and icons. The pictures in it (photos,
  websites' images, YouTube, a game's cover art, the photo you edit) go through the same
  phosphor tube: their whites and greys phosphor, their colours as much of their own as
  they have (*Colours on screen*). Only AIWS's own windows, the
  terminals (already in the phosphor palette) and games keep colour (see *Colours on
  screen*), and so does anything fullscreen, like a film or a game. Add an app for photo
  or video work in **Customise → Keep colours for**.
- **Themed where possible**: KDE apps take the AIWS Retro colour scheme and Kvantum
  style, GTK apps a matching style, Kate, VS Code and Zed a phosphor theme, terminals and
  btop the phosphor palette.
- **White pages and light apps** turn dark like e-paper: a light background becomes the
  dark screen and its dark text phosphor, pictures untouched. Only apps that are light on
  the whole: a white card in a dark app (Discord's login QR code) stays light, so a phone
  can still scan it.
- **One phosphor tube for every pixel** (below): the same curve everywhere, like a real
  phosphor screen - whites and greys (backgrounds, interfaces, the whites of pictures and
  videos) are the soft phosphor, a colour keeps as much of its own colour as it has, in
  proportion. Nothing is decided per pixel or per area (no "is this a grey or a colour",
  no picture finder), so compression noise, a face's shadow side or a beige ceiling can
  never break into patches, and a fullscreen video looks like the same video in a window.
  Games, and players and viewers that say they show a photo or a video (Wayland
  content-type), are pictures as a whole: their whites and greys paper-soft.
- **Dark backgrounds look like the Control Center's**: every window's dark background,
  whatever grey the app paints (a web page, Google Messages, Discord), is drawn in the
  Control Center's smoky phosphor tint, and with see-through windows on, the frosted
  desktop shows through every app the same way; text and lines stay phosphor.
- **Picture viewers and editors** (Gwenview, Loupe, digiKam, GIMP, Krita, Inkscape, Blender...)
  are drawn like any app, but never judged by their window as a whole: their window is
  mostly the picture, so a bright photo used to turn the whole viewer dark (e-paper) and
  each photo moved its interface's tone. Their list: `retro.viewer_apps` in AIWS's settings.
- **Every app's pictures** get the paper colour, the software stores' and Steam's too (game
  art, profile pictures, screenshots), and the Steam client is see-through like any app
  (its games stay solid). An app you add under *Customise → Always in phosphor* is drawn
  entirely in the phosphor, pictures included (none by default).
- **Icons**: every app's icon is redrawn as a phosphor line icon in the AIWS-Retro icon
  theme. Well-known apps (Steam, Firefox and the other browsers, Discord, Spotify, VLC,
  OBS, Blender, Krita, GIMP, Inkscape, Audacity, LibreOffice, Thunderbird, VS Code, Zed,
  Claude, Telegram, game launchers…) are drawn by hand; any other app's own icon is
  redrawn as clean outlines (its shape, or a tile's frame and the symbol in it). Apps whose
  tray icon is a picture (Electron, Tauri…) get a tray entry with their drawn icon
  instead, with their menu and clicks (`aiws-retro-tray.service`). Apps installed later
  get theirs a minute after the installs settle
  (`aiws-retro-icons.path` watches the app folders); `aiws retro icons` redraws by hand.

## Browsers

Every browser gets **uBlock Origin** (uBlock Origin Lite on Chromium-based browsers),
**Adblock Plus** and **Dark Reader**, on both desktops: Firefox, Zen, Vivaldi, Chromium,
Chrome, Brave and Edge, as packages or Flatpaks (`system/browser-policies`). They install
themselves at the browser's next start online, and you can switch each one off.

Inside AIWS Retro a web page is content: Dark Reader keeps the page dark, the effect turns
its text phosphor, and every image, logo and video on it keeps the colours of *Colours on
screen*. Browsers are listed in **Customise → Web pages**.

## Screensaver

After a few minutes without input (3 by default; **Customise → Screensaver**, 0 for off)
phosphor characters rain down over the desktop, like cmatrix. Films, games and videos in
a browser hold it off; any key or a mouse move ends it. The lock screen still comes at its
own time. `aiws retro screensaver` runs the rain in any terminal.

## Colours on screen

Control Center → **AIWS Retro → Colours on screen**, or `aiws retro colors MODE`:

| Mode | What you see |
|---|---|
| `blend` (default) | The phosphor and paper colour blended: greys and whites take the phosphor, real colours (coloured text in terminals and AI replies, links, photos) keep their hue, softly. **Colour strength** (`aiws retro color-strength 0..100`) moves it from all phosphor to the paper colour. |
| `phosphor` | Everything in your one phosphor colour, like a real terminal. |
| `muted` | Paper colour, like an e-paper or NXTPAPER screen: matte, soft colours, warm paper whites, soft ink blacks, a little less blue. |
| `full` | Pictures and videos as they are (photo and video work). |

These apply on the fly to pictures, websites, videos and games, through the CRT effect.

## The colour model (how it was chosen)

Measured references, not guesses:

- **Colour e-paper** (E Ink Kaleido 3): about 30 % of sRGB, "watercolour" colour, a grey
  paper white (about 22 % reflectance), soft contrast.
- **TCL NXTPAPER**: hue-accurate colour (ΔE < 1), a matte surface that scatters light (softer
  contrast and glare), less harmful blue light *without* a yellow cast, lower peak brightness.

The CRT applies one model in **Oklab** (perceptual lightness, chroma and hue), the same
for every pixel:

| Part | What it does |
|---|---|
| How much colour | In proportion to perceptual chroma, all of it from 0.12 (a strong red, a blue sky); a grey or a white keeps none (it is the phosphor), a faint colour a little; every hue alike (colours near the phosphor's own hue once counted as phosphor: with an amber phosphor that turned skin, wood and every warm colour flat amber). Never a threshold: an earlier switch ("grey or colour?", then "inside a picture?") turned compression noise and soft shading into green patches on faces and photos |
| Greys and whites | The phosphor, everywhere - pages, photos, video (only in picture windows - games, players, viewers - a tint) |
| Colours | Keep their hue exactly; chroma scaled like paper (about half at the default) |
| The phosphor | Softened like paper too: sage, never neon (a matte reflective screen softens everything alike) - the taskbar included |
| Lightness | Like a reflective screen: soft ink blacks, a paper white below full (no OLED glare) |
| Backgrounds | Each app window's background (the darkest quarter of it) is shifted to the see-through tone of AIWS's own windows, whatever grey the app paints |
| Blue | Deep blue trimmed a little, no yellow cast |

`Colour strength` moves between all phosphor and full paper colour; `muted` is paper only,
`full` leaves colours as they are. The same model, in Python, renders previews from raw
screen captures before a change goes live.

Pictures can't be told apart from an interface by the compositor reliably (browsers draw
video into the page; their video-overlay surfaces are off by default on Linux), so no colour
depends on finding them: every pixel goes through the same curve, every window is treated
as a whole (its background, whether it is light). Apps that declare their content are
trusted. Tuning: `kwinrc [Effect-aiws_retro] DebugMask=7` shows exactly what the tube is
given; `preview/paper_model.py` renders the model from such a capture and
`preview/picture_mask.py` the picture finder (the debug view, DebugMask=1).

Checking a change: `packaging/kwin-aiws-retro/preview/paper_model.py` renders the model from
a raw capture; `preview/retro_audit.py` measures the live screen - every window's
background against the see-through tone (dE under ~3 looks the same, above ~6 reads as a
solid panel).

## Options

Everything applies at once, on the running desktop: the sliders follow while they move
(only the CRT re-reads its numbers - no KWin-wide reload, no wallpaper redraw, no shader
recompile), the bar moves and resizes in place.

| Setting | Control Center | Command line |
|---|---|---|
| Phosphor colour (green, amber, white, any) | Phosphor colour | `aiws retro color green\|amber\|white\|#rrggbb` |
| Font (menus, windows, terminals, editors) | Phosphor colour | `aiws retro font NAME\|default` (no name: the installed ones) |
| Accents: highlight, selection, warning, error, links (each follows the phosphor until you pick one) | Phosphor colour | `aiws retro accent NAME #rrggbb\|auto` (no name: the current ones) |
| CRT strength (scan lines, glow, darker edges) | CRT | `aiws retro crt 0..100` |
| See-through windows (like Plasma's Glass) | See-through windows | `aiws retro glass on\|off` |
| Brightness, contrast (soft paper blacks .. deep blacks), gamma | Picture | `aiws retro brightness 30..200`, `contrast 0..100`, `gamma 40..250` |
| Bar position: bottom or top | Taskbar | `aiws retro bar position bottom\|top` |
| Bar size: small, normal, large | Taskbar | `aiws retro bar size small\|normal\|large` |
| Bar hiding: never, auto-hide, dodge windows | Taskbar | `aiws retro bar hide never\|auto\|dodge` |
| Bar colours: phosphor only, or like the screen (tray icons keep some colour) | Taskbar | `aiws retro bar colours phosphor\|paper` |
| Bar: colour stripe (a bar at the bottom) | Taskbar | `aiws retro bar-stripe on\|off` |
| Bar: desktops 2 × 2 or one row | Taskbar | `aiws retro pager grid\|row` |
| ☰ APPS launcher: app icons | Taskbar | `aiws retro launcher-icons on\|off` |
| Every app in the phosphor | Customise | `aiws retro every-app on\|off` |
| Keep colours for | Customise | `aiws retro color-apps firefox*,mpv,…` |
| Always in phosphor, pictures too (none by default) | Customise | `aiws retro phosphor-apps APP,APP` (empty: none) |

`aiws retro` shows the current state.

## How it works (for contributors)

- **Session**: `aiws-retro.desktop` → `startaiws-retro` → `startplasma-wayland` with the
  shell package `org.opensuse.aiws.retro` (bar layout, lock screen).
- **Look swap**: `aiws retro env retro|plasma` runs before KWin at every login
  (`/etc/xdg/plasma-workspace/env/aiws-desktop.sh`). It records Plasma's values of every
  key AIWS Retro changes and puts them back exactly; what you change inside Retro stays
  with Retro.
- **Artwork** (`src/aiws/retro_art.py`): colour scheme, Aurorae frames, Plasma style,
  Kvantum, GTK css, the icon theme, Plymouth, the wallpaper, all drawn from one tint.
- **The CRT effect** (`kwin6-effect-aiws-retro`, source `packaging/kwin-aiws-retro`):
  one full-screen pass (the zoom effect's offscreen pattern) with bloom, scan lines,
  vignette, the colour modes, and pure phosphor for the bar and app interfaces (worked out
  per frame from the stacking order, mapped like KWin's own blits). A picture mask at 1/8
  size marks where the pictures are: per 8 × 8 block, colour texture apart from the
  phosphor's own hue (r) and how much of it is page, flat colourless background (b; in a
  browser only a dark one). Shrink/grow passes drop icons and buttons; region passes let
  each picture fill its rows and columns up to the page (`morph.frag` mode 3), so a
  picture is drawn whole (the mask now only measures each window - its lightness and
  background, `winlight.frag` - no colour depends on it). Windows go to the shader one rect
  each in stacking order, topmost first, with their kind. It is rebuilt against each KWin
  update (`aiws-retro-effect`); a new build loads at the next login.
- **Tuning the effect** without logging out: build it under another plugin name
  (`cmake -DAIWS_RETRO_PLUGIN=aiws_retro_dev1`), install that .so next to the packaged one
  and swap them with `qdbus6 org.kde.KWin /Effects unloadEffect aiws_retro` /
  `loadEffect aiws_retro_dev1`. kwinrc `[Effect-aiws_retro]` `ShaderDir=<folder>` reads the
  shaders from that folder on every `reconfigureEffect`, and `DebugMask=1` shows the
  picture mask (red: picture, blue: page), `2` colour / lightness / e-paper, `4` each
  window's lightness and background, `5` each window's kind, `6` its rect index. Every
  build keeps its shaders under its own plugin name (`retro.qrc.in`): KWin keeps every
  loaded plugin, and Qt would otherwise give a new build an older one's shaders.
- **Icons** (`src/aiws/retro_icons.py`): offscreen Qt renders each app's own icon; the
  line drawing finds the outline and the colour edges, then traces them into smoothed
  strokes in the colour scheme's text colour.
- **Desk panes**: a KWin rule takes their buttons away; `aiws-desk-logout.service` sees
  KWin being asked to close every window at logout and closes the panes first, so
  logging out is never held up.

## Limits

- An app that draws everything itself still shows its own layout and fonts; the
  effect only changes its colours.
- Icons a third-party app's launcher gives as a file path (`Icon=/opt/…/icon.png`) are
  drawn for the launcher, but Plasma's desktop shows them as they are.
- After an update of the CRT effect, its new version is used from the next login.
