# The health model

One model says how things stand with each person. It rests on messages
first; calls are rare and add evidence when they happen. The code is
`core/health.py`. The older page on the calls' part is
`docs/diadi-relationship-health.md`.

## What you get for each person

- **A status**, in words, never a percentage.
- **One plain reason**, such as "It's been 3 weeks since you were in touch;
  you usually are every few days."
- **The signs behind it**, each with the messages it rests on: what's off
  first, then what's going well, whatever the status. A tense exchange not
  settled doesn't hide "Warm words both ways lately".
- **Drifting**, when the silence is unusual for the two of you. Coming up
  uses the same answer.

Home's "Worth a look" also lists a tense exchange that isn't settled, with
this status and that reason (`core/coming_up.py`), above who it has only been
quiet with. Not for someone who may be at risk (below), by the chat or by what Diadi
heard on a call, nor while suggestions are muted, a call is planned or the chat
isn't kept up to date. Other signs that mean Needs care have no card there.

Only the person who added someone sees their status. The other person never
sees it, or that it exists.

## The five statuses

| Status | When |
| --- | --- |
| Flourishing | Warm words both ways, both of you write and start, in touch as often as usual, a plan made and kept, nothing left open. All of them. |
| Steady | Nothing is off, and not all of the above. |
| Needs care | One sign is off (list below). |
| Strained | An argument still going (with the tense messages cited), two separate tense exchanges not settled, one followed by silence or one-sided contact, or calls that went badly. |
| Too early to tell | Barely any chat (fewer than 12 messages or 3 days in touch), or a chat Diadi hasn't read yet, and no calls to go on. Only the read looks for someone at risk, so counting alone never gives a status. |

Messages are counted once each, also where the phone and an export both hold
one, so these counts match what the chat page says is kept.

Signs that mean **Needs care**:

- silent for longer than is usual for you two
- one of you does nearly all the writing, or nearly all the starting
- one tense exchange not settled in the chat
- their message waiting 3 days or more, or your last messages unanswered
- something raised 14 days ago or more and still open
- two plans fell through and none happened
- a concern from your calls

## When someone may not be safe

Where the chat suggests someone may not be safe, Diadi gives **no status** and
suggests nothing, as it already does for messages and insights. That isn't
nothing to see: it comes first (Kris, 2026-12-31).

- **"Needs a look"** stands where the status would. It may be the reader or the
  other person who isn't safe, and the other person may be the danger, so the
  words fit either, blame nobody and say little to someone glancing at the
  screen. A solid dark green, never red.
- **On People** they come before Strained, and the line at the top names them
  first. The card offers only their page.
- **On Home** they have one card, above today's things too (`core/feed.py`). It
  offers only their page: no Write, no Call and no words to send. Several of
  them go by name, since Diadi doesn't rank who is in more danger. One that
  comes while Home is open goes on top at once, and each part of Home (Today,
  Waiting for you) has them first too. Turning suggestions off for someone
  doesn't turn this off. A page left open since before there was such a card
  would take it for an unanswered message, so the server sends it only to a page
  that says it can show one (`X-Diadi-Shows`).
- **On their page**, under the reason, are the messages that raised it with the
  ones around them, folded until opened. They are the ones the second model
  names in its answer (`raised_by`, kept encrypted with the read, at most 12).
  They are shown whole and as written, also where they touch on health or
  anything else `core/keep_rules.py` keeps out of what Diadi shows. This is the
  one exception to that filter (Kris, 2026-12-31): what someone wrote is often
  the sign itself, and nobody can judge it unseen. Only here (`raised_quotes`),
  and Diadi adds nothing of its own: no focus, summary, moment or goal from the
  same read, no guess at who the two are, and no draft in Write. Browsers are
  told not to keep the answer. A mark that only the reading
  model made has none, and the page says that it can't tell which they were. A
  mark from before these were kept is read once more, by itself and only once
  (`chat_analysis._unexplained`), so that it can say. When that read fails it is
  tried three times in all.
- **"Clear this: nobody is at risk"** is there as before, and puts them back in
  the usual order. It is about what was on the page: when the chat was read
  again since, it is refused and the page shows the newer read first, so
  that one is never cleared unseen. A newer message makes Diadi look at
  the whole chat again, and it may say it again about the same ones.
- **Nowhere else.** The cards are made for `GET /coming-up` alone
  (`app/coming_up_routes.py`), so the weekly note, which goes by email, and
  Write never have them. Nothing goes to a call, a notification or a page the
  other person sees.

A concern heard on a call is handled on that call and changes none of this.

## Good signs, and a phone call

Good signs are listed under any status, after the concerns, and decide
nothing. One of them, "You disagreed, then sorted it out.", is a tense
exchange the read saw settled later in the chat (lately, all of it, citing
its messages). It is credit only: Flourishing never asks for one, and it lifts
no status. Marking it as not right stops that tense moment counting.

**A phone call.** When it's been quieter than usual for the two of you, or a
tense exchange wasn't settled, Write offers "Give them a ring" beside "Open
in WhatsApp" (`health.ring`): an ordinary phone call from your own phone,
with no invite, recording or Diadi. Only when Diadi has their number, and
never where someone may be at risk or suggestions are muted.

## What goes in

| Input | Where it comes from |
| --- | --- |
| Warmth and tone | The read of the chat: warm and tense moments, each citing messages |
| Two-way contact | Counted: who writes and who starts, over the last 90 days of contact (at least 40 messages) |
| Rhythm | Counted: the gaps between days in touch, against that person's own usual gap |
| Plans made and kept | The read: a plan counts as kept or dropped only when a later message shows it |
| Things left unresolved | The read ("still open" points, tense moments not settled) and counted (a message waiting) |
| Files and reactions | A photo, voice note or other file is a message. An emoji reaction is contact and answers the message it is on: it can end a silence or a wait, and is never read as warm or tense (`core/chat_reactions.py`) |
| Calls | `core/relationship_health.py`, from finished calls both agreed Diadi may remember. Never required |

**Rhythm is each pair's own.** Drifting means the silence is over twice the
usual gap and past the long gaps you two normally have. Three weeks is a
long time for people who write daily and nothing for people who write
monthly. It needs six days in touch to know a rhythm.

**Slowing down is a note, not a concern.** A few longer gaps than before
are said in the reasons and rule out Flourishing; they don't make it Needs
care. (On Kris's real chats the first version did, for two family members
in touch every few days. That was too jumpy.)

**Claims about now need a current chat.** "You haven't written" is only
said of a chat kept up to date from the phone. A chat from an export gets a
status as of its last message, and says so.

## One read

Each chat is read once by the AI, when it is brought in or changes: one call
per chat (`core/chat_analysis.py`). That one answer feeds the status, the
insights on the person's page (#71), Keep in mind, the dates and Coming up
(#72). The wreaths (#73) draw the status.

**One bar.** A chat with fewer than 12 messages or 3 days in touch gets no
status from it, and what the read says about the two isn't shown or used
either: the insight, focus, summary, next steps, proposed goal, moments and the
guess at who they are to each other. The person's page says once that it is too
early to say more. The chat is still read, since only the read notices that
someone may be at risk, and that is handled the same below the bar. Keep in
mind, dates and suggested messages are not held to it: each shows the message
it rests on, and drafts already need six. The read stays kept and shows once
there is enough.

The status itself is worked out in code each time it is shown, from the kept
read and from who wrote when. A silence or a waiting message shows up
without asking the AI again.

## A day on Home's graph

Home's graph colours each day by how things stood with the people you were in
touch with that day, on average. Diadi has no tone for every message, so it
uses this same status, worked out again by the same rules from only what had
happened by that day (`as_of`): an argument settled later was not settled yet,
a plan kept later not kept yet. Everyone weighs the same, and halfway between
two statuses is the one that asks for more care (`core/activity.py`).

No extra AI call is made, so it knows only what the read cites:

- Days before the oldest message the read saw have no colour, and neither do
  days when it was too early to tell.
- Someone who may be at risk is left out, as everywhere.
- Something that was raised and has since been settled leaves no mark on the
  days between, and only the few moments the read cites count.
- A tense exchange colours the days after it until it's settled or passed, as
  it does the status.

## What the AI may and may not decide

The AI finds moments and plans. Code decides the status, by the rules
above, so the same evidence always gives the same answer.

Checks in code on everything the AI returns:

- Every point cites real messages. One that doesn't is dropped.
- "Settled", "kept" and "fell through" need a later message cited, and for
  a plan one within 30 days of making it. Without one the moment stays
  unsettled and the plan's outcome unknown.
- **The health filter from #71 applies.** A moment or plan that touches
  health, sexuality, religion, politics, crime, immigration, money trouble
  or something told in confidence is not evidence at all.
- **The at-risk rule from #71 applies.** No status, no nudges. Once a read
  says so, it stands until you say nobody is at risk, on that person's page.
  Later reads that don't see it change nothing, because two reads can differ
  and models get switched. The messages you cleared can't bring it back; a
  read with a newer message in it can.
- **"An argument still going" needs proof.** The AI's yes cites nothing, so it
  counts only beside a tense message at the very end of the chat, and for
  three days. Alone it never changes the status.
- **One argument is one exchange**, however many of its messages are cited:
  tense moments within a day of each other count once.
- **Teasing isn't tension.** A "tense" moment where someone laughs, in it or
  just after, is dropped, unless the argument is still going.
- **Tension that the filter leaves out** is never shown or weighed, but Diadi
  then doesn't say that nothing is left hanging, and doesn't say Flourishing.
- A message in a script the word lists don't cover is not evidence.
- The AI's own sentences never reach the status: every reason has a fixed
  wording, with the messages beside it.
- Insights and points under Keep in mind are the AI's sentences. One that
  names a person, a place or a day that isn't in the cited messages or the
  few around them is dropped, as are labels, unnamed feelings and numbers.

What code can't check, and may be wrong:

- Whether a message is really warm or tense. Sarcasm and teasing can be
  misread, in any language.
- Whether the later message cited really shows a plan happened.
- Anything outside the last 400 messages or 40,000 characters, which is all
  one read sees.
- A detail added in plain words ("after work", "for her birthday") with no
  name or number in it. That is why the messages are shown beside the point.
- The word lists behind the filters are English, with the commonest words in
  Spanish, Portuguese, French, German, Italian and Dutch. Other languages in
  the Latin alphabet rest on the AI's own mark.

A run on real chats (2026-12-19, production model, two reads) showed both
limits: in about a third of chats the AI added a detail the cited message
doesn't contain, and two statuses differed between the reads. Decided
2026-12-20:

- The read is now asked for the same answer each time (temperature 0). This
  has not been run on real chats again yet.
- The messages behind each sign are always shown on the person's page, so a
  wrong reading can be seen for what it is.
- The status goes to Kris only until a second run on real chats shows the
  reads agree. Nobody else gets it before then.

## "This doesn't look right"

On the person's page (and under "Why" beside the message being written):

- **A reason that cites messages** (tone, a disagreement sorted out, plans) stops counting. The status is
  worked out again without those moments, and the page says so, with Undo. It
  is kept per message cited: a later read resting on the same messages stays
  uncounted, one that finds newer messages counts again.
- **The status word, or a reason that cites nothing** (rhythm, who writes,
  something waiting, calls) is only noted. It changes nothing, and the page
  says that.
- **The insight** goes from everywhere it shows (the person's page, People,
  Coming up) and stays gone when a later read rests on the same messages or
  words it the same way. Undo is offered until you leave the page.
- **Never where someone may be at risk.** There is no status or insight to
  mark, the server refuses, and nothing marked earlier changes that.

Only the person who marks it ever sees that they did. The marks are deleted
with the chat. Nobody at Diadi has a screen for them.

## A chat in a language Diadi can't check

The filters cover seven languages: English, and the commonest words in
Spanish, Portuguese, French, German, Italian and Dutch. When most of a chat is
in another, Diadi gives no status ("Can't check yet") and says why, and holds back the insight,
summary, next steps, goal, moments and the guess at who they are to each
other, as for a chat below the bar. The
at-risk handling is as for any chat.

- **Another script** (Cyrillic, Arabic, Chinese and so on): checked in code
  whenever the chat is shown, over the latest 400 messages, those with words.
- **Another language in the Latin alphabet:** only the AI's own yes or no from
  its read. No answer counts as covered. Chats already read are not read again
  for this, so they count as covered until they next change.

Not checked in practice: no paid run was made, so whether the AI marks such
chats correctly, or marks a covered one by mistake, is not known. Mixed chats
near half and half may fall either way. Sign-offs, labels and suggested goals
are still checked in English only.

## Who sees what

- **You:** the status above, for each person you added.
- **The other person:** only what your finished calls show, on their invite
  link, as before. Nothing from your messages reaches it. From calls alone
  the status is never Flourishing.

## Cost of reading again

Shipping this changes what the AI is asked, so every kept chat is read again
once: one AI call per chat. At most about 12,000 words in and 3,000 out per
chat, started when you next open Home, People or the person's page. Until
then they show as Too early to tell. After that a chat is read again only when it changes, at most once
every ten minutes. Showing a status costs no AI call.

## Keeping every screen current

A status is worked out again on every request, so the server never holds a
stale one; the screens could. People (with the wreaths), a person's page and
Home (Coming up and its graph) now find out by themselves when it may have changed.
Every few seconds the web app asks `GET /people/changes` for a short mark of
what the statuses rest on: each person's row, how many messages are kept and
the newest, the import, where the read stands, WhatsApp calls received, your
calls, and the hour (a silence becomes drifting as time passes). When the
mark moves, they all fetch again together, so no screen shows a status
another has moved on from. The mark opens no message, asks no AI and starts
no read; screens fetching again never add a read either: the ten-minute
limit above holds whoever asks.

## Switches

`DIADI_CHAT_ANALYSIS=off` turns the read off, and this status with it: only
the calls count then. `DIADI_CHAT_IMPORT=off` turns off bringing chats in.

## Open

- **The legal read on analysing the other person's messages is Kris's and
  still open.** It covers this status as much as the insights: the status
  is made from both people's messages, for one of them. Deploy was first to
  wait on it; Kris asked for the deploy later on 2026-12-20.
- The thresholds are reasoned defaults, not validated cut-offs.
