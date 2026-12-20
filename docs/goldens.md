# Goldens

A golden is a save state of a game with the pictures a correct core shows 10 and 40 frames after loading it. Esporga
plays the state on other cores, drivers and devices, times the frames and compares the pictures. The states are
chosen to cover as much of the PICA pipeline as the game uses in its first minutes.

Goldens are made from your own game dumps, kept in a folder you configure. Nothing here downloads games, and the
goldens of commercial games are copies of parts of those games: keep them with your dumps.

## Requirements

- The Esporga runner built for Linux, from the esporga-runner repo.
- A harness core built with `build/build_core.sh linux` (the default patch set has everything the pipeline uses).
- A Vulkan device. Pictures are compared only with pictures made on the same kind of device.
- Python 3 with numpy and Pillow; zstandard to read the title ID of compressed (Z3DS) dumps; rapidocr-onnxruntime
  for `play.py`.
- For games that need them, the system files Azahar uses (`sdmc`, `nand`, `sysdata`) in one folder, given as
  `--saves`. Every run starts from a copy of it.

## Making goldens

One game:

```
python3 goldens/game.py --runner esporga_runner --core out/linux/azahar_libretro.so \
    --roms ~/3ds --goldens ~/goldens "Some Game.cci"
```

Every game in the ROM folder that has no goldens yet, four at a time:

```
python3 goldens/batch.py --runner esporga_runner --core out/linux/azahar_libretro.so \
    --roms ~/3ds --goldens ~/goldens --jobs 4
```

The same values can come from `ESPORGA_RUNNER`, `ESPORGA_CORE`, `ESPORGA_ROMS`, `ESPORGA_GOLDENS`, `ESPORGA_SAVES`
and `ESPORGA_HINTS`. A game takes a few minutes to half an hour, mostly the exploration.

The steps, each also a script of its own:

1. `explore.py` plays the game from boot for 7200 frames. Up to frame 600 it presses A every 60 frames and START at
   390 and 510. From frame 600, every 300 frames is a hold: the core keeps the state, plays 3 input patterns from it
   up to the next hold (a confirm pattern and random ones), and then plays for real the pattern that reached the most
   pipeline configurations and features not seen before. A pattern that faults the emulated CPU is never chosen.
   A save state is written at every hold. When the core dies, the game starts again from the state of the last hold,
   without the pattern it died playing, up to three times. Each state is then loaded once more to take a picture 10
   frames in.
2. `select_states.py` judges each state by the features of the 40 frames after it, weighting rare features (geometry
   shaders, shadows, procedural textures, fog, stencil and others) above common ones, and chooses up to three
   states that together cover the most. States whose picture is flat or whose frames hardly draw are left out.
   Up to three alternates follow.
3. `golden.py` plays each chosen state: the game starts fresh, the frame script loads the state at frame 30, and
   pictures are taken at frames 40 and 70 (named 10 and 40). It plays at 1x twice, a third time when they differ,
   then at 2x and with MSAA x4. Pixels that differ between the 1x plays form a mask; a state is kept when they are
   at most 2% of the picture, otherwise the next alternate is tried.
4. `replay.py` plays the input of the exploration again from boot, with the same state round trip at every hold, and
   checks that each golden state it reaches shows the golden's pictures.
5. `manifest.py` writes `manifest.json` and `status.txt`.

The exploration can also score a pattern by how unlike the pictures seen so far its last picture is, when the
frontend answers the core's hold file (`AZAHAR_HOLD_FILE`). The runner does not, so with it the patterns are scored by
the pipeline alone.

## Key files

Some games need input the boot pattern does not give: a name to enter, a menu to get through. A key file
`<hints>/<slug>.keys` gives the input to play from boot; the exploration branches from the first hold after it.

```
# frame:input[*frames], held 8 frames by default
240:A
600:touch 160,120*6
700:stick down*30
900:START
explore on
frames 7200
```

Inputs: `A B X Y L R ZL ZR START SELECT UP DOWN LEFT RIGHT`, `touch <x>,<y>` on the 320x240 bottom screen, `stick
up|down|left|right`. `explore off` plays the keys only. `hint.py <key file>` shows what a file turns into.

## Playing on to gameplay

The exploration chooses states by what they draw, and many of them show a menu, a name to enter, a title screen or a
cutscene. `play.py` plays such states on until the game is in play:

```
python3 goldens/play.py --runner esporga_runner --core out/linux/azahar_libretro.so \
    --roms ~/3ds --goldens ~/goldens menus.txt ~/play-work
python3 goldens/keep_play.py --runner esporga_runner --core out/linux/azahar_libretro.so \
    --roms ~/3ds --goldens ~/goldens ~/play-work ~/goldens-play
```

`menus.txt` has a `<slug> <frame>` line for each golden state to play on from. Each step loads the state of the step
before at frame 30, plays up to 17 inputs for 300 frames each, all at once, and keeps the one that got furthest.
`screen.py` reads the text on the screens with OCR (rapidocr-onnxruntime): it finds keyboards, which get a letter and
OK, and the words that go on (New Game, Start, Continue, Yes, OK, and the same in Spanish, French, Italian and German), which
get a touch when they are on the bottom screen, and so do two other buttons of the bottom screen. When Yes would go back to a menu, or into StreetPass, SpotPass or notifications, No goes on. The other inputs
are A, START and A, START held (to skip a cutscene), the stick, a direction and A, and touches in the middle and the
corner of the bottom screen. An input scores for ending in play (frames that draw,
a picture that moves, no menu text), for a screen not seen before, and against ending on the screen it started from,
on a keyboard, on a menu or paused. A game is in play after two steps in a row end in play; the play state is the
state the last of them started from, played with the input of that step. A run stopped part way goes on from the
last step it kept.

The runs only explore, so they can use any Vulkan device: by default the CPU device (lavapipe), which runs one game per
two cores at once without the start-up cost a shared GPU has when many processes open it. `keep_play.py` takes the
pictures on the device of the goldens and writes the play goldens: the same layout as a golden directory, with
`pics/<frame>_x1a_<n>.png` and `x1b`, and a manifest whose states carry their `keys` and whose `chain` holds the input
from the golden state, step by step. `esporga submit` plays a state's keys on its own.

A state holds the host paths of the game's save archives. A core without the save path relocation of Azahar
(`file_sys: Open the saves of a state made by another install`) cannot open the saves of a state made in another
directory, and games that check their saves then stop: make play states with a core that has it.

## The golden directory

`<goldens>/<slug>/`, the slug being the title with anything but letters, digits, `.`, `-` and `_` turned into `_`:

| Path | Content |
|---|---|
| `manifest.json` | See below. |
| `status.txt` | One line: `ok`, `no usable state` or `not repeatable`, then counts. |
| `states/<frame>.state` | The golden save states. |
| `states/saves/` | `sdmc`, `nand` and `sysdata` as they were at the end of the exploration; a state is played with them. |
| `pics/<frame>_<play>_<n>.png` | Pictures 10 and 40 frames after loading, for the plays `x1a`, `x1b`, `x2`, `msaa4`. |
| `pics/<frame>_mask_<n>.png` | Pixels that differed between the 1x plays, when any did. |
| `sig_<frame>.log` | Pipeline features of the frames of the `x1a` play. |
| `sig.log` | Pipeline features of every frame of the exploration. |
| `explore/<frame>.png` | The picture of each exploration state. |
| `keys.txt`, `keys.txt.choices` | Input played, one `AZAHAR_KEYS` item a line; what each hold tried, with scores. |
| `selection.json` | The candidates, picks and alternates with their features. |
| `hint.keys` | The key file used, if any. |

A `sig.log` line is `sig frame=<n> draws=<n> cpu=<n> keys=<n> t=<feature;...> k=<configuration,...>`: draws in the
frame, draws with vertices processed on the CPU, distinct pipeline configurations, the features used and the hashes
of the configurations. `rewind frame=<n>` drops the frames from `<n>` on, after the explorer goes back to a hold.

## manifest.json

| Field | Content |
|---|---|
| `title` | Title, by default the ROM file name without its extension. |
| `rom` | ROM file path relative to the ROM folder. |
| `rom_sha256`, `rom_sha1`, `rom_size` | Of the ROM file. The Esporga server identifies the game by them. Its ROM folder holds your own dumps, and it sends a dump to the devices that need it. |
| `rom_title_id` | 16 hex digits, for CCI and CXI dumps. |
| `rom_usize` | Uncompressed size, for Z3DS-compressed dumps. |
| `core` | `sha`, `ref`, `date`, `patches_applied` from the core's `build.json`, and the core's `sha256`. |
| `explore` | `frames`, `every`, `probes`, `window` (frames judged after a state), `run` (summary line), `seconds`, `hint`, `method`, `features_covered`, `configs_covered`, `candidates` (each state with its score, draws, configurations, picture deviation and why it was left out). |
| `input` | `keys`, `choices`, `count`, `play` (how to play the keys again), `goldens_from_keys`, `crashes`. |
| `play` | How a golden is played. |
| `configs` | What `x1a`, `x1b`, `x2`, `msaa4` and `mask` mean. |
| `tried` | Every state tried: `frame`, `result` (`exact`, `masked`, `unstable`), `differing_pixels` at 10 and 40, `fraction`. |
| `states` | The goldens: `frame`, `state`, `state_sha256`, `result`, `masked_fraction`, `score`, `configs`, `features`, `sig`, `pictures` (SHA-256 by `<play>/<n>`), `keys` (items played before the state). |
| `status` | As in `status.txt`. |

## Checking the pipeline without a game dump

`tests/homebrew.sh <runner> <core> <work dir>` builds the particles example of devkitPro's public-domain 3ds-examples
(with `DEVKITPRO` set) and runs the whole pipeline on it for 1800 frames.
