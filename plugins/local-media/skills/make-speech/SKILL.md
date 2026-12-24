---
name: make-speech
description: >
  Turn text into expressive speech on this Mac with Fish Audio Drama 3, using local MLX
  models (no online service, no cost per use). Use when the user asks for a voiceover,
  narration, read-aloud, audiobook passage, spoken line, character voice or a scene between
  several voices, to direct how a line is delivered, to retry a take, or to save, reuse or
  clone a voice with its owner's consent. Not for songs or music (make-music), transcribing
  recordings (transcribe), or editing existing audio.
license: MIT
compatibility: Requires macOS on Apple Silicon, uv, and 26.4 GB of disk for the models
metadata:
  version: "1.2.0"
  author: Stacey Vetzal
---

# Make speech

One script, `scripts/speech.py`, loads the models, speaks, checks the words and exits. No service stays running. It needs a Mac with Apple Silicon and `uv`. Tested on an M4 Max with 128 GB of memory; smaller Macs are untested. It uses two models: Fish Audio Drama 3 speaks, and Cohere Transcribe 2.0 listens to each passage to see that every word was said. It never sends anything anywhere.

```bash
SPEECH=~/.claude/skills/make-speech/scripts/speech.py   # or the folder this skill is installed in
$SPEECH say --text "[warm older woman, unhurried] Come in, the kettle is on." --takes 3 --name kettle
$SPEECH keep granny ~/Music/"Drama 3"/kettle-02-seed7.json       # save the voice of the take you like
$SPEECH say --text-file chapter.txt --voice granny
$SPEECH say --text-file scene.txt --cast Anna=granny Ben=sailor  # lines start "Anna:" or "Ben:"
$SPEECH add sam memo.m4a --consent "Sam Lee, own voice, by email"  # a real voice, with consent
$SPEECH voices
$SPEECH check --text-file chapter.txt --voice granny             # tests the inputs, speaks nothing
```

Recordings go to `~/Music/Drama 3/` as `name-NN-seedS.wav`, with the text, seed and words heard in a `.json` beside each. Nothing is overwritten. `--format m4a` makes a smaller file to send, `--folder` saves elsewhere, `--seeds 42 43` repeats or fixes seeds, `--json` gives a result to read.

## Models

The first run that needs them downloads the model files (26.4 GB) from Hugging Face to `~/.local/share/make-speech/models` and `~/.local/share/transcribe/models`. No account is needed. **Tell the user the size before that run**, and run it in the background: at 10 MB/s, 10 GB takes about 17 minutes. `check` never downloads. It says how much is missing.

- Drama 3 is 23.8 GB. Transcribe is 2.6 GB and is shared with the `transcribe` skill, in that skill's folder. Whichever skill runs first downloads it, and `make-speech` works without the other. Each is fetched only when a run needs it: `add` uses Transcribe alone.
- The files come from one fixed version, so results do not change when the makers update a model.
- A stopped download continues with the next run. Files that were finished are kept, and an unfinished one starts again.
- After that, nothing uses the network or leaves the Mac.
- To keep the files elsewhere, create a folder and pass it with `--models` on every command. A folder that does not exist, or that holds only other files, is refused, so a typing error cannot start a download.
- To keep the files on an external drive, move the `models` folder of `~/.local/share/make-speech` there and put a link to it in its place. While the drive is not attached, every command stops, says so and downloads nothing. Ask the user to attach it. Do not remove the link or pass another folder to get round it: that would download everything again.
- To free the space, delete the `make-speech` folder. It holds nothing of the user's. `transcribe` needs the other one.

## Workflow

1. Settle what it is for, who is speaking and the mood. Ask only for what the request leaves open.
2. Choose the voice. With no `--voice`, the model invents a new one for every take, shaped by the direction. Make three to five short takes, let the user choose, then `keep` that voice.
3. Put anything longer than a sentence or two in a text file. Run `check` and act on its notes.
4. Run in the background, one command at a time. This, `make-music` and `make-image` compete for the GPU.
5. Read the result. `doubtful_passages` lists the passages where words were still wrong or missing after three tries. Compare `text` with `heard` in the `.json`: a respelled name or number is harmless, a missing phrase is not. Try another seed or reword the line.
6. Give the user a link to each file and let them judge. You cannot hear it. Report length, voice, seed and any doubtful passage, and never describe how a take sounds.

## Voices

- A text of more than about 300 characters, or with blank lines, is spoken in several passages. It needs a saved voice for every speaker, or the voice would change between passages. The script refuses otherwise.
- `keep` saves the voice of a take made without `--voice`. The best takes for this are 10 to 30 seconds of clear speech in a neutral mood, because the saved voice carries the mood of its sample.
- `add` saves a voice from a recording of 4 to 60 seconds, one person, no music or noise. It writes down the words itself. Read them back against the recording, and give `--transcript` with the exact words if they are wrong.
- **Never add a real person's voice without their clear consent.** The licence ends at once if that rule is broken. Ask the user who agreed and record it in `--consent`. Someone being famous, a client or a colleague is not consent.
- Voices are folders in `~/Music/Drama 3/voices/`.

## Writing the text

Write directions in plain words. Any wording works, and specific beats general: "[low, tired but in control]", not "[serious]". **Read `references/directing.md` before a scene, a strongly acted line, or anything that needs a hard name said right.** It lists the emotions, sounds, pauses, tags and phonemes the model knows, and what to do when a direction fails.

| To direct | Write |
| --- | --- |
| A whole line | `[softly, a little sad] I kept your letters.` |
| A sound or pause at one point | `Well [sighs] fine, you win. [laughs]` also `[pause]`, `[gasps]`, `[clears throat]` |
| Some words only | `Promise me <whisper>you won't tell her</whisper>.` also `<soft>`, `<emphasis>`, `<stress>`, `<forceful>`, `<fast>`, `<slow>` |
| A change mid-line | `I got the promotion! [voice drops, uncertain] But it means moving.` |
| A phrase in another language | `She said <french>bonsoir</french> and left.` |

- A direction at the start of a paragraph shapes one passage only. For long directed speech, use short paragraphs and repeat the direction.
- A name said wrong: spell it as it sounds, or give its phonemes in place of the word: `I am an <|phoneme_start|>EH1 N JH AH0 N IH1 R<|phoneme_end|>.`
- Round brackets are read aloud. Blank lines make a longer pause.
- Write numbers, dates, symbols and abbreviations as they should be said: "March twenty-third", "about five dollars".
- In a scene, each turn starts on a new line with a name from `--cast`. Other text belongs to the last speaker named.
- Crying and heavy emotion are the least reliable. Make more takes.
- The word check understands ar, de, el, en, es, fr, it, ja, ko, nl, pl, pt, vi and zh. Set `--language` when it is not English. The model speaks many others, but then someone has to listen to every take.

## Time

Measured on an M4 Max with 128 GB and nothing else on the GPU: speech takes about half its own length to make, word check included. A 46-second narration in three passages took 23 seconds, a 13-second line 19 seconds on the very first run, and a 4-second line 2 to 3 seconds. Loading the models adds a few seconds to each command, so ask for several takes at once. A passage that fails its word check is spoken again, which adds its own time. Ctrl-C or `kill` stops a run cleanly and keeps the finished takes.

## Using the recordings

The [Fish Audio Community License](https://huggingface.co/mlx-community/fish-audio-drama-3-4bit/blob/main/LICENSE) allows commercial use by a company that, with its affiliates, has under US$500,000 in annual revenue. The user owns the recordings and can deliver them to clients of any size. Read the licence before commercial use.

- Imitating an identifiable person needs their consent. Deceiving people with a voice is barred.
- Letting other people generate speech with the model, as a service or a feature whose main purpose is speech, needs a separate licence. Installing the model for a client is allowed only if that client is also under the revenue limit.
- A product or service that uses the model shows "Built with Fish Audio" on its site, about page or documentation.
- Recordings may not be used to train other speech or foundation models.

Cohere Transcribe 2.0 is under Apache 2.0.

## When something fails

- `The download ... did not finish`: check the network and run the same command again.
- A line keeps failing its check: shorten it, move the direction, or spell the hard word as it sounds.
- The first run after `uv cache clean` downloads the Python packages again. Speaking needs no network.
- `speech.py` pins mlx-audio 0.6.13. To upgrade, change the version in its header, run `uv lock --script speech.py --upgrade`, run the tests with the command at the top of `test_speech.py`, then make one take, one long text and one scene.
