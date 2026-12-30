# The text model

One setting chooses the model that reads and writes for Diadi outside a live
call, and one place makes its client: `utils/text_model.py`.

**OpenAI shuts off `gpt-4o` and `gpt-4o-mini` on 14 January 2027**
([OpenAI](https://developers.openai.com/api/docs/deprecations)). `gpt-4o` is
still the default here, so before then `DIADI_TEXT_MODEL` has to name another
model. Production logs a warning at every start until it does.
[diadi-gemma.md](diadi-gemma.md) is how to move to Gemma at Amazon Bedrock.

## Settings

| Setting | Unset | |
|---|---|---|
| `DIADI_TEXT_MODEL` | `gpt-4o` | The model's name. `DIADI_ANALYSIS_MODEL`, the older name, is used when this is blank |
| `DIADI_TEXT_MODEL_URL` | OpenAI | A server that speaks OpenAI's chat completions, such as vLLM or Ollama, up to `/v1`. `https://`, except on a private network. `DIADI_TEXT_MODEL` has to be set with it |
| `DIADI_TEXT_MODEL_KEY` | none | That server's key, used only with `DIADI_TEXT_MODEL_URL`. `OPENAI_API_KEY` is only ever sent to OpenAI |
| `DIADI_TEXT_MODEL_EFFORT` | not sent | How hard a model that thinks first should think, such as `none` or `low`. Set it for any model that thinks: thinking uses up the same allowance as the answer. With a level other than `none`, 25,000 tokens are added for it, and 50 seconds. A server of your own needs room for that in its context |
| `DIADI_SAFETY_MODEL` | the read's own answer only | A second model at `DIADI_TEXT_MODEL_URL`, asked one thing beside each read of a chat, each request for messages to send and each call summary: whether someone may be at risk. A yes from either counts. Needed at Amazon, unused without the address |
| `DIADI_BEDROCK_PROJECT`, `DIADI_AWS_ROLE` | | Only at Amazon: the project that keeps nothing, and the role Diadi signs in as |
| `DIADI_GEMMA_PEOPLE` | nobody | Only at Amazon: whose chats may go there, by partner id, or `everyone`. The rest stays on `gpt-4o` at OpenAI. See [diadi-gemma.md](diadi-gemma.md#for-a-few-people-first) |
| `DIADI_TEXT_MODEL_LIVE` | staging only | With an address set, a production deploy ignores all of these unless this is `yes` |

All but the key, the role and the people are repository variables that both deploys
pass on; those three are Secret Manager secrets of the same names, mounted when the address
is set. A change takes effect at that site's next deploy, so staging can have it
before production.

## Who uses it

| What | Where | Used by Diadi |
|---|---|---|
| Reading a chat | `core/chat_analysis.py` | yes |
| Suggested messages, ideas, checking a message | `core/message_drafts.py`, through `core/talk_coach.py` | yes |
| Getting ready for a call: hard spots, openings, tone | `core/talk_coach.py` | yes |
| Rehearsal | `core/rehearsal.py`, through `core/talk_coach.py` | yes |
| The call summary | `app/services/summary_service.py` | yes |
| Persona details from a prompt | `app/services/persona_detail_extraction.py` | no: only `POST /bots`, which Diadi's deploys switch off |
| Matching a voice to a persona | `config/voice_utils.py` | no: `POST /bots` and two command-line scripts |
| The "sales call" summary | `app/routes.py` | no: it needs a transcript file, and Diadi's calls write none |

The live call (`scripts/meetingbaas.py`, `scripts/diadi_goal.py`) and the
post-meeting briefing (`utils/briefing.py`) take their model from
`utils/llm_config.py` and are not changed by these settings.

## What it does when something is off

- **There is no second choice.** A model that is down, gone or refuses the key
  means a failed read or a "couldn't" on the screen, and an error in the log
  that names the model and the kind of error, never what was sent. Nothing is
  sent to another model instead, and a redirect is not followed. A chat that was read before keeps its older
  read, marked as not up to date.
- **Settings a model doesn't take.** OpenAI's newer models refuse `max_tokens`
  and take `max_completion_tokens`; while thinking they also refuse
  `temperature`. When a server names a setting it doesn't take, that one is
  left out (or sent by its other name), the same model is asked again, and it
  isn't offered again until a restart. `DIADI_TEXT_MODEL_EFFORT` is never left
  out: if the model refuses that value, asking fails and the log says so.
- **An answer in the wrong form.** Message ids without quotes (`m12`) are read as
  ids, and bare numbers (`12`) too unless they could mean something else. Thinking
  shown before the answer, up to `</think>`, is never read as the answer. Anything else that
  isn't JSON fails, with one exception: a read of a chat that closed its object
  early and went on with its suggestions. It is kept when the object is whole and
  holds the insight, whether things are heated and a plain "no" on risk, and nothing
  after it repeats any of its keys. Suggestions that are broken are left out. An
  answer on risk that is missing, unclear or given twice still fails the read. In
  any answer, two that differ on risk are a yes when one says yes, else a failure.
- **A message that says too much.** Every message to send is held to the chat and
  the reader's request (`core/claims.py`). A made-up day, time or place becomes a
  gap (`[day]`), and Write won't copy the message or open it in WhatsApp until it
  is filled in. Something said to be done that nothing shows goes back to the same
  model once, with the reason (`core/mending.py`): at most one more call for each
  request, 30 seconds long, and only when needed. What is wrong still is dropped.
- **Someone may be at risk.** An unreadable answer that still says so counts as
  saying so. A read, draft, idea or summary that leaves the question out has
  failed: it never counts as a no.

## Moving to another company

People agree to the call summary on a screen that names the company the
transcript goes to (`core/recording_choice.py`, `_SUMMARY_WORDINGS`): OpenAI, or
Amazon while `DIADI_TEXT_MODEL_URL` points there for everyone. Each has its own wording number,
so moving either way asks both people again. While the address points anywhere
else, no transcript is sent and the summary stays at the facts. To bring it back
there, add a sentence with a new number, and the company to
`text_model.company()`.

## Testing

`tests/test_text_model.py` uses made-up chats, a stand-in client and a small
server on this machine; `tests/test_gemma_on_bedrock.py` has stand-ins for Google
and Amazon. No test asks a real model (`tests/conftest.py`).
