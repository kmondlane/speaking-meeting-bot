# Diadi PRD

Version: 1.2
Date: 2026-12-18
Status: Consolidated; sections 4.1, 4.4, 5.2, 5.3, 7.1, 8 and 10 rewritten
around people instead of sessions (1.1). Sections 1 and 3 rewritten around
relationship health, with mediation as the tool for harder conversations
(1.2; what was decided on 2026-12-19 and what is still open are in
section 13)

**Words used here.** A *person* is someone you have in Diadi. A *call* is the
live event Diadi facilitates (older sections say "session" or "talk"). A
*message* is something you send yourself, from your own WhatsApp.
*Relationship health* means how things are between you and one person, and
what you do to keep it good. It is never a score, and it has nothing to do
with medical health, which Diadi doesn't read or keep (4.1). *Mediation* is
what a call is for: a neutral facilitator joins the two of you for a
conversation that is hard to have alone. Diadi is not a professional or legal
mediator, and the app says "facilitator" and "call".

## Document Purpose

This PRD defines **WHAT** Diadi builds for Alpha. It is the authoritative source for:
- Feature scope and phasing (what's in vs out)
- Functional requirements and acceptance criteria
- User flows and screen inventory
- Data models and state definitions
- Success metrics and quality gates

**Audience:** Product managers, designers, QA engineers
**Related:** [DIADI_STRATEGY.md](DIADI_STRATEGY.md) (why), [DIADI_TECHNICAL_SPEC.md](DIADI_TECHNICAL_SPEC.md) (how)

---

## Table of Contents
1. Executive Summary
2. Strategy Alignment and Constraints
3. Target Users and Jobs
4. Scope and Phasing
5. Experience Architecture
6. Screen Inventory and Coherence Decisions
7. Functional Requirements (Alpha)
8. Data Model and State
9. Real-Time Events and Intervention Logic
10. Analytics and Success Metrics
11. Non-Functional Requirements
12. Backend Requirements Summary
13. Open Questions and Risks

---

## 1. Executive Summary

Diadi helps you look after the relationships that matter to you: a partner,
a co-parent, family, friends, the people you work with. For each person you
bring in, it shows where things stand and one good next step. Most steps are
small: a reply, a thank-you, following through, getting back in touch. When a
conversation is harder than that (a disagreement, a decision for two, a
serious apology, something that keeps being put off), Diadi joins the two of
you on a call as a neutral facilitator.

Until version 1.2 this section read: "Diadi is the AI that helps two people
have the conversations they are avoiding." That is still what a call is for.
It is no longer the whole product, because most of what keeps a relationship
in good shape happens between hard conversations, and the first step
shouldn't need the other person's agreement.

What doesn't change: Diadi serves the relationship, not either individual. In
a call it intervenes rarely, with the same information visible to both.

**Three things Diadi does, from everyday to hard:**

| | Keep up | Write | Call (mediation) |
|---|---|---|---|
| **When** | All the time | When there is something to say | When writing won't do |
| **What it is** | A page for each person: last contact, what to remember, dates, goals, follow-ups | A message Diadi helps with; you send it yourself | A call with a neutral AI facilitator, a summary and what you agreed |
| **Who is involved** | You | You | Both of you, with consent |
| **Section** | 4.1 People | 4.1 Write | 4.1 Call, 7.2 to 7.7 |

**Alpha scope:**
- People, their pages, goals and follow-ups
- Suggested messages and help writing one; Diadi never sends
- Two-person facilitated calls, with visual feedback and minimal interventions
- Meeting platform integration (Zoom, Meet, Teams) via MeetingBaas
- Session-only memory by default
- Web app that works on desktop and mobile

**Alpha success criteria (calls).** These measure the call only. A measure for
the rest is proposed, not decided ([DIADI_STRATEGY.md](DIADI_STRATEGY.md),
section 10.1):
- >= 80% of pairs rate the session 4/5 or higher
- < 3 interventions per 30 minutes
- Talk balance within 40/60 to 60/40 for at least 60% of the session
- Consent completion rate >= 85% of invited partners

---

## 2. Strategy Alignment and Constraints

**Values (priority order):** Safe, Respectful, Healthy, Culturally Aware, Constructive.

**Constraints:**
- Serve the relationship, not either individual
- Private coaching for one person is allowed when it helps them show up
  better for the relationship; never to help one person win (changed
  2026-12-18, see 2.1; this line used to read "No private coaching to one
  party")
- No hidden AI presence in a talk, and no report about one person given to
  the other
- Relationship health is described in words, with reasons, never as a score
  or a ranking of people (docs/diadi-relationship-health.md)
- A call is offered for a harder conversation, not pushed. Most steps are a
  message (5.3)
- Session-only data by default
- Minimal intervention, visual first, voice only when necessary
- Do not present as therapy or crisis support

### 2.1 Private coaching between talks (changed 2026-12-18)

Kris, 2026-12-18: "Change the rule so you can do async private coaching."

Until then the rule was "No private coaching to one party", because coaching
one side creates asymmetry. The rule now draws the line somewhere else:

**Allowed: helping one person show up better.** Answer something left
open, say thanks, follow through on what they said they'd do, reach out
after a gap, own their part after a tense moment, ask for a talk, get ready
for a talk. Diadi may read that person's own chat with the other (if they
brought it in) to do it, and only they see the result.

**Not allowed: helping one person win.** No tactics, nothing written to get
a reaction, to test the other person, to make them feel guilty or jealous,
or to manage them. No working out a disagreement by text: when the subject
is a disagreement or a decision for two, Diadi's suggestion is a talk.

What keeps it on the right side of the line:

- **Diadi never sends.** It drafts; the person edits and sends from their
  own WhatsApp. No scheduling, no auto-reply.
- **Sourced or silent.** A suggestion made from a chat cites the messages it
  rests on. From a handful of messages, or when nothing is open, Diadi
  suggests nothing.
- **Personal or silent.** A suggested message or goal names something real
  from the chat (a plan, a place, a person, a date) and is worded the way
  the person writes to that someone. When what they want to say would fit
  anyone and the chat gives nothing to make it specific, Diadi says so and
  asks. It must not fill the gap with a made-up detail or anyone's health, and
  the person's own notes are never sent to the model.
- **What was said, not what someone feels.** No guessing feelings, no
  diagnoses or labels, no scores.
- **Safety first.** When a chat or a request shows someone afraid,
  threatened, controlled, hurt or at risk, Diadi suggests no messages and
  points to people who can help. It is not a crisis service.
- **The pair's status stays symmetric.** Private coaching never feeds the
  health status both people see, which still comes only from talks and
  check-ins.
- **In a talk nothing changes.** The facilitator serves both people, with
  the same information visible to both, and never carries one person's
  private preparation or coaching into the room.
- **The person is in charge of it.** Any suggestion can be dismissed with a
  reason; "not Diadi's business" stops suggestions for that person.
  `DIADI_MESSAGE_DRAFTS=off` turns suggested messages off for the whole
  deployment.

Still open: the legal question about analysing the other person's messages
(docs/diadi-first-run.md, "Still open"). Drafts use those messages more
directly than a summary does.

---

## 3. Target Users and Jobs

**Who it is for.** Someone with a few relationships they want to keep in good
shape, and who will put a little effort into it. Not only someone in the
middle of a conflict.

**Relationship types.** The five the product already names when you add a
person or Diadi reads a chat (`RELATIONSHIP_TAGS`, `core/chat_analysis.py`).
A person can also be described in the user's own words.

| Type | Who | A call is typically for |
|---|---|---|
| Life Partner | Spouse or partner | A recurring disagreement, a decision for two |
| Co-Parent | Someone you raise children with, together or apart | Arrangements and decisions about the children |
| Family | Parent, adult child, sibling, other relatives | Something long unsaid, getting back in touch after a gap |
| Friend | Close friends | Clearing the air after a falling-out |
| Professional | Co-founder, colleague, manager or report, mentor | A disagreement about direction, feedback that is hard to give |

The right-hand column gives examples, not rules: any type can have any kind
of conversation. Version 1.1 listed four personas, all at the hard end
(couples in conflict, parent and adult child, co-founders, close professional
partners). They are still served, by the call. Friend and Co-Parent are new
to this list but not to the product.

**Jobs to be done, everyday:**
- See where things stand with someone without rereading the whole chat
- Remember what matters to them, and the dates they mentioned
- Answer what was left open, say thanks, follow through on what I said I'd do
- Get back in touch after a gap
- Keep a goal of my own for a relationship

**Jobs to be done, in a harder conversation (the call):**
- Set a shared goal for a difficult conversation
- Keep turn-taking fair and visible
- De-escalate tension when it rises
- Capture agreements and action items

---

## 4. Scope and Phasing

### 4.1 Alpha (P0)

The product starts from a person, not from a call. Writing to them is the
default next step. Diadi suggests a call only when one is needed (5.3).

**People**
- Add someone by hand, from WhatsApp, from an exported chat, or by planning a
  call with them. A person exists in Diadi with or without a call
- A page for each person: last contact, what to follow up, the next step,
  goals, and the story so far
- How things stand with them, in words and with one plain reason, never a
  score: Flourishing, Steady, Needs care, Strained, or Too early to tell.
  Private to you. It comes from the chat you brought in first, and from
  calls when there are any (docs/diadi-health-model.md). Draft, not shipped;
  the legal question below applies to it
- What the person you invite sees is narrower: the status of your calls
  together, the same for both of you, only from calls you both agreed Diadi
  may remember
- What Diadi reads in a chat you brought in, shown only to you, with the
  messages each point rests on

- "Keep in mind": what is worth remembering about them, from their own
  messages in a chat you brought in (each with its source, and any can be put
  away) and from notes you write. Private to you, and never brought into a
  call. It includes dates either of you mentioned, the soonest first, once a
  message makes the day plain; one that has passed goes, unless it comes round
  every year. Nothing about health is taken from the chat until the legal
  question about analysing the other person's messages is answered
- "Getting on with" them, in the same section: what went down well, what
  bothered them, how they like to be in touch and what was left open, each
  with the message it rests on. For being considerate, never for winning
- What Diadi says there keeps to what was said: no labels, no guessed feelings,
  nothing about health, sexuality, religion, politics, crime, immigration or
  money trouble, and nothing told in confidence (`core/keep_rules.py`).
  One exception, on that person's page alone: where the chat suggests someone may
  not be safe, the messages that raised it are shown as they were written, folded
  until opened (`docs/diadi-health-model.md`, "When someone may not be safe")
- Links you save about them, next to your notes. Private, encrypted, and never
  opened or read by Diadi

**Write**
- One section: your message, where Diadi can help with the words, with the
  suggested messages it can start from in it, each with its source
- A message that answers one of theirs is a reply: their message is shown above
  it, and goes along as a quote when you copy it or open WhatsApp
- A check on how a draft might land
- "Open in WhatsApp" opens your chat with them, with the message written. When
  Diadi doesn't know their number, you choose the chat in WhatsApp
- When it's been quiet, or after a tense exchange, "Give them a ring" sits
  beside it: an ordinary phone call from your own phone, with no invite,
  recording or facilitator. Only when Diadi has their number; never where
  someone may be at risk or suggestions are muted
- Diadi never sends. You send from your own WhatsApp

**WhatsApp calls**
- When someone whose chat you brought in calls you on WhatsApp, it goes on your
  Journey with them, for you alone. Diadi can't see calls you make, or whether
  a call was answered

**Call**
- Plan a call: person, goal, time and meeting link (Zoom, Meet or Teams)
- Invite that says the call is facilitated and what that means; both people
  consent before it starts
- Private preparation for each person
- Live facilitation: talk balance, timer, few interventions, visual first
- Either person can pause the facilitator; it returns only when both agree
- Summary, agreements and a private check-in for each person

**Between calls**
- Follow-ups on what was agreed, seen by both
- Asking the other person for a call

**Goals**
- A goal is private to one person until they bring it into a call (8.3)
- Add a goal of your own with someone, without planning a call

### 4.2 Alpha Stretch (P1)
- Facilitator parameter tuning
- Escalation detection and grounding exercises
- Full transcript with AI annotations
- Strategic Intent and Emotional Pulse steps in wizard (optional)
- Limited artifact upload and export

### 4.3 Beta (P2)
- Simulated dialogue, as part of preparing for a call
- Cross-session memory (opt-in)
- Native Diadi video chat
- Watch complications
- Translation

### 4.4 Out of Scope for Alpha
- Group calls (3 or more people, besides Diadi)
- Therapy replacement, diagnosis or crisis support
- Helping one person win: tactics, pressure, or working out how to get a
  reaction. Private help to show up better is in scope (2.1)
- Sending messages for someone: no auto-reply, no scheduled sending
- Settling a disagreement by message. Diadi suggests a call for that
- A score for a relationship, a ranking of people, or a prediction about them
- A report on one person for the other
- A contact manager. Diadi keeps the people you chose to bring in and what
  helps the two of you; it doesn't collect your address book, and removing a
  person removes their chat and Diadi's reading of it
- Sharing a goal with the other person in any way except a call

---

## 5. Experience Architecture

### 5.1 Surfaces
- Diadi web app: session setup, live facilitation room, post-session recap
- Meeting platform: Zoom/Meet/Teams call where the facilitator bot joins
- Mobile responsive views for all primary flows

### 5.2 Navigation

Two things to start, then the places to go. The same items are on both
sizes of screen.

**Start:**
- Write: write to someone
- Call: plan a call with someone

**Places:**
- Home: a feed of what is coming up, across everyone, most pressing first:
  planned calls, birthdays and plans, people it has been quiet with for longer
  than is usual for the two of you, open threads and new insights. A row above
  it leads to each area by itself, at its own address: Today, Waiting for you,
  Next 7 days, New from your chats, Worth a look and Later
  (/hub?area=waiting-for-you). Above the row, a small graph of
  the days you were in touch in the past 90 days, which opens to a day at a
  time; with no days yet, the graph comes after the feed. Only you see it. (Coming up was a
  place of its own until 2026-12-21; /coming-up leads to Home)
- People: everyone you have in Diadi, how things stand at a glance (the
  wreaths) and the next step with each. This was Home until 2026-12-21
  (called "Partners" until 2026-12-19; the address is still /partners)
- Goals: your goals, and the calls they were brought into
- Account: sign-in, WhatsApp, notifications and privacy

Calls have no place of their own in the navigation. They are reached from the
person they were with, from what is coming up, and from "All your calls" on Home.

### 5.3 Primary User Journeys
A. Bring in a person (by hand, from WhatsApp, or from an exported chat)
B. Open their page and see where things stand and one next step
C. Take the step by message: pick or write a draft, edit it, send it yourself
D. Take the step by call: plan, invite, consent, prepare, call, check in
E. Follow through on what was agreed, then back to B
F. Be invited: read what a facilitated call is, accept or decline, join, and
   keep the call on an account if you want to

**High level flow:**
```
                        +-> [Write] -> [Send it yourself] ------------+
[Home] -> [Person] ->  -|                                             |-> [Follow through] -> [Person]
                        +-> [Plan a call] -> [Consent] -> [Call]      |
                                 -> [Summary + check-in] -------------+
```

Writing is the default (Kris, 2026-12-18: a lot of what Diadi pushed to a
call "should be messages"). A call is suggested only when:
- the read of the chat says a step or a goal needs the two of them talking: a
  disagreement still open, a hard decision for both, a serious apology, bad
  news; or the last exchange is an argument still going
- the suggested message is itself about mending an argument or asking to talk
- what someone asks for help writing goes better out loud, and Diadi says why

Everywhere else a call is there when the person wants one (the navigation, a
link on the person's page, a goal they keep) but isn't put in front of them.
When the chat shows that someone may be at risk, Diadi recommends neither.

Diadi has to be useful to someone who never has a call. Two things do need
one: the status of the pair, and anything both people see.

---

## 6. Screen Inventory and Coherence Decisions

### 6.1 Screen Inventory by Folder (actual files)
- docs/Diadi screens/hub (2)
- docs/Diadi screens/navigation (4)
- docs/Diadi screens/partner invitation (6)
- docs/Diadi screens/session creation (15)
- docs/Diadi screens/active session (diadi) (11)
- docs/Diadi screens/active session (zoom_meet) (6)
- docs/Diadi screens/interventions (21)
- docs/Diadi screens/session detail/pre-session (6)
- docs/Diadi screens/session detail/during-session (1)
- docs/Diadi screens/session detail/post-session (9)
- docs/Diadi screens/partner profiles (5)
- docs/Diadi screens/user profile (2)
- docs/Diadi screens/complications (7)

### 6.2 Coherence Decisions
- Product name is Diadi. Use "Talk" as a section label only, not as the brand.
- "Facilitator" is the system role. "Neutral Mediator", "Deep Empath", and "Decision Catalyst" are persona labels.
- External meeting platform is the alpha default. "Diadi Video Chat" is marked "Coming soon" until a native video provider is implemented.
- Add a meeting link input when External Platform is selected. The backend requires meeting_url for /bots.
- Deep Prep screens are Beta. In alpha, show a disabled or hidden entry point.
- Dyad health, AI recommendations, and journey insights are Beta. Hide or show as placeholders.

---

## 7. Functional Requirements (Alpha)

### 7.1 Home and People
**Requirements (Home):**
- Show a call that is live or ready first, for as long as it is
- Show the past 90 days a day at a time, laid out like GitHub's contribution
  graph in the wreaths' paper and palette, right across the screen. A leaf's
  size is how many messages and calls the day had, across everyone; its colour
  and shape are how things stood, strained to flourishing, on average over the
  people you were in touch with that day. A day Diadi can't judge has an
  uncoloured bud. Only what Diadi kept is used; with no history it says so
- A flourishing day is the wreath's flower. At rest the graph is only leaves
  and flowers, with no totals in words. The months, weekdays and the key show on
  hover, tap or arrow keys, with the day's counts and average
- Someone who may be at risk is left out of the graph, their calls too
- Once there are days to show, the graph sits above what is coming up as a
  small strip of the same leaves, so the list still shows on a phone; a tap
  opens the full graph in its place and another closes it. With no days yet,
  the list comes first and the graph, saying how days get there, after it
- Open on a feed of what is coming up, most pressing first (5.2). The order is
  in core/feed.py: what is for today, tomorrow's dates and calls, who is waiting
  for you, the rest of the next 7 days, who is worth a look, what is new from
  your chats, what is further off. Worth a look starts with a tense exchange that
  isn't settled, Strained before Needs care, then who it has been quiet with.
  It uses what Diadi already has and shows no score; each card says its area
- Offer each area that has something in it, with how much, in a row that stays
  in reach. Only messages to answer and calls asked for are "waiting for you"
- Keep the feed still while it is read: what comes since waits behind "1 new" on
  the view you are in, and a tap there brings it in
- Offer Write and Call from the "+" beside the title
- Past calls are one link away ("All your calls"), not a section of their own

**Requirements (People):**
- Lead with how things stand with everyone (the wreaths); a circle or a
  status picked there narrows the list
- For each person: name, last contact and whether it was a call
  or a message, and the next step if there is one. How the two of you are
  doing is shown in words, from the health model (section 13,
  docs/diadi-health-model.md). "Too early to tell" is one of its five
  statuses and is shown like the others; it is rare, because it only
  appears when there is barely any chat
- Offer Write for each person, and a call beside it only when one is needed
  (5.3)
- Show who each person is to you (their relationship type) under their name
- The two things to start each say when they fit: Write under "Keeping in
  touch", the call apart from it under "For a harder conversation"
- Search people by name

**Acceptance criteria:**
- With no people, a welcome on Home says what Diadi is for (looking after the
  relationships that matter, across the types in section 3), offers the ways
  to bring someone in, and says where a call fits: for the harder
  conversations. Planning a call is one way in, not the only one
- A person with no calls shows everything else as normal: no empty call
  counts, no prompt that assumes a call is missing
- A call counts, and sets the last contact, only once it has started. Planned
  and declined calls don't
- A person named while planning a call is on People straight away, and stays if
  the call is deleted
- With no source for a next step, none is shown. Nothing is made up
- A search with no match says so

### 7.2 Session Creation Wizard (Alpha)
**Core steps:**
1. Identity and bond
2. Session goal
3. Facilitator selection
4. Review and connect
5. Launch hub

**Optional P1 steps:**
- Strategic Intent
- Emotional Pulse

**Acceptance criteria:**
- Step 1 captures partner name and relationship context
- Step 2 captures goal text (max 200 chars), schedule (now or later), duration
- Step 3 selects facilitator persona (default: Neutral Mediator)
- Step 4 shows a summary and creates the invitation
- Step 5 provides invite link, platform selection, and meeting link input

### 7.3 Invitation and Consent
**Acceptance criteria:**
- Invitee sees goal, time, duration, and AI consent explanation
- Invitee can accept or decline privately
- Session cannot start until both consented and both agreed that it is recorded and transcribed
- Consent state visible to both participants

### 7.4 Launch and Waiting
**Acceptance criteria:**
- Show readiness status (mic, camera, agent ready)
- Show partner status (waiting, joining, joined)
- Allow copying invite link
- If external platform is selected, show meeting link and "Open meeting" button

### 7.5 Active Session UI
**Surfaces:**
- Live facilitation room in Diadi app
- External meeting running separately (Zoom/Meet/Teams)

**Acceptance criteria:**
- Always-visible AI status indicator (Listening, Preparing, Intervening, Paused)
- Talk balance indicator updates every 1-2 seconds
- Session timer and time remaining
- Goal snippet visible in the live room
- Kill switch or pause facilitation available at all times

### 7.6 Interventions and Safety
**Intervention policy:**
- Visual first, voice only for severe cases
- No more than 1 intervention every 2 minutes

**Triggers (defaults):**
- Balance: > 65/35 for 3 minutes -> visual prompt
- Balance: > 70/30 for 5 minutes -> optional voice prompt (if enabled)
- Silence: > 15 seconds -> visual prompt
- Goal drift: off-goal > 2 minutes -> visual prompt
- Time remaining: < 5 minutes -> visual prompt

**Grounding and escalation (P1):**
- High tension -> offer 1-2 minute pause
- Both participants must accept to pause
- Crisis support screen only if severe pattern match is detected

**Kill switch:**
- Immediate effect with no confirmation
- Both participants notified
- Re-enable only with explicit consent from both parties

**Intervention blockers:**
- Either party mid-sentence
- Emotional disclosure in progress
- < 30 seconds since last intervention
- Repair attempt in progress
- First 3 minutes of session

### 7.7 Post-Session Recap
**Acceptance criteria:**
- Summary generated within 30 seconds of session end
- Summary includes goal, consensus, key points, action items, balance
- Rating prompt for AI presence (1-5)
- Transcript view only if backend supports transcription (P1)

### 7.8 Profile and Integrations (Minimal)
**Acceptance criteria:**
- Basic account details and subscription status
- Integrations section shows MeetingBaas status (active or not configured)

---

## 8. Data Model and State

The person is the centre. Calls, chats, goals and follow-ups belong to a
person, or to the pair you make with them. The code still says `Talk` and
`/talks` for a call; only the visible word changed.

### 8.1 Core Entities (TypeScript)

Simplified from `app/diadi_models.py` and `core/database.py`, which win where
they differ.

```ts
// Someone you have in Diadi. Yours alone: the other person has no view of it.
interface Person {
  id: string;
  name: string;
  relationshipContext: string;
  tags: string[];
  source: "manual" | "whatsapp_import" | "talk"; // "talk": known only from calls
  callCount: number;    // calls that started; planned and declined don't count
  lastCallAt?: string;  // when the latest of those started
  health: Health;
}

// The same for both people. From calls and check-ins, never from a chat.
interface Health {
  status: "flourishing" | "steady" | "needs_care" | "strained" | "too_early";
  trend: "improving" | "stable" | "declining" | "not_enough_data";
  reasons: string[];
}

// What Diadi makes of a chat, for the person who brought it in.
interface ChatReading {
  personId: string;
  nextSteps: NextStep[];
  // ...and the other points, each with its sources
}

interface NextStep {
  text: string;
  way?: "message" | "call"; // which suits it; absent when unclear
  sources: string[];        // ids of the messages it rests on
}

// Belongs to one person. Not on the pair, and not on the other's screen.
interface PrivateGoal {
  id: string;
  personId: string;
  goal: string;
}

type CallStatus =
  | "draft"
  | "pending_consent"
  | "ready"
  | "in_progress"
  | "paused"
  | "ending"
  | "ended"
  | "archived";

// Seen by both people.
interface Call {
  id: string;
  personId?: string;        // older calls have none and are grouped by name
  title?: string;
  goal: string;             // a goal brought into a call is shared from here on
  platform: "zoom" | "meet" | "teams" | "diadi";
  meetingUrl?: string;
  durationMinutes: number;
  scheduledAt?: string;
  startedAt?: string;       // set once, when it first starts
  status: CallStatus;
  participants: Participant[];
  facilitator: FacilitatorConfig;
  followUps: FollowUp[];
  requests: CallRequest[];
  checkIns: CheckIn[];      // each person's answers stay private
  createdAt: string;
}

interface Participant {
  id: string;
  name: string;
  role: "creator" | "invitee";
  consented: boolean;
}

interface FacilitatorConfig {
  persona: "neutral_mediator" | "deep_empath" | "decision_catalyst";
  interruptAuthority: boolean;
  directInquiry: boolean;
  silenceDetection: boolean;
}

interface FollowUp {
  id: string;
  kind: "agreement" | "action" | "whatsapp";
  title: string;
  status: "open" | "done" | "needs_change";
}

// One person asking the other for a call. Its goal is shared by asking.
interface CallRequest {
  id: string;
  fromRole: "creator" | "invitee";
  goal: string;
  times: string[];
  status: "open" | "accepted" | "declined" | "withdrawn" | "scheduled";
}

interface CheckIn {
  role: "creator" | "invitee";
  feltHeard: number;  // 1-5
  understood: number; // 1-5
  progress: number;   // 1-5
}

interface CallSummary {
  callId: string;
  durationMinutes: number;
  consensusSummary: string;
  actionItems: string[];
  balance: TalkBalanceMetrics;
  interventionCount: number;
}

interface TalkBalanceMetrics {
  participantA: number; // percent
  participantB: number; // percent
  status: "balanced" | "mild_imbalance" | "severe_imbalance";
}

interface Intervention {
  id: string;
  type: "balance" | "silence" | "goal_drift" | "time_warning" | "escalation";
  modality: "visual" | "voice";
  message: string;
  targetParticipant?: string;
  createdAt: string;
}
```

Follow-ups and requests are stored on the call they came from. Keeping them,
and shared goals, on the pair instead is proposed and not decided.

### 8.2 States

**A person** has no states. They are in Diadi or removed.

**A call:**
```
draft -> pending_consent -> ready -> in_progress <-> paused
                |                         |
                v                         v
            archived                   ending -> ended
           (declined)
```
A call *took place* once it has been in progress. Counts and last contact use
only calls that took place. The status of the pair uses fewer still: calls
that ended and that both people agreed Diadi may remember.

**A goal:**
```
suggested -> kept -> brought into a call
    |          |
    v          v
dismissed   removed
```
Everything left of "brought into a call" is private. There is no way back
from it: the other person has seen the goal.

### 8.3 Who sees what

**The goal rule (decided 2026-12-18): a goal is private to one person until
it's brought into a call.**

- Until then it appears only to the person who holds it. The other person
  isn't told that it exists, or that there are goals about them.
- Planning a call with it, or asking for a call about it, is what brings it
  in. The screen must say so before the person does it.
- Only the goal's words go in, as the person left them. Where it came from (a
  chat, a suggestion, an earlier draft) stays private.
- If the other person declines, they have still seen it. Diadi doesn't claim
  otherwise.
- The facilitator knows the goal of the call it is in and no others.

| What | You | The other person |
|---|---|---|
| Your list of people, your tags and how you describe them | Yes | No |
| A chat you brought in, and what Diadi makes of it | Yes | No |
| Message suggestions and drafts | Yes | Only what you send |
| A goal not brought into a call | Yes | No |
| A goal brought into a call | Yes | Yes |
| Private preparation for a call | Yes | No, and not the facilitator |
| The call, its summary, agreements and follow-ups | Yes | Yes |
| Your check-in answers | Yes | No; only that you checked in |
| How things stand with a person, from your chat with them (the private status) | Yes | No |
| The status of your calls together and its reasons | Yes | Yes, the same |

---

## 9. Real-Time Events and Intervention Logic

### 9.1 Event Stream
WebSocket or SSE: `/sessions/{session_id}/events`

**Event types:**
- session_state
- balance_update
- intervention
- escalation
- time_remaining
- goal_drift
- participant_status

### 9.2 Example Payloads
```ts
// balance_update
{
  type: "balance_update",
  data: {
    participantA: { id: "p1", name: "Maya", percentage: 55 },
    participantB: { id: "p2", name: "David", percentage: 45 },
    status: "balanced"
  }
}

// intervention
{
  type: "intervention",
  data: {
    id: "int-123",
    interventionType: "balance",
    modality: "visual",
    message: "David has not shared their perspective yet.",
    actions: [{ id: "prompt", label: "Prompt" }, { id: "skip", label: "Skip" }]
  }
}
```

---

## 10. Analytics and Success Metrics

The main question is whether people take a step with someone and find that it
helped, by message or by call. Why, and the proposed north
star (not decided), are in [DIADI_STRATEGY.md](DIADI_STRATEGY.md), section 10.1.

None of these events is recorded today. This is what to record when they are.

**People:**
- person_added (how: by hand, WhatsApp, export, planning a call)
- person_opened
- person_removed

**Write:**
- suggestion_shown, suggestion_dismissed (with the reason given)
- message_taken (copied or opened in WhatsApp; Diadi can't know it was sent)

**Call:**
- call_planned, invitation_sent
- consent_accepted, consent_declined
- call_started, call_ended
- intervention_triggered, facilitator_paused
- summary_viewed, check_in_submitted

**Goals and follow-through:**
- goal_kept, goal_dismissed, goal_brought_into_call
- follow_up_done, call_requested

**Rules for recording:**
- No message text, goal text, names or phone numbers in an event
- A private goal or reading is never counted anywhere the other person could
  see, including a shared total
- Nothing is recorded about how the other person writes or behaves

**Product metrics:**
- People with whom a step was taken this month, out of people in Diadi
- Split of those steps between message and call. This is to watch, not to
  push either way
- Suggestions taken, out of suggestions shown; reasons for dismissing
- Follow-ups done, out of follow-ups agreed
- People added without a call who are still active after 30 days

**Call quality metrics:**
- Consent completion rate
- Calls that run to their end, out of calls started
- Interventions per 30 minutes
- Balance time within 40/60 to 60/40
- Check-in answers, from both people
- How often the facilitator is paused (a sign of safety problems)

---

## 11. Non-Functional Requirements

**Performance:**
- Initial page load <= 2 seconds on broadband
- Real-time updates <= 1 second latency
- All primary flows usable on 360x640 and 1280x720

**Accessibility:**
- Contrast ratio >= 4.5:1 for text
- Keyboard navigable forms and dialogs
- Screen reader labels for controls and status indicators

**Privacy and Security:**
- Every call is recorded and transcribed by MeetingBaas; both people agree to that before it can start, and Diadi says it in the meeting ([diadi-recording.md](diadi-recording.md))
- Clear consent language before any facilitation begins
- Audit logging for consent and kill switch events

**Reliability:**
- Graceful degradation if real-time metrics fail
- Fallback UI states when event stream is disconnected

---

## 12. Backend Requirements Summary

For detailed implementation, see [DIADI_TECHNICAL_SPEC.md](DIADI_TECHNICAL_SPEC.md).

**Required endpoints:**
- POST /sessions
- GET /sessions/{session_id}
- POST /sessions/{session_id}/consent
- POST /sessions/{session_id}/start
- POST /sessions/{session_id}/end
- GET /sessions/{session_id}/summary

**Real-time:**
- WebSocket /sessions/{session_id}/events

**Integration:**
- Map session_id -> bot_id, client_id
- Emit UI events from Pipecat (balance, interventions, time)

---

## 13. Open Questions and Risks

**Decided on 2026-12-19 (opened by version 1.2, relationship health):**
- Calls are for when things are dire or very serious. In a relationship that
  is going well they will be rare, and some pairs will never have one.
  Nothing in the product treats "no calls" as something missing
- So how things stand with someone has to rest on more than calls. See
  "Still to design" below
- The list in the navigation is called "People", not "Partners" (5.2). Done
- The app says "facilitator" and "call", never "mediation". Mediation is
  also a profession, with legal meaning in some places
- The welcome line is "Diadi helps you look after the relationships that
  matter to you". The conversations people have been avoiding are still part
  of what Diadi is for, not the whole of it

**How things stand without a call: the health model (draft, not shipped).**
The proposal that stood here is now built as one model
(docs/diadi-health-model.md, core/health.py):
- A private status for one person, on the person's page and People.
  The other person never sees it, and it never reaches their invite link
- From messages first: warmth and tone, two-way contact, rhythm against that
  pair's own usual pattern, plans made and kept, and what is left open.
  Calls add evidence and are never needed
- Five statuses in words, each with one plain reason and the messages it
  rests on. No score. "Too early to tell" only when there is barely any chat
- Only from what the person has brought in. With nothing brought in and no
  calls, it says it is too early
- Open: the legal read on analysing the other person's messages (Kris's),
  which covers this status as it does the insights

**Decided on 2026-12-20:**
- Diadi is described as for all five kinds of relationship, with a couple as
  the first example (DIADI_STRATEGY.md, section 13.6, item 15)
- The main measure is "Steps that helped"; calls are not limited by number
  on any tier (DIADI_STRATEGY.md, section 13.6, item 20)
- Research figures checked against press coverage only are not quoted until
  the originals are checked (docs/diadi-relationship-health-research.md)
- The health model ships after a review of its risks, at Kris's request. An
  earlier decision the same day had it wait on the legal read, which this
  doesn't settle (below). Until a second run on real chats shows its reads
  agree, the status goes to Kris only (docs/diadi-health-model.md)

**Open:**
- The legal read on analysing the other person's messages (Kris's)
- How to ask whether a message helped, a target for the measure, the
  prices, and what the free tier is limited by

**Earlier:**
- Authentication approach (email link, SSO, or internal only)
- First meeting platform to support (Zoom vs Meet vs Teams)
- Data retention policy for summaries, recordings and transcripts
- How to validate interventions are not intrusive in early pilots
- Storage for artifacts (S3, UploadThing, or local for alpha)
