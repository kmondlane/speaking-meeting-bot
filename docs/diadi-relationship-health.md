# Relationship health: a status, not a score

> The status each person sees for someone they added now comes from the one
> health model, messages first: `docs/diadi-health-model.md`. This page is
> the calls' part of it, and what the invited person sees.

The partner profile mockups show a "Dyad health 92%" bar. Diadi shows a
**status** instead: one of five plain states and the reasons
behind it. This page explains why, what goes into it, and what is still
open. The code is `core/relationship_health.py`; the routes are in
`app/diadi_routes.py`; the screens are `/partners`, `/partners/[id]`, the
check-in on a talk's recap and on the partner's invite link.

## What the two people see

| Status | Meaning |
| --- | --- |
| Steady | Both of you felt heard lately and nothing in the talks is worrying. |
| Needs care | One sign is off: middling check-ins, you rated the same talks very differently, one person did most of the talking twice, Diadi had to cool things down once, or two talks in a row ended with no agreement. |
| Strained | Check-ins are low, or Diadi had to cool things down in two of the last three talks. |
| Too early to tell | Fewer than two finished talks, or none yet that both of you checked in on. |

Each status comes with one sentence per signal that drove it, and a trend
(getting better, holding steady, getting harder) once there are at least
four talks with check-ins. Both people see the same status: the creator on
the Partners page, the partner on their invite link. Neither sees the
other's individual answers. So the status and its reasons never carry a
check-in number, a talk's check-ins count only once both people have
answered, and from then on neither can change theirs: with your own answers
known, a number, or a status you could move by answering again, would show
what the other person said.

### Everyone at a glance

`/partners` opens with a circle for each kind of relationship (Life Partner,
Co-Parent, Family, Friend, Professional), drawn as a cut-paper wreath with
one stretch per person. The leaves show the status by shape as well as
colour: in flower, open and green, drooping and amber, thin and curled, or still in
bud. A circle says its mix in words ("1 steady, 1 strained"), never just its
worst status. Picking a circle or a status narrows the list below.

Someone tagged with two kinds is in both circles and counted once in the
status filter. People with no tag, or only one in your own words, are under
"Everyone else". On a phone the circles share their rows, so four are two and
two, never three and one.

The status filter is a tied bunch for each status: its plant says the status,
and its size how many people. It is a stem each up to 40 people, and past that
the stems grow by the square root. The name and number show on hover, by
keyboard, while a finger holds the bunch and while it is picked; screen readers
always have them. "No status" is never a bunch: it is only ever said in words.
The code is `web/src/components/partners/people-health.tsx`, `wreath.ts` and
`bunch.ts`; `e2e/people_page.py` looks it over at every size.

## Why not a percentage

- **False precision.** Every input here is noisy (a 3-question self-report,
  speaking time from voice activity). "92%" claims accuracy none of them
  has, and a move from 92 to 88 would look meaningful when it is noise.
- **It invites judgement.** Spotify's team health check, the best-known
  status-plus-trend model, uses three colours and an arrow, and stresses
  that it is "a support tool, not a judgement tool" and should not be used
  to compare teams ([Spotify Engineering](https://engineering.atspotify.com/squad-health-check-model/)).
  A score of a relationship is a grade on two people.
- **It hides why.** A status built from a few visible rules can carry its
  reasons, so the pair can check it against what they lived and disagree
  with it. That fits Diadi's values: serve the relationship, symmetric
  visibility, no unilateral reports (PRD §2).

## The signals and the research behind them

**1. Check-ins (the main signal).** After each talk, each person answers
three 1 to 5 questions: *I felt heard*, *[partner] understood what matters
to me*, *we moved forward*. Self-report is the standard way relationship
quality is measured; the most precise validated scale is the Couples
Satisfaction Index ([Funk & Rogge, 2007, J. Family Psychology 21(4)](https://doi.org/10.1037/0893-3200.21.4.572)).
The first two questions come from *perceived partner responsiveness*, "the
belief that relationship partners are cognizant of, sensitive to, and
behaviorally supportive of the self," proposed by Reis, Clark and Holmes
(2004) as an organising construct for the study of intimacy and closeness
([summarised in Reis, 2007, Personal Relationships 14](https://www.sas.rochester.edu/psy/people/faculty/reis_harry/assets/pdf/Reis_2007.pdf)).
For co-founders and colleagues, feeling safe to speak up is the work-team
equivalent ([Edmondson, 1999, ASQ](https://doi.org/10.2307/2666999)).
The pair's score for a talk is the **lower** of the two people's: a pair is
only as steady as whoever is finding it harder.

**2. The gap between the two check-ins.** If one person consistently rates
talks much higher than the other, they are not experiencing the same
relationship. That is a reason for care even when the average looks fine.

**3. Talk balance.** In Woolley et al.'s study of group performance, the
collective intelligence factor was correlated with "the equality in
distribution of conversational turn-taking" and with members' social
sensitivity, not with members' individual intelligence
([Science 330, 2010](https://pubmed.ncbi.nlm.nih.gov/20929725/)). Diadi already
measures speaking share live. One-sided talks also echo the
demand/withdraw pattern, where one partner pushes and the other goes
quiet; a meta-analysis of 74 studies (N = 14,255) found it moderately
associated with worse relational outcomes, r = .42
([Schrodt et al., 2014, Communication Monographs](https://doi.org/10.1080/03637751.2013.813632)).

**4. Escalation.** In Gottman's lab work, how a conflict talk starts and the
balance of positive to negative exchanges during conflict predicted which
couples stayed together; the first three minutes of a 15-minute discussion
predicted divorce over six years for 124 newlywed couples
([Carrère & Gottman, 1999, Family Process 38(3)](https://pubmed.ncbi.nlm.nih.gov/10526767/)).
The Gottman Institute summarises the stable-couple ratio as about 5
positive to 1 negative during conflict ([Gottman Institute](https://www.gottman.com/blog/the-magic-relationship-ratio-according-science/)).
Diadi can't code affect the way that lab did, so it counts the times the
facilitator stepped in to cool a talk down.

**5. Agreements.** Whether talks end with something both people agreed to,
from the post-talk summary. Diadi exists to help pairs move forward, so two
talks in a row without one is worth noticing. A talk with no summary, or
only the stand-in summary written when the AI summary fails, does not
count as "no agreement". Nor does an older summary written without hearing
the call: only agreements one of them added or marked done count there, and with
none, no reason about "your last calls" reaches back past that call.

## How the status is worked out

Only the last three finished talks count, so old trouble fades once things
improve. Fewer than two finished talks gives "too early to tell". Any
strained sign gives "strained"; otherwise any care sign gives "needs care".
"Steady" needs at least one talk in the window that both people checked in
on: behaviour alone can
show a concern, but only the two people can say things are going well.

**Flourishing never comes from calls alone.** It is given by the one
health model (`docs/diadi-health-model.md`): warm both ways, two-way,
regular and plans kept, in your messages. Calls that keep going well are
steady here and count as good evidence there.

| Signal | Strained | Needs care | Counts toward steady |
| --- | --- | --- | --- |
| Check-in average (lower partner) | 2.0 or below | 3.0 or below | 3.5 or above |
| Gap between partners | | 1.5 or more | |
| Escalation | 2+ of the last 3 talks | 1 of the last 3 | |
| One-sided talking | | 2+ of the last 3 | all balanced |
| Agreements | | none in the last 2 summarised talks | last talk had one |

**These thresholds are reasoned defaults, not validated cut-offs.** The
research supports which signals matter, not where Diadi's lines should be
for its own 1 to 5 questions. Once there are real check-ins, calibrate:
for example, ask a sample of pairs to also complete the CSI and move the
check-in lines so "strained" tracks the CSI's distress range.

## What is not done, and what to decide

1. **Tension is measured from words only.** Since Dec 12 the bot scores
   each finished utterance against the Four Horsemen cues (criticism,
   contempt, defensiveness, stonewalling) plus swearing and absolutist words
   (`core/tension.py`), and sends only the running level to the server. The
   facilitator offers a cool-down when it stays above 0.7 for 30 seconds,
   and each one counts towards the "cool-down" signal. It is a word list:
   English only, blind to sarcasm and tone of voice. Check it against a few
   real talks before relying on it.
2. **Cross-session data is opt-in for both people.** Following the PRD
   (session-only data by default, cross-session memory opt-in), a talk
   counts towards the pair's health only when both people turn on
   "Remember our calls" for it. It is asked beside the recording agreement
   (on call prep, and on the invite) as a separate, optional box that starts
   unticked and is never needed to agree or accept. Ticking it turns on only
   that person's side; leaving it unticked changes nothing. Changing what a
   call records clears the agreements, not this choice. After the call either
   can turn it on or off, and the creator can turn it off for every talk with
   a partner at once. The creator's choice carries over to their next talk
   with the same partner, and call prep then says it is on instead of asking.
   The partner is asked on each talk, because their invite link is new each
   time; an earlier choice doesn't carry over for them, signed in or not.
   Without it, the status reads "Too early to tell" and says why.
3. **Partners are people, not names.** Since Dec 12 each talk carries a
   partner id. Starting a talk, the creator picks someone they've talked
   with before or marks a same-named person as someone new. Older talks
   without an id still group by name.
4. **The partner's view relies on their invite link.** The link now finds
   ended talks in the database too, so it keeps working after a restart.
   A partner who loses the link still has no way back in; partner accounts
   or a lasting pair link would fix that.
5. **Licensing.** The check-in questions are Diadi's own wording. If you
   want the CSI itself in the product, check its terms of use first.
