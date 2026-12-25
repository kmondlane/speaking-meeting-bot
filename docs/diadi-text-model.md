# The text model

One setting chooses the model that reads and writes for Diadi outside a live
call, and one place makes its client: `utils/text_model.py`.

**OpenAI shuts off `gpt-4o` and `gpt-4o-mini` on 14 January 2027**
([OpenAI](https://developers.openai.com/api/docs/deprecations)). `gpt-4o` is
still the default here, so before then `DIADI_TEXT_MODEL` has to name another
model. Production logs a warning at every start until it does.

## Settings

| Setting | Unset | |
|---|---|---|
| `DIADI_TEXT_MODEL` | `gpt-4o` | The model's name. `DIADI_ANALYSIS_MODEL`, the older name, is used when this is blank |
| `DIADI_TEXT_MODEL_URL` | OpenAI | A server that speaks OpenAI's chat completions, such as vLLM or Ollama, up to `/v1`. `https://`, except on a private network. `DIADI_TEXT_MODEL` has to be set with it |
| `DIADI_TEXT_MODEL_KEY` | none | That server's key, used only with `DIADI_TEXT_MODEL_URL`. `OPENAI_API_KEY` is only ever sent to OpenAI |
| `DIADI_TEXT_MODEL_EFFORT` | not sent | How hard a model that thinks first should think, such as `none` or `low`. Set it for any model that thinks: thinking uses up the same allowance as the answer. With a level other than `none`, 25,000 tokens are added for it, and one try of three times the length replaces three tries. A server of your own needs room for that in its context |

The first two and the last are repository variables that both deploys pass on;
the key is a Secret Manager secret of the same name, mounted when the address is
set. A change takes effect at that site's next deploy, so staging can have it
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
  ids, and bare numbers (`12`) too where only messages are numbered. Thinking
  shown before the answer, up to `</think>`, is passed over. Anything else that
  isn't JSON fails.
- **Someone may be at risk.** An unreadable answer that still says so counts as
  saying so. A read, draft, idea or summary that leaves the question out has
  failed: it never counts as a no.

## Before moving away from OpenAI

People agree to the call summary on a screen that says the transcript goes to
OpenAI (`core/recording_choice.py`, `SUMMARY_SENTENCE`). While
`DIADI_TEXT_MODEL_URL` points anywhere else, no transcript is sent and the
summary stays at the facts. To bring it back, change that sentence, raise the
wording version so everyone is asked again, and then change
`SummaryService.ready`.

## Testing

`tests/test_text_model.py` uses made-up chats, a stand-in client and a small
server on this machine. No test asks a real model (`tests/conftest.py`).
