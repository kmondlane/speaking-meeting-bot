# Product

<!-- impeccable:product-schema 1 -->

> **Draft for Kris to correct (2026-12-19).** Written from
> [docs/DIADI_PRD.md](docs/DIADI_PRD.md) (1.3) and
> [docs/DIADI_STRATEGY.md](docs/DIADI_STRATEGY.md) (1.3), not from an
> interview. Lines marked *(inferred)* are a reading of those documents or of
> the app, not something Kris has said. Lines marked *(open)* are undecided
> and must not be designed as if they were settled.

## Platform

web

## Users

Someone with a few relationships they want to keep in good shape, and who
will put a little effort into it. Not only someone in the middle of a
conflict.

The relationships are a life partner, a co-parent, family, friends and people
they work with. The app treats the five the same.

They come to Diadi in two situations:

- **Everyday, alone.** A few minutes on a phone or a laptop, between other
  things: who needs an answer, what did I say I'd do, who has it been quiet
  with. *(inferred)*
- **A harder conversation, with the other person.** A disagreement, a
  decision for two, a serious apology, something put off for months. Both
  people are on a call and Diadi is in it as a facilitator.

The second person in a call is a user too: they arrive by an invite link,
without an account, and must be able to understand what a facilitated call is
and say yes or no.

When Diadi is described to someone new, it is for all five, with a couple as
the first example (decided 2026-12-20; strategy, 13.6, item 15).

## Product Purpose

Diadi helps you look after the relationships that matter to you.

For each person you bring in, it shows how things stand and one good next
step. Most steps are small: a reply, a thank-you, following through, getting
back in touch. When a conversation is harder than that, Diadi joins the two
of you on a call as a neutral facilitator.

It does three things, from everyday to hard:

| | Keep up | Write | Call |
|---|---|---|---|
| When | All the time | When there is something to say | When writing won't do |
| What | A page for each person: how things stand, what to remember, dates, goals, follow-ups | A message Diadi helps with; you send it yourself | A call with a neutral AI facilitator, a summary and what you agreed |
| Who | You | You | Both of you, with consent |

Calls are for when things are dire or very serious. In a relationship that is
going well they are rare, and some pairs never have one. Nothing in the
product treats "no calls" as something missing.

**Success.** For a call: at least 80% of pairs rate it 4 out of 5 or higher,
with fewer than 3 interventions in 30 minutes. For everything: "Steps that
helped", the share of active relationships where someone took a step and
said it helped (decided 2026-12-20; strategy, 10.1). *(open)* No target yet,
and asking whether a message helped isn't built. Calls are not limited by
number on any tier; prices are untested and *(open)*.

## Positioning

- It serves the relationship, not either individual. Private help is for
  showing up better, never for winning.
- No other product facilitates a live conversation between two people with
  awareness of both. That is the part nobody else does; it is one tool, not
  the whole product.
- How things stand is said in words with a reason, and with the messages it
  rests on. Never a score, a ranking of people or a prediction.
- Diadi never sends a message. It drafts; the person sends from their own
  WhatsApp.

*(open)* Where Write and the person pages sit against other products has not
been mapped (strategy, 1.3).

## Operating Context

- A web app that must work on a phone (360x640) and a desktop (1280x720).
  Navigation is the same on both: Write and Call to start; then Home, People,
  Coming up, Goals and Account.
- WhatsApp is where the relationship actually happens. People bring in a chat
  with someone they choose; drafts are copied or opened in WhatsApp.
- Calls take place in Zoom, Google Meet or Microsoft Teams. Diadi joins as a
  bot with a voice; the web app shows the live room alongside.
- The other person meets Diadi through an invite link and a consent screen.
- Much of what is on screen is private and about someone the user cares
  about. People will read it closely, and may read it when things are going
  badly. *(inferred)*

## Capabilities and Constraints

**Built or in draft**

- People: add someone by hand, from WhatsApp, from an exported chat, or by
  planning a call. A page for each: how things stand, keep in mind, getting on
  with them, dates, goals, follow-ups, your notes and links.
- How things stand (draft, not shipped; docs/diadi-health-model.md): a
  private status for each person from their messages first, with calls as
  extra evidence. Flourishing, Steady, Needs care, Strained, or Too early to
  tell when there is barely any chat. One plain reason each. When a chat
  suggests someone may not be safe there is no status: the person shows as
  "Needs a look" and comes first, before Strained, with the messages that
  raised it on their own page.
- Coming up (draft): what needs you across everyone, soonest first, including
  people it has been quiet with for longer than is usual for the two of you.
  Anyone who needs a look because they, or you, may not be safe comes before
  all of it.
- Write: help with a message, suggested messages with their source, a check on
  how a draft might land.
- Call: plan, invite, consent from both, private preparation, live
  facilitation (talk balance, timer, few interventions, visual first), a pause
  either person can use, summary, agreements, a private check-in each.

**Rules that hold everywhere**

- Sourced or silent: anything Diadi says from a chat shows the messages it
  rests on. From too little, it says there isn't enough.
- What was said, not what someone feels: no labels, diagnoses or guessed
  feelings. Nothing about health, sexuality, religion, politics, crime,
  immigration or money trouble, and nothing told in confidence. One exception:
  the messages that suggest someone may not be safe are shown as written, on that
  person's own page, to the reader alone.
- Who sees what is fixed (PRD, 8.3). What Diadi makes of a chat is seen only
  by the person who brought it in. The other person sees only what both
  agreed to: the call, its summary, agreements, follow-ups, and the status of
  their calls together.
- No hidden AI presence in a call, and no report on one person for the other.
- In a call, silence is the default. Visual first, voice only when needed.
- Not therapy and not a crisis service. When someone may be at risk, Diadi
  suggests no messages and points to people who can help. It says so to the
  reader alone, first on Home and People, in words that blame nobody and give
  little away on a screen someone else can see. Never by email, in a
  notification, on a call or anywhere the other person looks.
- Not a contact manager: only people the user chose to bring in. Removing a
  person removes their chat and Diadi's reading of it.
- Session-only data by default; remembering calls is opt-in for both people.

**Words**

- "People", not "Partners" (the address is still /partners).
- "Facilitator" and "call" in the app. Never "mediation" there.
- "Talk" is the older word for a call in code and in some screens; "session"
  means a browser session only.
- Status words only. No percentages or scores.

**Out of scope**

Group calls, sending or scheduling messages for someone, settling a
disagreement by message, tactics for getting a reaction, emotion recognition,
predictions about a relationship.

**Undecided**

- *(open, Kris's)* The legal read on analysing the other person's messages.
  It covers the private status, the insights from a chat, Coming up's
  "quiet with" entries and suggested messages. Until it is answered nothing
  about health is taken from a chat.
- *(open)* Sign-in approach, data retention for summaries, recordings and
  transcripts. Calls are recorded and transcribed, with both people's
  agreement first ([docs/diadi-recording.md](docs/diadi-recording.md)).

## Brand Commitments

- Name: Diadi.
- Line: "Diadi helps you look after the relationships that matter to you."
- Values, in priority order: Safe, Respectful, Healthy, Culturally Aware,
  Constructive. When two conflict, the higher one wins.
- Voice *(inferred from the app's copy and the PRD's rules)*: plain words,
  short sentences, said to "you". It says what it saw and what it can't see.
  It doesn't flatter, alarm, diagnose or push. It offers a call; it doesn't
  sell one.
- An existing visual identity is in the app (web/, Tailwind and shadcn/ui,
  with status colours and the cut-paper wreaths in draft #73). It is not
  recorded in a DESIGN.md yet.

## Evidence on Hand

- Product documents: docs/DIADI_PRD.md, docs/DIADI_STRATEGY.md,
  docs/diadi-health-model.md, docs/diadi-relationship-health.md.
- Published research on the everyday case, with how far each finding was
  checked: docs/diadi-relationship-health-research.md. Several figures were
  checked against press coverage only, and those are not to be quoted until
  the originals are checked (decided 2026-12-20). It is evidence about the
  problem, not that Diadi helps.
- The strategy's market figures (sections 1.2 and 2) are about conflict and
  avoided conversations and date from version 1.0.
- One private run of the health model on the owner's own chats (2026-12-19).
  Not for quoting.
- There are no user quotes, testimonials, usage numbers, prices or press. Do
  not invent any.

## Product Principles

1. **The relationship, not the individual.** Help someone show up better;
   never help them win.
2. **Sourced or silent.** Say only what a message or a call supports, show
   it, and say plainly when there isn't enough.
3. **Private by default, symmetric when shared.** One person's reading stays
   theirs; anything two people see, they see the same.
4. **The person acts; Diadi doesn't.** It never sends, never schedules, and
   speaks in a call only when it has earned the moment.
5. **Words with reasons, never scores.** And when someone may not be safe, no
   judgement of the two of you, no nudge and no suggested message: only that it
   needs a look, before everything else.

## Accessibility & Inclusion

- Text contrast of at least 4.5:1.
- Forms and dialogs work by keyboard.
- Controls and status indicators have screen reader labels. A status is never
  carried by colour or a picture alone; the word is always there.
  *(the second sentence is inferred from the status-words rule)*
- All primary flows usable at 360x640.
- *(open)* Languages other than English. The chat rules' word lists are
  English only today.
