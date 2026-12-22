# The facilitator's voice

Whoever sets up a call chooses the voice on the wizard's Facilitator step, and
sees it again on Review. Six are offered: Jacqueline, Saira, Ailsa, Ronan,
Marvin and Alfie. Until someone chooses, each facilitator keeps its own:

| Facilitator | Its own voice |
|---|---|
| Neutral Mediator | Jacqueline |
| Deep Empath | Michelle, shown as "Deep Empath's own voice" |
| Decision Catalyst | Zander, shown as "Decision Catalyst's own voice" |

A chosen voice stays when you change the facilitator.

![The step on a computer](images/voice-choice/facilitator-step-desktop.png)

## How it works

- The choice is saved with the call as a name (`FacilitatorConfig.voice`);
  none means the facilitator's own. `config/cartesia_voices.py` `CHOICES` has
  the Cartesia ID for each name.
- `TalkService.start_talk` gives the ID to `launch_bot`, which puts it in place
  of the persona's before `working_voice_id` checks it. If Cartesia has retired
  it, the bot speaks with the server's default or a fallback voice, as before.
- The bot has one voice for the whole call: the greeting, prompts, call-outs
  and answers.
- The short "Schedule call" form has no voice choice, so those calls use the
  facilitator's own.

## The clips

Tapping play plays a stored clip (`web/public/voices/*.mp3`, about 7 seconds
and 55 KB each); no speech is made. `scripts/make_voice_previews.py` records
them with the model and speed a call uses. Run it again after changing a
voice, the line or the model.

## Adding a voice

Add it to `CHOICES`, `FacilitatorVoice` (`app/diadi_models.py` and
`web/src/types/talk.ts`), the wizard's schema (`wizard-provider.tsx`) and
`VOICE_OPTIONS` (`voice-selector.tsx`), then record its clip. Don't rename or
remove one: saved calls hold the name. Describe it by accent, whether it is a
woman's or a man's voice, and pitch, which can be checked; not by how it will
make anyone feel.
