# Insights and calls to action: what each screen should say and offer

Kris asked (2026-12-18) for recommendations on how Diadi gives insights and
calls to action on its screens "to provide real value, including the home
screen and recommendations for asynchronous conversation, including
messages that should be sent next to improve relationship health."

This page is the recommendations. Four parts of the same request were
concrete enough to build and are open as draft PRs:

| PR | What it does |
|---|---|
| #47 | No limit on how many people you bring in from WhatsApp |
| #48 | A chat is read as soon as it comes in; the progress page shows the reading |
| #49 | The relationship and the talk goal are filled in from the chat, to edit |
| #50 | Home leads with your people and how each pair is doing; talks sit to the side |

**Decided 2026-12-18.** Kris read this page and answered its two largest
questions: "Change the rule so you can do async private coaching. Then
everything that follows from that should be added in. Then replace the New
talk buttons to be both call and write. Live sync should be going all the
time." So option 1 below is chosen and written into the PRD (section 2.1),
and three more pieces are built on top of #50:

| What | Where |
|---|---|
| Chats stay current by themselves (webhook and a sweep) | `core/live_sync.py` |
| Suggested messages, the Write screen, a tone check, "Next with" on the person's page, the message action on home | `core/chat_analysis.py`, `core/message_drafts.py`, `/write` |
| The navigation's "New Talk" button is two: Write and Call | `components/navigation` |

**Messages first, 2026-12-18.** Kris: "the goals and a lot of other features
are constantly pushing the user to open a talk or a call when a lot of it
should be messages." So Write is the action everywhere, and a call is put
next to it only when the read marks it as needed (`way: "call"`), or the
suggestion is to mend something or to ask to talk. The rule is in the PRD,
section 5.3; in code, `components/partners/write-or-call.tsx` and
`callWarranted` in `components/write/suggestions.tsx`.

Everything below that isn't marked *built* is a recommendation, not code.

## The short version

1. **One screen, one thing to do.** Every screen should answer "what should
   I do next for this relationship?" with one main action. Today most
   screens show several panels of equal weight and the only action is
   "start a talk".
2. **Make the small action the default.** A talk is a big ask: it needs the
   other person, a time and a video call. Most days the right next step is
   smaller: send a message, say thanks, follow up on something agreed.
   Diadi should suggest those and keep talks for what needs one.
3. **Suggest the next message, don't send it.** Diadi drafts; the person
   edits and sends from their own WhatsApp. This is the largest piece of
   new value in this page and it needs one decision from Kris first (see
   "The decision this needs").
4. **Keep the chat current.** Insights are only as fresh as the last
   "Sync again". Messages should arrive by themselves.
5. **Say where every line comes from, and who can see it.** This is already
   the rule; the recommendations keep it.

## Rules these recommendations keep

- The pair's health is a status in words (Flourishing, Steady, Needs care,
  Strained, Too early to tell). No score, no percentage.
- Nothing is made up. Every insight cites the messages or talks it came
  from, or it isn't shown. Empty is better than invented.
- What Diadi makes of the other person's messages is shown only to the
  person who brought the chat in. It does not feed the pair's status,
  which both people can see and which comes only from talks and check-ins.
- The legal question about analysing the other person's messages is still
  open. Everything here that reads chats sits behind `DIADI_CHAT_ANALYSIS`
  and `DIADI_CHAT_IMPORT`.
- Privacy lines say only what is true.

## What an insight should be

An insight earns its place when it has all four of these:

- **Specific.** "Dana asked twice about Sunday and you haven't answered"
  beats "Plans come up often between you".
- **Sourced.** It opens onto the messages or the talk it came from.
- **Recent.** It says when it is from. An insight about last spring should
  not sit on home as if it were news.
- **Paired with an action.** If there is nothing to do about it, it belongs
  on the person's page, not on home.

The read's prompt today asks for a general insight, a focus and next steps.
Recommended additions to what it looks for, each cited:

- **Open loops:** a question or request from either person that got no
  reply. These make the best calls to action because the next step is
  obvious.
- **Things promised:** "I'll call the school Monday". Offer to track it as
  a follow-up, the same kind agreements from talks already get.
- **Dates:** birthdays, trips, appointments mentioned in the chat. Offer a
  reminder.
- **Thanks owed:** something the other person did that was never
  acknowledged.
- **A change in rhythm**, in plain words and with the counts Diadi already
  computes without the model: "You used to write most days; the last
  message was three weeks ago."

## Screen by screen

### Home

*Built in #50:* your people first, each with the status in words, what is
known, one line from Diadi's read (private, marked), and one action.

Next:

- **A "Today" strip above the list**, at most three items, each one action:
  an unanswered question, a follow-up that is due, a talk request waiting,
  a check-in not yet done, a talk starting soon. When there is nothing,
  show nothing; don't fill it.
- **Order people by what needs doing**, not only by status: open loops and
  waiting notes first, then pairs that need care, then the rest by recent
  contact.
- **"It's been a while"**: for someone important with no message in a long
  time, a gentle line and a suggested hello. Only for people the person
  has tagged or talked with, so home doesn't nag about every contact.
- **Replace "Plan a first talk"** as the default action for a new person
  with a message suggestion once those exist. A first talk is rarely the
  right first step with someone you just imported. *Built:* when Diadi has
  a message to suggest, the card's action is that message ("Reply to
  Dana"), with a call beside it only when one is needed, and people with something to
  answer come before the rest.

### Partners list

Today it is a list of names with a status. Recommended: the same line and
action as home, plus filters by tag (Family, Friend, ...) and "needs
attention". With no cap on people (#47) this list gets long; search and
filters matter more than they did at ten.

### A person's page

It has the most information and the least direction: status ring, insight,
growth path, journey, history, counts, all at once.

- **Lead with one card: "Next with Dana".** The single best action (reply
  to an open question, send a thank-you, follow up on an agreement, or
  have a talk), why, and the source. Everything else sits below it.
  *Built* for messages: the card shows the first suggestion, its reason,
  its sources and its draft, with "Write it" (and "Plan a call" when one
  is needed).
- **Explain "Too early to tell"** by saying what would change it: "After
  one talk and a check-in from each of you, Diadi can say how you two are
  doing." Right now it reads as a dead end for anyone who hasn't had a
  talk, which is everyone on day one.
- **Keep the two kinds of knowledge visibly apart:** "From your talks
  (you both see this)" and "From your chat (only you see this)".
- *Built in #49:* the relationship is filled in from the chat, marked as a
  guess, with "Looks right" and "Edit".
- **Dates and promises** found in the chat, each with "Remind me" or
  "Track this".

### Growth path, journey, chat history

- **Growth path:** each next step should offer two ways forward, "Send a
  message about this" and "Make this a talk", not only "Adopt this goal".
- **Journey** (the whole of it is open at the bottom of the person's page):
  after each talk, show what was agreed and whether it was done. That is
  the most honest sign of how a pair is doing and Diadi already has it.
- **Chat history:** it shows counts (who starts, reply times). Add one
  plain sentence about what changed lately, and keep the numbers as the
  evidence rather than the headline.

### Goals and events

- **Goals:** a goal with no talk and no activity should offer a next step
  ("Ask Bob for a talk about this" or "Send a message"), not just sit
  there.
  *Built:* someone with no open goal gets one proposed, from a call or chat
  that really happened, to accept, edit or dismiss (`core/goal_proposals.py`).
  It is private to one person until a call is planned about it.
- **Events:** include dates found in chats (once the read looks for them),
  marked as private to the person, next to scheduled talks.
  *Built:* Events is now Coming up (`core/coming_up.py`), with dates, calls,
  drifting measured against the pair's own rhythm, open threads and insights.

### Setting up a call

*Built in #49:* the relationship and the goal start filled in, each saying
where it came from.

Next: pre-fill the facilitator from the kind of goal (a decision gets the
decision catalyst, a hurt gets the empath) with the reason in one line;
suggest a duration from the goal; remember the person's name and usual
meeting link. All editable, all marked as suggestions.

### After a talk

The recap is where Diadi has the firmest ground: both people agreed to it.
Recommended calls to action, shown to both:

- "Send Bob a thank-you" with a draft built from the recap.
- Each agreement with an owner and "Remind me in a week".
- "Check in" as the main button until both have, since check-ins are what
  move the status off "Too early to tell".
- "Book the next talk" only when something was left open.

### Bringing people in

*Built in #47 and #48:* no cap; reading starts by itself and the progress
page shows it.

Next: after the import finishes, land on home with a one-time line, "Diadi
read 12 chats. Here's where to start," pointing at the two or three people
with something to act on. With forty people imported, the person needs
help choosing where to look first.

## Async conversation: suggesting the next message

### What it is

For a person with a kept chat, Diadi offers up to three short drafts of a
message to send next. Each one:

- has a **reason** in one line, with the messages it rests on ("Dana asked
  about Sunday on Tuesday and there's no reply");
- is **short and in the person's own voice** (their language, their usual
  length, no therapy vocabulary);
- can be **edited**, then **copied or opened in WhatsApp** on the person's
  own phone. Diadi never sends anything itself.

### What kinds of message

The research in `docs/diadi-async-messaging.md` points the same way
throughout: text is good for warmth and logistics and poor for working
things out. So the kinds of draft, in order of how often they should
appear:

1. **Reply to an open question or request.**
2. **Appreciation:** thanks for something specific they did.
3. **Follow-through:** "I booked the venue, like we said."
4. **Reaching out** after a long gap, tied to something real ("Saw this
   and thought of you" only if there is a "this").
5. **Repair opener:** after a tense exchange, a short message that
   acknowledges it and proposes talking live. Never the argument itself in
   text.
6. **Ask for a talk:** when the subject is a disagreement or a decision,
   the suggestion is to talk, with the goal filled in.

### What it must not do

- **No sending, scheduling or auto-replying.** The person sends.
- **No working out a conflict by text.** If the last messages are heated,
  Diadi suggests waiting and offers a talk, and says why.
- **No tactics.** Nothing designed to get a reaction, test the other
  person or win. Drafts are honest and plain.
- **No drafts from thin evidence.** Under a handful of recent messages, or
  when nothing is open, show nothing.
- **No guessing feelings.** "Dana seems upset" is not a fact; "Dana wrote
  'never mind'" is.
- **Nothing that could put someone at risk.** If a chat shows fear or
  control, Diadi should not coach either side by message; it should point
  to help. This needs its own careful design before any of this ships.

### Where it appears

- **The person's page:** the "Next with Dana" card leads with the best
  draft.
- **Home:** the action on a person's card becomes "Reply to Dana" or "Say
  thanks to Dana", opening the draft.
- **After a talk:** thank-you and follow-through drafts built from the
  recap, which both people already share.

### The decision this needs

The PRD (§2) says "no private coaching to one party", and the strategy doc
lists it as something Diadi does not do because it creates asymmetry.
Drafting messages for one person from a private read of the other person's
words is private coaching by any plain reading. The chat read (the
insight, the growth path) already leans on that line; message drafts cross
it.

**Kris chose option 1 on 2026-12-18.** The rule is rewritten in the PRD
(section 2.1) and the strategy doc, and the "must not" list above is
enforced in the prompt and again in code (`_draft_rules` in
`core/chat_analysis.py`). Since 2026-12-19 so is being specific: goals and
drafts that would fit any two people are dropped (`core/personal.py`).
The three options, as they were put:

1. **Change the rule on purpose.** Say that helping one person show up
   better (reply, thank, follow through, propose a talk) is allowed, and
   helping one person win is not. Write that into the PRD so the line is
   clear. This is my recommendation: it matches what Kris asked for and
   what the research supports, and the "must not" list above is the new
   line.
2. **Symmetric only.** Drafts come only from what both people share (talk
   recaps, agreements, follow-ups), never from the private chat read.
   Safe under today's PRD, much less useful: no "reply to the open
   question".
3. **Not now.** Keep insights, skip drafts.

The open legal question applies here with more weight: drafts use the
other person's messages more directly than a summary does. It should be
answered before this is built, not after.

### How to build it, in order

All four steps are built (2026-12-18). Step 2 and step 3 shipped together:
a suggestion is the finding (the reason, cited) and the draft in one card.
`DIADI_MESSAGE_DRAFTS=off` turns the drafts off and leaves the read.

1. **Keep chats current.** Receive new messages through the WhatsApp
   webhook for people already brought in, and re-read on a short delay
   (the read is already limited to once every ten minutes per chat and
   three at a time). Without this, "there's no reply" is often wrong
   because the reply came after the last sync, and a wrong nudge costs
   more trust than no nudge.
2. **Open loops and thanks, as insights only.** Extend the read to find
   them, cited, and show them on home and the person's page with the
   action "Open the chat". No drafts yet. This tests whether the findings
   are right before Diadi writes anything on top of them.
3. **Drafts**, behind their own switch, starting with reply, appreciation
   and follow-through. Repair openers last, after the safety design.
4. **Close the loop honestly:** when the next sync shows the person wrote,
   mark the suggestion done. Don't claim the message helped; Diadi can't
   know that.

## What to measure

Counts, not scores, and only about the person's own actions:

- how many suggestions were acted on, dismissed or ignored;
- how many open loops were closed within a few days;
- how many people have had a first talk, and a first check-in from both;
- how often a pre-filled field was kept, edited or cleared (this says
  whether the guesses are good).

Dismissals matter most. A suggestion dismissed as "not right" should be
asked why in one tap (wrong, not now, not Diadi's business), and the last
answer should make Diadi quieter for that person.

*Built:* "Not this" asks why in one tap; "not Diadi's business" stops
suggestions for that person until they ask for them again. Copies, opens
in WhatsApp and dismissals are counted per suggestion
(`GET /chats/suggestion-counts`); nothing else on this list is measured
yet.

## Open questions for Kris

1. ~~Message drafts and the "no private coaching" rule: option 1, 2 or 3
   above?~~ Answered 2026-12-18: option 1.
2. ~~Navigation: the round button in the middle still says "New Talk". If
   talks are no longer the centre, should it become "Add someone", a menu
   (message, talk, add), or go?~~ Answered 2026-12-18: two buttons, Call
   and Write.
3. Should the other person ever learn that Diadi read the chat? Today they
   are not told unless invited to a talk. This is part of the legal
   question, and it also bears on trust if they join later and find out.
4. Is there a group of people (work contacts, say) for whom chat reading
   should be off by default?
