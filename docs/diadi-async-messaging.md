# Async messaging between partners: what it should do

Kris asked for asynchronous messaging between partners. Nothing in the PRD,
the screen mockups or the technical spec describes it; "asynchronous" only
appears in the strategy doc, as the weakness of relationship apps like
Lasting ("asynchronous exercises; misses the critical real-time moment").
This page sets out what the research says about partners messaging each
other, what that means for Diadi, and what to build first. Follow-ups on
agreements are built (see "What is built" below); the rest is not.

## What the research says

- **Text is good for warmth and logistics, poor for working things out.**
  In a BYU study of 276 young adults in relationships, using texts to
  apologise, work out differences or make decisions was linked to lower
  relationship quality for women, while sending affectionate texts was
  linked to a stronger relationship for everyone
  ([Schade et al., 2013, J. of Couple & Relationship Therapy; BYU summary](https://news.byu.edu/news/too-much-texting-can-disconnect-couples-research-finds)).
  The study is correlational and the sample young, so read it as a
  direction, not a law.
- **Written disputes escalate.** Friedman and Currall argue that email's
  structure (asynchrony, text only, few social cues) makes disputes more
  likely to escalate: there is little chance to repair a misread line,
  long messages bundle grievances and feel like piling on, and people
  ruminate while they draft. Shorter, quicker exchanges and a pause before
  sending an angry reply help
  ([Friedman & Currall, 2003, Human Relations 56(11)](https://cdn.vanderbilt.edu/vu-web/owen/files/publications/E-mail%20escalation.final.human%20relations.pdf)).
  This is a model built from prior research, not a new experiment.
- **A pause helps when someone is flooded.** The Gottman Institute advises
  about twenty minutes of something calming before resuming a heated
  conversation, since the stress response takes that long to settle
  ([Gottman Institute](https://www.gottman.com/blog/weekend-homework-assignment-physiological-self-soothing/)).

The pattern is consistent: messaging between talks should carry
appreciation, follow-through and arranging the next talk, and should hand
real disagreements to a live, facilitated talk, which is what Diadi is for.

## What Diadi's own rules require

From the PRD (§2): serve the relationship, not either person; no private
coaching to one party; no hidden AI or one-sided reports; session-only data
by default. So:

- Both people see the same thread and the same Diadi notes in it.
- Diadi does not read messages to feed the health status or build a
  profile. Messages are for the pair, not for scoring.
- Any guardrail applies the same way to both people and is visible to both.

## What it should do

1. **Follow-ups on agreements.** Each agreement and action item from a
   talk's summary gets a short shared thread: "done", "running late",
   "can we adjust this?". Both people can mark it done.
2. **Ask for a talk.** Either person can send "I'd like to talk about X",
   with a goal and suggested times. Accepting it creates the next talk with
   the goal filled in. This turns friction into a facilitated talk instead
   of a long message.
3. **Appreciation notes.** A short "thank you for..." after a talk or at
   any time, the kind of message the research links to stronger
   relationships.
4. **Guardrails, shown to both.** Messages are short (for example 500
   characters). When a message looks like it is working out a disagreement,
   Diadi offers to turn it into a talk request instead, and the thread shows
   that it did. An optional "send in 20 minutes" lets either person sleep on
   a reply. Whether Diadi may suggest changes to one person's draft before
   it is sent is a decision for you: it is useful, but it is private
   coaching to one party, which the PRD rules out.

## What I'd build first

**Follow-ups on agreements.** It is the lowest risk and the most useful:
the content is logistics and follow-through, which suits text; it builds on
summaries that already exist; and it turns "we agreed" into "we did it",
which is the outcome Diadi is meant to produce. Talk requests come second,
because they need scheduling. Free-form conversation comes last, if at all.

## What is built

Follow-ups on agreements, from Dec 12:

- After a talk, each agreement and action item from its summary becomes a
  follow-up. Both people see the same list, on the talk's recap page and on
  the partner's invite page.
- Either person can mark one done, reopen it, say they're running late, ask
  to adjust it, or add a note of up to 500 characters. Every note and change
  shows who made it.
- The note box says that working through a disagreement goes better in a
  talk than in notes. Diadi does not suggest edits to anyone's draft: that
  would be private coaching to one person, which the PRD rules out.
- Diadi does not read notes for the health status.
- Follow-ups wait for a real summary. When the AI summary fails, its
  stand-in action items are generic, so none are created.

Notifications, also from Dec 12:

- In the app, each person's unread notes are counted from when they last
  read a talk's follow-ups. The Partners list, the partner page and the
  follow-ups card show them, and opening the card marks them read.
- By email, opt-in per person per talk: the email says only that there is a
  new note and links back. The note never goes in the email, the address is
  never shown to the other person, and at most one email per person per talk
  goes out in 15 minutes. It sends through Resend once `RESEND_API_KEY` and
  `DIADI_EMAIL_FROM` are set; until then the option is hidden.
- The creator can delete a talk and everything kept from it.

WhatsApp sync, from Dec 15 ([diadi-whatsapp.md](diadi-whatsapp.md)):

- Each person opts in with their own number; once both have, Diadi makes a
  WhatsApp group of the two of them and keeps it in step with the
  follow-ups: notes, things done, talk requests and summaries go to the
  group, and text written in the group comes back as notes in a "WhatsApp
  chat" thread both see. Off unless the deployment runs WAHA.

Still missing: talk requests, appreciation notes, and a way for the partner
to return without their invite link.

## What it needs underneath

- **A way for the partner to come back.** Today the partner is known only
  by a per-talk invite link. A thread across talks needs a lasting partner
  identity: a pair link both people keep, or accounts.
- **Notifications.** Without a push, email or text when a message arrives,
  an async thread goes unread. This means choosing a sending service and
  getting consent for messages.
- **Storage and retention.** Messages are new personal data. Decide how
  long they are kept and let either person delete the thread.
