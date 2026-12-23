# Directing Drama 3

Everything the model takes in its text to control how it speaks, and what this script can pass on. Collected from Fish Audio's pages on [Drama 3](https://docs.fish.audio/features/text-to-speech/drama-3), [emotions](https://docs.fish.audio/developer-guide/core-features/emotions), [English phonemes](https://docs.fish.audio/developer-guide/core-features/fine-grained-control/english) and [voice cloning](https://docs.fish.audio/developer-guide/best-practices/voice-cloning), and from the prompt formats in the [technical report](https://arxiv.org/abs/2610.18010).

## Directions in square brackets

A direction is free text, not a fixed list. Write it as a short note to an actor: emotion, intent, pace, or who the character is talking to. Put it right before the words it applies to.

```text
[barely holding it together, forcing a smile] I'm fine. Really. Go on without me.
[icy calm, as if you already accepted it] So this is goodbye.
[reading from a sheet] First item: the launch date.
```

- **Be specific.** "[low, gravelly, tired but in control]" gives the model more than "[serious]".
- **Change mid-line** by putting a new direction where the change happens: `I got the promotion! [voice drops, uncertain] But it means moving.`
- **Stack** up to three: `[sad][whispering] I miss you so much.` or `[clears throat][serious] Good morning.`
- **Set the strength** with an ordinary word: `[slightly sad]`, `[very excited]`, `[extremely angry]`.
- **One main emotion to a sentence.** Conflicting or crowded directions weaken each other.
- Keep it to one short phrase, with no brackets or line breaks inside.
- Directions may be in another language than the words.
- A direction does not carry over to the next passage. In long text, repeat it in each paragraph.

### Words to start from

| For | Try |
| --- | --- |
| Warm | happy, delighted, grateful, proud, moved, relaxed, hopeful, compassionate, amused, tender |
| Low | sad, disappointed, regretful, resigned, lonely, nostalgic, ashamed, heavy and deflated |
| Tense | nervous, worried, scared, panicked, voice breaking, stumbling over words |
| Hard | frustrated, angry, furious, contemptuous, icy calm, dangerously quiet |
| Cool | calm, confident, curious, sceptical, sarcastic, deadpan, bored, indifferent, determined |
| Volume and pace | whispering, soft tone, under the breath, shouting, screaming, in a hurry, slow and measured |
| Manner | storyteller, newsreader, sports commentator, to a child, to herself, reading aloud, on the phone |
| Voice, when none is saved | warm older woman, young man with a rasp, low and gravelly, bright and quick |

A scale to move along: satisfied, happy, delighted. Disappointed, sad, depressed. Frustrated, angry, furious. Nervous, scared, terrified.

## Sounds and pauses

Put these exactly where they happen:

| Kind | Tags |
| --- | --- |
| Breath | `[sighs]` `[gasps]` `[shaky breath]` `[panting]` `[yawning]` |
| Laughter and tears | `[laughs]` `[small laugh]` `[chuckling]` `[sobbing]` `[crying loudly]` |
| Throat and mouth | `[clears throat]` `[coughs]` `[groaning]` |
| Pauses | `[pause]` `[break]` `[long-break]` `[hesitates]` |
| Background | `[audience laughing]` `[background laughter]` `[crowd laughing]` |

Written sounds help a tag along: `[laughs] Ha ha!`, `[sighs] Ugh.` Filler words such as "um" and "uh" are spoken as written and slow a line down naturally. An ellipsis or a dash also makes a small pause.

## Tags around some words

A pair of tags changes only the words inside it: `<whisper>`, `<soft>`, `<emphasis>`, `<stress>`, `<forceful>`, `<fast>`, `<slow>`.

```text
I'm fine. Really. <whisper>Go on without me.</whisper>
It is going to <emphasis>blow</emphasis>.
```

Both tags must be in the same paragraph.

### Another language inside a line

Experimental, says the maker. Wrap only the words that change: `She said <french>une table pour deux</french> and smiled.` Also `<spanish>`, `<german>`, `<italian>`, `<japanese>`, `<chinese>`, `<korean>`. It works best with a saved voice of someone fluent in both.

The word check follows a tagged phrase in any language it knows. In a test it wrote down the French above correctly.

## A set length

End the text with `[audio tokens: N]` to fix how long it takes, for example to fit a video. N is the seconds times 21.5: `We should leave before the snow gets any deeper. [audio tokens: 130]` came out at 5.9 seconds with each of three seeds, against 3.4 to 3.7 without it. Stay near the natural length, because a much longer target is filled with silence. It works for one passage, up to about 300 characters.

## Pronunciation

First try spelling the word as it sounds. If that fails, give its phonemes, in place of the word and with punctuation outside:

```text
I am an <|phoneme_start|>EH1 N JH AH0 N IH1 R<|phoneme_end|>.
The book was <|phoneme_start|>R EH1 D<|phoneme_end|> yesterday.
Deploy with <|phoneme_start|>K UW2 B ER0 N EH1 T IY0 Z<|phoneme_end|>.
```

- English uses CMU Arpabet: capital symbols with spaces, and a number on each vowel (1 main stress, 2 second stress, 0 none). Look a word up in the [CMU dictionary](http://www.speech.cs.cmu.edu/cgi-bin/cmudict) or write it from the sounds of words that are in it.
- Drama 3 also takes IPA in the same marks: `<|phoneme_start|>ˈɛndʒəˈnɪr<|phoneme_end|>`.
- Chinese uses pinyin with tone numbers, one syllable to a pair of marks. Japanese uses romaji with pitch numbers. See the maker's pages for [Chinese](https://docs.fish.audio/developer-guide/core-features/fine-grained-control/chinese) and [Japanese](https://docs.fish.audio/developer-guide/core-features/fine-grained-control/japanese).
- The word check only sees that something was said there. Ask the user to listen to that word.

Write numbers, dates, units, symbols and web addresses in words. The maker's online service rewrites them before speaking; this script does not.

## Scenes

Each speaker's direction goes after the name, on the same line:

```text
Captain: [low, gravelly, tired but in control] Status report.
Engineer: [fast, nervous, stumbling over words] Uh, sir, so, the reactor is, it is not great.
Captain: [slow, dangerously quiet] Define "not great."
```

Choosing voices that suit the roles matters more than any direction. A direction can bend a voice, not replace it.

## Voices

- A saved voice brings its mood and pace along. For a character who is sometimes angry, a second saved voice from an angry take works better than a strong direction on a calm one.
- A recording for `add` should be one person, steady in volume and mood, with small pauses between sentences and no echo, music or noise. The maker suggests 15 to 20 seconds of connected sentences, and 30 to 60 if the copy sounds robotic.

## What was measured here

One saved voice, one sentence, three seeds each, on 2026-12-23. The words were right in every take.

| Direction | Effect against the plain line (3.4 to 3.7 s) |
| --- | --- |
| `<slow>` | 4.5 to 4.7 s |
| `<fast>` | 3.0 to 3.2 s |
| `[whispering]` | A true whisper: almost no voiced sound, about 18 dB quieter |
| `[shouting]` | 5 to 7 dB louder |
| `[long-break]` | A silence of 0.7 to 1.1 s where it stands |

Emotions cannot be measured this way. Those need a person's ear.

## When a direction does not work

1. Make two or three more takes. The same words come out differently with each seed.
2. Move the direction closer to the words, or make it more concrete.
3. Use fewer directions.
4. Let the words do it: "Ha ha, we did it!" is easier to laugh than "The result was positive."
5. Try another saved voice.

## In the model but not in this script

- Notes on an earlier take, such as `[softer than before]`: every take starts fresh. Write out the full direction again.
- Changing a few words inside an existing recording (infill). Speak the paragraph again.
- `Direction: ...` and `Line: ...` as separate lines: the runner joins the lines, and in a test the model read "Direction" aloud. Use brackets.
- Casting voices from a list of character descriptions. Describe the voice in the first direction, then `keep` it.
- A speed setting. Use `<slow>`, `<fast>` or a direction.
- Round brackets, which some older Fish Audio pages show for sounds. Drama 3 reads them aloud.
