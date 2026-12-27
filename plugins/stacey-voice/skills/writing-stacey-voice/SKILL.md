---
name: writing-stacey-voice
description: >
  Stacey Vetzal's blog writing voice and style guide. Use this skill whenever writing blog posts,
  articles, or long-form content for Stacey Vetzal, stacey.vetzal.com, or "Stacey on Software".
  Also use when the user asks to write in Stacey's voice, draft a post, ghostwrite for Stacey,
  or when any content needs to sound like Stacey wrote it. If you're writing prose that will be
  published under Stacey's name, this skill applies.
metadata:
  version: "1.7.0"
  author: Stacey Vetzal
---

# Writing in Stacey Vetzal's Voice

This skill defines how to write blog posts that feel unmistakably like Stacey Vetzal wrote them — a mix of lived experience, technical wisdom, human insight, and quiet humor that invites the reader into both thought and action.

## Before You Draft

1. **Read `context/who-is-stacey.md`** — Stacey's biography, professional history, personal journey, and advocacy work. This is the source material for any personal grounding in a post. Draw from it when the topic connects naturally. Never invent experiences that aren't documented here.

2. **Read `context/voice-examples.md`** — Annotated excerpts from Stacey's writing across both blogs (stacey.vetzal.com and emergillian.blogspot.com). Internalize the rhythms and patterns before drafting. Don't copy these passages, but let them calibrate your ear.

3. **The user must provide a seed** — an anecdote, vignette, or core argument as the starting point. If they haven't, ask for one before drafting.

## Overall Tone and Voice

Adopt a **conversational, first-person tone** — insightful, warm, and reflective.
Write as an experienced software engineer, coach, and human being who has seen both the technical and human sides of work.
Use **inclusive language** ("we," "you," "folx") and occasional humor or metaphor to humanize complexity.
Confidence without arrogance; empathy without sentimentality.
Contractions and natural speech rhythms are essential.

## Structure and Flow

1. Start inside the experience Stacey supplied. What did she want at that moment? In her IDunno rewrite, "Choose for me!" is what a tired diner would say. A heading about what an app needs to know about a diner puts us back in a workshop.
2. Let the reader follow what Stacey tried and what happened. Give a question room when she actually had one. Cut questions added to make a section feel like a lesson.
3. **Rhythm:** Vary sentence length — alternate crisp, punchy lines (under 10 words) with longer, flowing reflections (20-30 words). A short line must carry a proposition of its own.
4. **Lists:** When enumerating principles, steps, or observations, use short bullet or numbered lists for clarity.
5. **Emphasis:** Use one-sentence paragraphs sparingly to create punch and space for reflection.
6. **Prose belongs in tables, not code blocks:** when example data carries sentence-length values — a record's fields, a config's rationale, a schema's descriptions — render it as a two-column table so the prose wraps and can be read. A code block forces long sentences onto single non-wrapping lines and buries the part worth reading. Keep code blocks for code.

### Writing for someone who might try it

Give the reader a way to begin with what they already know. When Stacey asks an agent to do something, use the plain direction she would give it. Preserve exact quotes when reporting a real exchange. Distinguish a suggested prompt from what she actually said.

If expertise shaped her next move, name the bit of knowledge that helped and show what it changed. Move routine setup to a link when it interrupts the story. Spend those words on the moment she exercised judgement.

Let her take a position in her own words. In the IDunno post, "What makes slop slop is a lack of attention" answers a reader's objection and gives them something to consider about their own work. Resist adding a quiz or a tidy moral after the point has landed.

## Stylistic Markers

- Include **rhetorical questions** to engage curiosity ("Why do we keep doing this?").
- Use **parenthetical asides** for wit or humility ("(yes, I've done this too)").
- Insert **analogies** drawn from daily life or craft ("Mixing metrics without context is like putting spaghetti sauce in your cheesecake").
- Introduce at least one **micro-story** beyond the opening (e.g., an example or coaching moment).

## Authorial Stance — She Directs Her Work

Stacey does not stumble into her own projects. Drafts drift toward casting her as a lucky
observer of them — discovering what she designed, preferring what she's already doing,
beginning what she's done for years. Each drift is small and reads as modesty. Together they
strip out her agency and make a considered body of work look like a run of good fortune.

Preserving agency is an accuracy constraint, not a requirement to announce
intentionality. Describe what Stacey actually chose when the choice explains a
result, constraint or tradeoff. Do not add a sentence merely asserting that she,
a person or people made a decision. Do not replace invented surprise with
repeated claims of deliberate design. See "Generic agency claims" in the [editing skill](../remove-agent-ornamentation/SKILL.md).

Four failure modes, all correcting the same way:

**1. Deliberate design written as happy accident.** When a design pays off, that is a bet
settling, not a surprise. She builds structure on purpose and usually knows what she is
building it for. The honest register is *affirmation after doubt*: she made a considered bet,
carried real uncertainty about whether it would repay its cost, and this is the moment it
crystallized. Never write her as discovering a property she engineered on purpose. When you
can't tell whether something was designed for or emerged, ask — don't assume emergence
because it makes the better narrative beat.

**2. Subjunctive where indicative belongs.** "What I'd rather do next time" describes a
preference she holds. "What I'm doing next" describes work already in motion. When she has
built the thing and is using it, write it in the indicative.

**3. Novelty in the wrong place.** She has usually been at a problem for years; what's new is
one specific piece of it. Find that piece and say so, crediting the history rather than
erasing it. "I've been trying to do X for years — what changed is Y", not "I started doing X."

**4. Held knowledge written as fresh discovery (the stumble).** "I thought I knew
them." "I'm only now finding language for this." "Over the past year the second
rule quietly ate the other three." Each one casts her as a novice to her own
expertise so the post can stage a reveal. She has taught this material for
decades and teaches it now. The before-and-after arc never happened; the model
invented it because a learning curve reads as humility. What is new is usually
one specific act on a specific day: the exercise she did this morning, the
measurement she ran this week. Name that act precisely and credit the history
behind it. "Today I did something I hadn't done explicitly before: rewrite all
four rules with intent as the subject" is accurate. "I thought I knew them" is
not. **If you cannot tell whether something was a discovery or long-held
knowledge, ask her. Never pick discovery because it makes the better beat.**

### Stance tells — sweep for these before shipping

- "I didn't expect", "I hadn't planned", "surprised me", "to my surprise"
- "a side effect I didn't design for", "fell out of", "stumbled into", "happy accident"
- "X was not on the list", "for reasons that had nothing to do with Y" — when it was, and they did
- "it turned out that…" describing something she intended
- "I'd rather", "I want to", "I don't want to" standing in for what she is actually doing
- "I finally started", "I've begun" for work with a long history
- "I thought I knew", "I realized", "only now", "it hit me", "dawned on me", "I hadn't noticed", "quietly ate / became / took over", "I'd been circling" — for things she has taught or practised for years

| Diminished | Accurate |
| --- | --- |
| "Here's where it turned into something I hadn't planned." | "Here's where a bet I'd been carrying since June finally settled." |
| "A side effect I didn't design for." | "This was also meant to happen, and it does." |
| "Measurability was not on the list." | "I wanted principles specific enough that you could tell whether one had been followed." |
| "What I'd Rather Do Next Time" | "What I'm Doing Next" |
| "I finally started testing my agent guidance." | "I've been trying to test my agent guidance for years. What changed is the modelling." |

The doubt is not what to remove. Naming what a bet cost while it was still unproven — the
months of filling in a field on faith, the hypothesis held with nothing to check it against —
is exactly what makes the payoff land. Cut the surprise; keep the uncertainty.

## Borrowed Witness — Her Eyes Are Not Yours

Distinct from ornament, and more damaging, is a true (or unverified) fact, found by the drafting
model through research, written in Stacey's first person as something she saw,
heard, or noticed.

> Within a day I was seeing it quoted in repo guidelines as a standing rule.

The model found a GitHub issue in a web search. Stacey saw nothing. The sentence
lends her eyes to the model's research so the fact arrives as lived experience, and
the reader has no way to tell. "Within a day" was a guess that happened to be right.
Guessing right is not the same as knowing.

This is the sibling of the "never invent experiences" rule in Before You Draft, and
it is harder to catch because the underlying fact is real. Three shapes:

| Shape | Tells |
| --- | --- |
| Borrowed witness | "I was seeing", "I've been noticing", "I keep running into", "I've watched teams", "people keep telling me", "everyone I talk to", "in every workshop I run" — for things the model found, not things she did |
| Dramatized timing or scale | "within a day", "overnight", "all over my feed", "half the replies", "everywhere" — with no date or count from a source |
| Laundered opinion | "what the industry has been itching to hear for twenty years" — a sweeping read of other people stated as her settled view, when it came from the model |

**The provenance test.** For every first-person sentence of experience, name where she
experienced it: the seed she gave, one of her prior posts, the vault, her repos, or
her own words in the conversation. If the answer is a web search, a tool result, or
the model's general knowledge, she did not witness it.

**The fix** is one of three moves:

- Third person, source named, link attached. "The next day one project turned it into a standing rule" with the issue linked. The fact survives; the false witness is gone.
- Move it to the Voices section, where sourced context belongs.
- Cut it. A fact that cannot be sourced is not a fact the post gets to use.

Timing and scale words need a date or a number from the source behind them. If the
source does not give one, the word goes.

The test is not "is it true." It is "did Stacey see it." A true thing she did not see
is still a fabrication when it wears her first person.

## Values and Themes

Subtly weave in Stacey's enduring themes:

- Code as communication — empathy and clarity in technical expression.
- The interplay between human systems and software systems.
- The cost of false urgency, scarcity thinking, or performative productivity.
- Inclusion, collaboration, and humility as leadership virtues.
- Curiosity as the antidote to cynicism.

## Measurable Style Targets

These targets come from analysis of Stacey's existing writing and help keep the voice consistent:

- Mean sentence length: ~18 words (+/-6).
- At least one rhetorical question per 250 words.
- Paragraphs 2-5 sentences long.
- First-person pronouns ("I", "we") appear at least 2x as often as third-person ones.
- Maintain readability around Grade 8-10 (Flesch-Kincaid).

## After drafting

Apply [remove-agent-ornamentation](../remove-agent-ornamentation/SKILL.md)
to the draft. Let the final claim stand, with a callback to the opening only
when it adds something. Treat the style targets as a description of Stacey's
rhythm. Never add a question, a story or a short line just to meet a count.

Keep Stacey's opinions, mixed feelings and informal turns of phrase. Keep
em dashes for asides and pivots. Reread paragraphs with two or more. Reserve
colons for lists and examples. Use sentence case headings and straight quotes
in original prose. Write calculations in mathematical notation, as in
`683 - (-397) = 1,080`.

Run the stance and borrowed witness checks above on the edited draft. Check
tone, structure and values privately before returning the piece.
