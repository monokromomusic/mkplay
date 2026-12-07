## Notes

MKPLAY is an original app by [Monokromo](https://github.com/monokromomusic/mkplay): a one-deck DJ player for handhelds.
Packaged for PortMaster by Monokromo. pygame 2.6.1 is the build from the angrydd port by Cebion
(linked against the system SDL2 by SONAME); numpy, miniaudio and cffi come from their official wheels.

Put your music (MP3, FLAC, WAV or OGG) in `ports/mkplay/music`. On KNULLI it uses `/userdata/music`.
The first launch asks you to press A once to confirm the button layout.

## Controls

| Button | Action |
|--|--|
| START | Play / pause (while holding CUE: keeps playing, like a CDJ) |
| A | CUE |
| B | Loop on/off |
| X | Reverse |
| Y | Back to the first beat (hold while playing) |
| D-Pad ← ↑ → ↓ | Hotcues 1-4 (SELECT + arrow deletes) |
| Left stick ↔ / ↕ | Search / waveform zoom |
| Right stick ↕ / ↔ | Pitch / pitch bend |
| R3 | Pitch to 0 |
| L1 / R1 | Loop ÷2 / ×2 (SELECT + L1/R1: beat jump) |
| L2 | Tap BPM (hold: automatic BPM) |
| R2 | Key lock |
| SELECT (tap) | Next screen: Deck, Music, Settings, About |
| SELECT + START | Quit |

On devices without analog sticks MKPLAY switches to the button layout (D-Pad = pitch and bend, SELECT + A B X Y = hotcues).
