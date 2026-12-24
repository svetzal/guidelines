---
name: make-music
description: >
  Make original songs and instrumentals on this Mac with the ACE Music V1 Flash model, from
  a description and optional lyrics, using local MLX models (no app or online service). Use
  when the user asks to make, write, compose or generate a song, jingle, theme, backing
  track or instrumental, to try another take or seed of one, to change its tempo, key,
  length or lyrics, or to keep the start of a take and redo the rest. Also use it to arrange
  an existing tune, such as a carol or folk song, from a score, or to make a cover of a
  recording in a new style. Not for editing or mixing existing recordings, or for speech.
license: MIT
compatibility: Requires macOS on Apple Silicon, uv, and 10.9 GB of disk for the models (2.8 GB more for covers)
metadata:
  version: "1.2.0"
  author: Stacey Vetzal
---

# Make music

One script, `scripts/song.py`, loads the models, renders the takes and exits. No service stays running. It needs a Mac with Apple Silicon and `uv`. Tested on an M4 Max with 128 GB of memory; smaller Macs are untested. It does not use the ACE Music desktop app.

```bash
SONG=~/.claude/skills/make-music/scripts/song.py   # or the folder this skill is installed in
$SONG new "Winter Lights"                  # creates the folder, song.toml and lyrics.txt
$SONG check "Winter Lights"                # validates inputs, renders nothing
$SONG render "Winter Lights" --takes 3     # three takes with random seeds
$SONG retake "Winter Lights" 2 --at 45     # keep 45 s of take 2, write the rest again
$SONG cover "Winter Lights" song.mp3       # writes the recording's melody and chords to song.abc
$SONG list "Winter Lights"
```

Songs are in `~/Music/ACE Music/<title>/`. Add `--json` for a result to read, `--seeds 42 43` to choose seeds, and `--format mp3` (or `wav`, `m4a`) in place of FLAC.

## Models

The first run that needs them downloads the model files (10.9 GB) from Hugging Face to `~/.local/share/make-music/models/ace-music-v1-flash`. No account is needed. **Tell the user the size before that run**, and run it in the background: at 10 MB/s, 10 GB takes about 17 minutes. `check` never downloads. It says how much is missing.

- The files come from one fixed version, so results do not change when the makers update a model.
- A stopped download continues with the next run. Files that were finished are kept, and an unfinished one starts again.
- After that, nothing uses the network or leaves the Mac.
- To keep the files elsewhere, create a folder and pass it with `--models` on every command. A folder that does not exist, or that holds only other files, is refused, so a typing error cannot start a download.
- To keep the files on an external drive, move the `models` folder of `~/.local/share/make-music` there and put a link to it in its place. While the drive is not attached, every command stops, says so and downloads nothing. Ask the user to attach it. Do not remove the link or pass another folder to get round it: that would download everything again.
- To free the space, delete the folder. It holds nothing of the user's.
- ACE Music's own tools keep the same files in `~/.local/share/acemusic/models`. To use that copy, pass it with `--models`, or move it if those tools are gone.

## Workflow

1. Agree what the song is for, its style and its rough length. Ask only for what the request leaves open.
2. Run `new`, then fill in `song.toml` and `lyrics.txt`. Show the user new lyrics before a long render.
3. Run `check` and act on its notes.
4. Render two or three takes. Each seed gives a different song from the same inputs. Run it in the background: a take has taken one to two times its own length to make, plus about 10 seconds to load the models. New endings add to that, and on a busy Mac a 40-second take has needed 7 minutes.
5. Give the user a link to each file and let them choose. You cannot hear the takes. Report length, tempo, key and seed, say if `ending` is `rewritten` or `abrupt`, and never describe how a take sounds.
6. Follow the feedback:
   - Nearly right: more seeds.
   - Starts well, goes wrong later: `retake` from just before the problem.
   - Wrong tempo, key or metre: set the value in `song.toml`. Words in the description are only hints.
   - Wrong style or voice: rewrite the description.

For an existing tune, first follow "Existing tunes and covers" below.

Render one command at a time. Two at once compete for the GPU.

## song.toml

| Setting | Meaning |
| --- | --- |
| `description` | Required. What a listener would hear |
| `duration` | Target seconds, up to 600. The song may end a little early, or run up to 30 seconds over to reach its ending. Leave it out unless the length matters: the model then fits the length to the lyrics |
| `bpm`, `key`, `beats_per_bar` | Fix the tempo, key (`"A minor"`, `"Bb major"`) and metre |
| `language` | Code of the sung language, such as `"en"` |
| `score` | `true` writes melody and chords first and saves them as `.abc`. A file name, such as `"tune.abc"`, makes the song follow that score |
| `seeds` | One take for each. `--takes` and `--seeds` override it |

## Writing the inputs

Description, in rough order of effect: specific genre, voice (gender, register, manner), the instruments that carry the song, mood and how it changes, production. One or two concrete sentences are enough. Describe the sound; do not name an artist. Avoid contradictions such as "slow, high-energy".

Lyrics are sung as written, one phrase to a line, under section tags:

```text
[Verse 1 - Soft Female Vocal, Piano Only]
Snow on the harbour, lights in the pines

[Chorus - Full Band, Stacked Harmonies]
Carry me home when the evening is slow

[Guitar Solo - Twangy Telecaster]
```

- A note after the dash shapes that section. A tag with no lines is an instrumental passage.
- Write a repeated chorus out each time. Put backing vocals in parentheses.
- Describe an ending the music can finish on, such as `[Outro - Final Chord Rings Out]`. "Hard stop" and "abrupt ending" sound like a mistake.
- For an instrumental, say "instrumental" in the description and leave `lyrics.txt` empty or use tags only.
- Description and lyrics together can be up to 4,075 characters. A three-minute song usually has two verses, two or three choruses and a bridge.

`references/prompting.md` is the model maker's full guide. Read it before writing the first song of a session, and for unusual styles, other languages or structured instrumentals. Its command-line and web page columns do not apply here: tempo, key, metre, length, score and seed are set in `song.toml`. Sampling settings, which it also describes, are not available in `song.py`.

## Existing tunes and covers

The model can perform a tune it is given. The score fixes the melody, chords, tempo, key and metre. The description sets everything else, so describe only the new style, voice and instruments.

**From a score** (best when the tune is known or published):

1. Get the notes from a published score. Do not write a tune from memory: the well-known part comes out right and the rest does not.
2. Write it as ABC in the song's folder, in the layout below, with repeats written out.
3. In `song.toml`, set `score = "tune.abc"` and `duration` to the score's length: bars x beats per bar x 60 / tempo. Leave out `bpm`, `key` and `beats_per_bar`. If given, they replace the score's own values in the plan.

**From a recording**: `cover TITLE recording` writes `<recording>.abc` in the song's folder and prints the two lines for `song.toml`. **Read the score before rendering**, because its mistakes go into the song. In a test on a plain three-minute recording, the first 34 bars were exact, then the bar lines slipped and most later bars were wrong. Look for a bar pattern that shifts, and correct it or write the rest from a published score. Put the words in `lyrics.txt` if it is to be sung.

The layout the model was trained on. Chords go on the vocal voice, and an instrumental has rests there:

```text
X:1
T:
M:3/4
L:1/16
Q:1/4=100
V: Vocal clef=treble name="Vocal Melody" snm="Vocal"
V: Ins clef=treble name="Ins Melody" snm="Inst."
K:Gm
% verse
V: Vocal
"Gm"z12|"Gm7/F"z12|"Eb"z12|"Gm7/D"z12|
V: Ins
B4A2B2G4|B4A2B2G4|B4A2B2G4|B4A2B2G4|
```

Every line of notes must end with a bar line. The model may still leave the score: of three takes of one 92-bar instrumental, one kept almost every note until it made up its own last 20 seconds, and two also skipped bars. To test a take, cut it into pieces of about 40 seconds, run `cover` on each in another song folder, and compare the scores. Short pieces avoid the slipping bar lines.

`cover` downloads SheetSage2 once (2.8 GB) to `~/.local/share/make-music/models/sheetsage2`. **Tell the user the size first.** Its `--models` option names another folder for it.

**Rights.** Check who owns the tune, the words and the arrangement. An old tune can have newer words: the melody of "Carol of the Bells" (Leontovych, 1916) is far older than its English words (1936). A cover of a protected song needs the owner's permission before it is published. SheetSage2's weights are licensed for non-commercial use only (CC BY-NC 4.0), so do not use `cover` for paid or client work. Following a score you wrote does not use it.

## What is saved

- `take-NN-seedS.flac` is the audio (48 kHz stereo). Takes are numbered and never overwritten.
- `take-NN-seedS.json` holds the inputs, seed and plan that made it, even after `song.toml` changes.
- `.work/` holds what `retake` needs, about 23 MB for each minute of audio. Once the user has chosen a final take, offer to delete it. The takes stay playable but can no longer be continued.

### Endings

The model stops dead at its length limit, even mid-phrase, and can also end a song at full volume. `song.py` never fades a song out. It checks whether the sound dies away, and if not, it goes back 8 to 12 seconds and lets the model write a new ending, up to four times. The song can become shorter, or up to 30 seconds longer. The take's `ending` says what happened:

- `natural`: the song ended well the first time.
- `rewritten`: the music from `ending_from` seconds is a new ending that dies away.
- `abrupt`: no try ended well. Tell the user, then render another seed.

The check measures loudness only. It cannot tell if an ending is musically good, or if a final word was lost.

## Using the songs

The [model licence](https://huggingface.co/ACE-Music/ACE-Music-V1-Flash/blob/main/LICENSE) allows commercial use below US$500,000 in annual revenue, and finished songs can go to clients. Offering music generation as a service needs a separate licence, and the output may not train other AI models. Read the licence before a new kind of use.

## When something fails

- `The download ... did not finish`: check the network and run the same command again.
- `The take did not finish`: read the logs it names.
- The first run after `uv cache clean` downloads about 200 MB of Python packages. Rendering itself needs no network.
- `The recording could not be transcribed`: the reason follows. Formats other than WAV, FLAC, MP3 and Ogg need FFmpeg.
- `transcribe.py` is the script `cover` runs. It uses newer PyTorch and Transformers than SheetSage2 asks for. On 2026-12-23 both sets of versions gave the same score. To upgrade, run `uv lock --script transcribe.py --upgrade` and transcribe a known recording.
- `song.py` pins ACE Music 0.3.4 in its header and `song.py.lock`. To upgrade, change the tag, run `uv lock --script song.py`, run the tests with the command at the top of `test_song.py`, then render a short vocal take and a retake.
- Known advisory on 2026-12-23: Pillow 13.0.0 (CVE-2026-137940, no fixed version listed). Check it when upgrading.
