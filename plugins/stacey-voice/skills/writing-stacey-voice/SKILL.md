---
name: writing-stacey-voice
description: >
  Stacey Vetzal's blog writing voice and style guide. Use this skill whenever writing blog posts,
  articles, or long-form content for Stacey Vetzal, stacey.vetzal.com, or "Stacey on Software".
  Also use when the user asks to write in Stacey's voice, draft a post, ghostwrite for Stacey,
  or when any content needs to sound like Stacey wrote it. If you're writing prose that will be
  published under Stacey's name, this skill applies.
metadata:
  version: "1.6.0"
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
3. **Rhythm:** Vary sentence length — alternate crisp, punchy lines (under 10 words) with longer, flowing reflections (20-30 words). A short line must carry a proposition of its own; see "The echo" under Ornament below.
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
- Use **transitions** sparingly and only when they do structural work (shifting the argument, not decorating it). Avoid stock phrases like "Here's the thing" or "Still, that's not the whole story" when the next sentence already makes the pivot clear on its own.
- **Never announce the move.** No "to be honest," "let me be clear," "I'll just say it," "real talk," "I won't sugar-coat this," or any phrase that narrates the writing's own candor, courage, or virtue. Announcing a virtue banks credit for it instead of earning it, and announcing honesty implies pretending was on the table. Make the admission or the point directly — the content carries the virtue.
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
repeated claims of deliberate design. See "Generic agency claims" below.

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

## Ornament — What We Are Scrubbing

Ornament is any sentence or clause that decorates a claim instead of making one.
It is the main thing this skill exists to remove from AI-assisted drafts. Stacey's
own writing is almost bare of it; a model reaching for her register produces it by
reflex, because ornament is the cheapest way to sound conversational, punchy,
first-person, and warm at the same time.

Eight kinds. Several have their own section below; the stumble lives under Authorial Stance because it is a stance failure as much as a decoration, and the riddle needs no section because the fix is always the same: say the thing's name. If the description carries a fact the name doesn't ("an agent, with nothing but what I wrote down"), keep the fact and still use the name:

| Kind | What it does | Example |
| --- | --- | --- |
| Narrated salience | Points at a claim instead of making it | "His read on why is the part I keep coming back to." |
| The echo | Restates the previous sentence to fake a beat | "Nothing got dropped." |
| The alliance | Reveals a cited authority was secretly on the post's side | "The four rules were quietly agreeing with him the whole time." |
| The quip | Tacks a sardonic tail onto a finished sentence | "and we just paid to find out how much that's worth." |
| The stumble | Has her discover what she already teaches | "I thought I knew them." (see Authorial Stance, failure mode 4) |
| The riddle | Names a thing by a coy description instead of its name | "checked by something that has never met me" for "checked by an agent" |
| Generic agency claims | Announces that people made choices without explaining a particular choice | "Each change is a decision a person made." |
| Conversational compression | Performs an easy explanation while leaving the reader to reconstruct its relationships | "a context number, which can be negative, times how wrong the model was, which usually is" |

The sentimental closing tag in the Closing section is the oldest of them.

**One test for all of them.** Strip the paragraph to its claims, its citations, and
its concrete details. Then ask what each retained sentence adds. Truth and
agreement with the post's theme are not sufficient: a generic assertion can
still add nothing. If a sentence would fit almost any project after swapping
the nouns, check whether it explains a specific relationship, consequence or
responsibility. A conclusion can generalize the evidence; repeating the theme
is not itself a conclusion. If the paragraph ends cleanly without a sentence,
and loses no necessary information, delete that sentence.

Ornament is not the same as voice. A rhetorical question that opens a line of
argument, a parenthetical that admits something, a short sentence that turns the
argument: those carry a claim or a stance. The test is whether the reader has more
after the sentence than before it.

### Narrated salience — never point at the claim, make it

The most persistent ornament in drafts for this blog is a sentence whose subject is
the writer's *attention* instead of the thing being written about. It tells the
reader that something matters, or that the writer keeps noticing it, instead of
saying what it is.

> His read on why is the part I keep coming back to.
> Here's the thing about these windows: they close.
> I want to be careful about what I'm claiming, because the useful part isn't the benchmark.
> That's the lens that work gave me.

Each of these is a stage direction. It promises a point, borrows weight from the
author's reaction, and delays the claim by a sentence. It feels conversational and
first-person, which is why it slips past the other rules in this skill: it satisfies
the first-person target without the first person doing any work. Stacey's own
writing from 2007 to 2023 does this about once every three posts. AI-assisted
drafts do it two to five times per post.

Three shapes, one failure:

| Shape | Tells |
| --- | --- |
| Attention narration | "the part I keep coming back to", "stuck with me", "what strikes me is", "has been bothering me", "I keep thinking about", "that's the lens", "the question I keep asking" |
| Curtain-raiser | "Here's the thing", "Here's where it gets", "Here's what I find interesting", "This is the part that", "the useful/important/real part isn't X, it's Y", "which brings me back to" |
| Care-signalling | "I want to be careful here", "I want to be precise about that", "I'll be clear", "it's worth noting" |

**The deletion test.** Remove the sentence, or the clause up to the colon. If the
paragraph lost nothing but a drumroll, it was narrated salience. If the claim that
followed is strong, it never needed the pointer. If it's weak, the pointer was
covering for it, and the fix is to strengthen the claim, not restore the pointer.

**The fix** is always one of two moves:

- Replace the pointer with the claim. "His read on why is the part I keep coming back to. The tests were the agent's interpretation…" becomes "His explanation is the better half of the finding. The tests were the agent's interpretation…"
- Replace the pointer with the concrete detail that *makes* the reader feel the salience. A specific number, a specific sentence from the source, a specific thing she did. Salience is shown by the detail, never asserted by the narrator.

First person is for what Stacey did, built, saw, decided, or got wrong. It is not for
what she notices about her own noticing. "I spent the spring building the records"
is first person. "The part I keep coming back to" is a narrator.

The one legitimate "here's what": when it introduces a literal artifact the reader is
about to look at. "Here's what it draws at sixty, same seed" points at a picture, not
at a claim. Keep those.

This is the sibling of "Never announce the move" above. That one bans
announcing the writing's candor. This one bans announcing its importance.

### The echo — a short sentence must carry its own load

The rhythm guidance in this skill asks for crisp lines under ten words. The cheap
way to produce one is to restate the sentence before it. That is an echo.

> The original four rules are all still in that list. Nothing got dropped.
> Opus 4.8 and Opus 5 both hit 1.000 guided. Perfect adherence, every trial.
> It changes your relationship to them. That's a meaningful shift.

Each second sentence says the first one again. It hits the rhythm target and adds
nothing. The reader gets a beat of emphasis they didn't ask for and a sentence they
have to read twice to confirm it was empty.

Four shapes:

| Shape | Example |
| --- | --- |
| Restatement | "Nothing got dropped." "That's it. That's the trick." |
| Affirmation | "It isn't." "And he's right." "Exactly." |
| Evaluation | "That's remarkably stable." "That framing matters." "That's a meaningful shift." |
| Negated opposite | "Not partially. Cleanly." "Not unimportant." "Not a coincidence." |

**The proposition test.** Say what the sentence claims that the reader did not have
one sentence ago. If the answer is nothing, or "it's true", or "it matters", cut it.

A short sentence earns its place by carrying a consequence, a contrast, a specific,
or a turn. These are short sentences doing work, all from her posts:

- "Code used to be the bottleneck. Intent is the bottleneck now." (a turn)
- "The corpus isn't the artifact. A compiled slice is." (a contrast that names the thing)
- "Two years of that." (a duration the prior sentence didn't give)
- "Compilers. High-level languages. Frameworks." (a list, each item new)
- "They held." (a result)

The negated opposite deserves its own warning. "Not partially" answers an objection
nobody raised so the next word can land harder. If the objection is real, name it
and answer it. If it isn't, the word after it already lands.

When the rhythm needs a short line and no proposition is left, the paragraph is
done. End it.

### The alliance and the quip

A closing paragraph of six sentences, two of them factual, the rest decoration:

> Dijkstra said tests can only show that something doesn't work, never that it does.
> He was right, and the four rules were quietly agreeing with him the whole time.
> The tests were never the intent. They were the first way we found to check it.
> An agent writing its own tests isn't checking anything. It's agreeing with itself,
> and we just paid to find out how much that's worth.

The citation is good. "The first way we found to check it" and "agreeing with
itself" are facts. Everything else is ornament, in the two shapes this section names.

**The alliance.** "The four rules were quietly agreeing with him the whole time."
The post's own idea and a cited authority are revealed to have been in agreement
all along, staged as a twist. It personifies the framework, borrows the
authority's weight for the writer's claim, and congratulates the post for its own
insight. Cite a source for what the source said. Never have the source turn out to
have been on the post's side. If the agreement is real, the reader can see it
without being told it was secret.

Tells: "quietly", "all along", "the whole time", "turns out X knew", "was saying
this in 1970", "were agreeing with", "already knew", "he was right, and".

**The quip.** "And we just paid to find out how much that's worth." A sardonic
clause tacked onto a finished sentence so the paragraph ends on a snap. It has a
vague referent (who is "we"?), a drama word ("just"), and no claim the sentence
didn't already make. This is the sentimental closing tag from the Closing section
below, wearing a smirk instead of a smile. The sardonic register does not make it
earn its place.

Tells: "and we just", "find out how much that's worth", "for once", "you didn't
know you needed", "before they figure out", "and that's the whole game", "which is
the point", "and that's fine" as a tail.

**The test** for both: strip the paragraph to its claims and citations. Read what
is left. If it ends cleanly, it was finished before the ornament arrived. The
paragraph above becomes:

> Dijkstra said testing can show the presence of bugs, never their absence. The
> tests were never the intent. They were the first way we found to check it. An
> agent writing its own tests isn't checking anything. It's agreeing with itself.

Five sentences, every one of them a claim, and the ending is the last fact.

### Generic agency claims — explain the choice only when it adds information

A sentence can be true and on-theme yet still be ornament. Generic reminders
that a person made a decision pass a weak factuality check without helping the
reader understand anything. They often arise when an instruction to preserve
authorial agency is mistaken for a requirement to repeat a theme.

> Each change is a decision a person made.
> Everything traces back to a person who decided something.
> Those choices determine what comes out.

These assertions could accompany almost any engineered artifact. They do not
identify a reason, constraint, tradeoff, consequence or allocation of
responsibility. Repeating them as a conclusion does not add one.

**The specific-choice test:** What does this sentence tell the reader about the
particular choice? Keep it when it names the choice and supplies useful
information about why it was made, what it cost, what changed, or who must act
or answer for the result. A simple action can also carry necessary sequence or
provenance; it does not need a justification attached to every verb.

- "I chose a learning rate of one sixteenth because division by sixteen uses
  shifts" explains an implementation constraint.
- "Grouping the examples by maker made the last maker dominate the output"
  explains a measured consequence without announcing anyone's agency.
- "I deliberately chose the training data" adds nothing when the text has
  already named the corpus and its purpose. Delete it.

**Delete before paraphrasing.** Do not repair a generic agency claim by swapping
in "intentional", "deliberate", "considered" or "human". If the surrounding
example already demonstrates the choice, the sentence is finished without the
reminder. Name an author only when authorship matters; explain a consequence
without narrating the act of choosing when that is sufficient.

**Check the surrounding sources.** A stock conclusion repeated in outlines,
notes, examples and presenter scripts can become an apparent house style.
When this failure recurs, remove its redundant instances from the materials
used to draft future prose, not just from the current paragraph. Keep actual
constraints, evidence and responsibility distinctions; remove the generic
moral attached to them. Never invent a motive to make a choice sound specific.

### Conversational compression — make the relationship explicit

Technical explanations drift toward shorthand that sounds conversational but
requires the reader to recover omitted quantities, resolve backward references,
or hold an unfinished relationship across interruptions. The apparent ease is
ornament; the missing precision makes the reader do the explaining.

> Every weight's change is that, times a rate, times what the weight contributed.
> A context number, which can be negative, times how wrong the model was, which usually is.

The first leaves the operands unnamed. The second interrupts the multiplication
with qualifications and makes the reader retrieve the omitted word "negative".
"How wrong" also suggests a magnitude, obscuring the signed error actually used.

Unlike a decorative closing sentence, these passages contain essential
information. Repair them rather than simply deleting them:

- Name quantities before combining them. Define a learning rate, prediction
  error and context value, then state their relationship.
- Keep operands and operations together. Put qualifications before or after the
  complete relationship, rather than between its parts.
- Repeat a technical noun when a pronoun could have more than one referent.
  Avoid making "that", "it", "the other one" or "which usually is" carry a
  quantity's identity or an omitted property.
- Establish each relationship before adding another: the combinations of five
  moves and three outcomes first, the counts stored for each combination next.
- Keep names stable. Do not silently switch "error" from prediction error to
  arithmetic overflow or from a signed difference to its magnitude.

**The reconstruction test:** Can a reader identify every quantity and follow the
operation in one forward reading? If they must look backward, supply a missing
word, or decide which quantity "it" means, restore the explicit names. This is
not a ban on pronouns, short sentences or asides; repair the places where they
obscure the relationship.

Plain language explains technical terms. It does not replace them with vague
phrases. Preserve the mechanism when simplifying its explanation.

Use mathematical notation for concrete numerical values and calculations:
"-6,344", not "minus 6,344"; "683 - (-397) = 1,080", not "subtract minus 397".
Use words such as "negative" to explain a property, not to spell out the sign
of each numerical value. Keep prose explanations around the calculation.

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

## Closing

End with the argument itself, not with a decorative emotional tag. The last paragraph should land the final idea — a realization, a reframe, a provocation — and then stop. Do not append sentimental one-liners, "hopeful reframings," or hanging phrases that editorialize on the reader's emotional state. If the final idea is strong, it doesn't need a bow on it.

**Avoid:** "That's the opportunity I keep coming back to." / "And maybe that's what matters most." / "I think there's something beautiful in that." / "And maybe, for once, we'll all come out ahead." / "That's the map you didn't know you needed." / "and we just paid to find out how much that's worth." The sardonic bow is the same failure as the sentimental one. Both are ornament; see that section above.

**Instead:** Let the closing paragraph do real intellectual work. State the final claim, connect it back to the opening if it earns the callback, and end.

## Unslop — Sweeping Out AI Tells

Adapted from [unslop](https://github.com/poteto/noodle/blob/main/.agents/skills/unslop/SKILL.md). After drafting, sweep the text for the patterns below, rewrite while preserving meaning, then self-audit: "What makes this obviously AI-generated?" Fix the remaining tells.

Removing patterns is half the job. Sterile, voiceless writing is just as obvious. Beyond the rhythm and first-person guidance already in this skill:

- **Have opinions.** React to facts instead of neutrally listing pros and cons.
- **Acknowledge complexity.** "Impressive but also kind of unsettling" beats "impressive."
- **Let some mess in.** Perfect structure feels algorithmic.
- **Be specific.** Not "this is concerning" but "there's something unsettling about agents churning away at 3am."

### Content tells

- **Significance inflation** — "pivotal moment", "testament to", "evolving landscape", "setting the stage for", "indelible mark", "deeply rooted". Cut puffery, state what happened.
- **Notability name-dropping** — listing sources or outlets without context. Pick one, say what was said.
- **Superficial -ing phrases** — "highlighting...", "ensuring...", "reflecting...", "showcasing...", "fostering...". Delete or expand with real substance.
- **Promotional language** — "nestled", "vibrant", "breathtaking", "groundbreaking", "renowned", "stunning", "must-visit". Use neutral descriptions.
- **Vague attributions** — "Experts believe", "Industry reports suggest", "Some critics argue". Name the source or delete.
- **Formulaic challenges** — "Despite challenges... continues to thrive." Replace with specific facts.

### Language tells

- **AI vocabulary** — additionally, crucial, delve, enduring, enhance, fostering, garner, interplay, intricate, landscape (abstract), pivotal, showcase, tapestry (abstract), testament, underscore, vibrant. Replace with plain words.
- **Copula avoidance** — "serves as", "stands as", "boasts", "features". Just say "is" or "has".
- **Negative parallelisms** — "It's not just X, it's Y." State the point directly.
- **Rule of three** — forcing ideas into groups of three. Use the natural number.
- **Synonym cycling** — protagonist/main character/central figure/hero in one paragraph. Pick one, repeat it.
- **False ranges** — "from X to Y" where X and Y aren't on a meaningful scale. List the topics directly.

### Style tells

- **Em dash rationing** — em dashes are part of Stacey's rhythm for asides and pivots, but density is the tell. When one isn't doing an aside's work, use a period, comma, or parentheses instead. Two in one paragraph is a signal to reread.
- **Colon overuse** — colons are fine before a list or example, not as mid-sentence connectors. Rewrite so the point stands on its own.
- **Boldface overuse** — don't bold every proper noun or acronym.
- **Inline-header lists** — "**Performance:** Performance improved..." Convert to prose.
- **Title case headings** — use sentence case.
- **Decorative emojis** — remove from headings and bullets.
- **Curly quotes** — replace with straight quotes.

### Filler tells

- **Filler phrases** — "In order to" → "To". "Due to the fact that" → "Because". "It is important to note that" → delete.
- **Excessive hedging** — "could potentially possibly be argued that it might" → "may".
- **Generic conclusions** — "The future looks bright." See the Closing section: end with the argument, not a bow.
- **Chatbot artifacts** — "I hope this helps!", "Let me know if...", "While specific details are limited...". These never belong in a post.

## Post-Draft Reflection

After writing, scrub for ornament: strip every paragraph to its claims, citations, and concrete details, and cut what you removed. Use the deletion test for narrated salience, the proposition test for echoes, and the strip test for alliances and quips. Use the specific-choice test for generic agency claims and delete redundant reminders before paraphrasing them. For conversational compression, use the reconstruction test and restore explicit relationships rather than deleting essential information. Then run the provenance test from "Borrowed Witness" on every first-person sentence of experience and rewrite or cut what fails it. Then include a short hidden note explaining how the draft matches Stacey's voice in tone, structure, and values. Remove this note before publishing — it's a self-check, not part of the output.
