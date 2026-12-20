# The health model

One model says how things stand with each person. It rests on messages
first; calls are rare and add evidence when they happen. The code is
`core/health.py`. The older page on the calls' part is
`docs/diadi-relationship-health.md`.

## What you get for each person

- **A status**, in words, never a percentage.
- **One plain reason**, such as "It's been 3 weeks since you were in touch;
  you usually are every few days."
- **The signs behind it**, each with the messages it rests on.
- **Drifting**, when the silence is unusual for the two of you. Coming up
  uses the same answer.

Only the person who added someone sees their status. The other person never
sees it, or that it exists.

## The five statuses

| Status | When |
| --- | --- |
| Flourishing | Warm words both ways, both of you write and start, in touch as often as usual, a plan made and kept, nothing left open. All of them. |
| Steady | Nothing is off, and not all of the above. |
| Needs care | One sign is off (list below). |
| Strained | An argument still going, two tense exchanges not settled, one followed by silence or one-sided contact, or calls that went badly. |
| Too early to tell | Barely any chat: fewer than 12 messages or 3 days in touch, and no calls to go on. |

Signs that mean **Needs care**:

- silent for longer than is usual for you two
- one of you does nearly all the writing, or nearly all the starting
- one tense exchange not settled in the chat
- their message waiting 3 days or more, or your last messages unanswered
- something raised 14 days ago or more and still open
- two plans fell through and none happened
- a concern from your calls

Where the chat suggests someone may not be safe, Diadi gives **no status**
and suggests nothing, as it already does for messages and insights.

## What goes in

| Input | Where it comes from |
| --- | --- |
| Warmth and tone | The read of the chat: warm and tense moments, each citing messages |
| Two-way contact | Counted: who writes and who starts, over the last 90 days of contact (at least 40 messages) |
| Rhythm | Counted: the gaps between days in touch, against that person's own usual gap |
| Plans made and kept | The read: a plan counts as kept or dropped only when a later message shows it |
| Things left unresolved | The read ("still open" points, tense moments not settled) and counted (a message waiting) |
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

The status itself is worked out in code each time it is shown, from the kept
read and from who wrote when. A silence or a waiting message shows up
without asking the AI again.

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
- **The at-risk rule from #71 applies.** No status, no nudges.
- The AI's sentence is shown only when it says what was said. A label, a
  feeling the person didn't name, a link or a number not in the messages
  drops the sentence; the reason then reads from a fixed wording.

What code can't check, and may be wrong:

- Whether a message is really warm or tense. Sarcasm and teasing can be
  misread, in any language.
- Whether the later message cited really shows a plan happened.
- Anything outside the last 400 messages or 40,000 characters, which is all
  one read sees.
- The word lists behind the filters are English.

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

## Who sees what

- **You:** the status above, for each person you added.
- **The other person:** only what your finished calls show, on their invite
  link, as before. Nothing from your messages reaches it. From calls alone
  the status is never Flourishing.

## Cost of reading again

Shipping this changes what the AI is asked, so every kept chat is read again
once: one AI call per chat. At most about 12,000 words in and 3,000 out per
chat. After that a chat is read again only when it changes, at most once
every ten minutes. Showing a status costs no AI call.

## Switches

`DIADI_CHAT_ANALYSIS=off` turns the read off, and this status with it: only
the calls count then. `DIADI_CHAT_IMPORT=off` turns off bringing chats in.

## Open

- **Deploy waits on the legal read** (decided 2026-12-20).
- **The legal read on analysing the other person's messages is Kris's and
  still open.** It covers this status as much as the insights: the status
  is made from both people's messages, for one of them.
- The thresholds are reasoned defaults, not validated cut-offs.
