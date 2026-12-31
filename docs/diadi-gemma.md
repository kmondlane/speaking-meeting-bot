# Gemma on Amazon Bedrock

How to move the text model ([diadi-text-model.md](diadi-text-model.md)) from
OpenAI's `gpt-4o`, which is shut off on 14 January 2027, to Google's open Gemma 4
at Amazon Bedrock, and back. Nothing here is on until the settings are made, and
then only for the people chosen by id ([below](#for-a-few-people-first)).

| Model | What it is asked |
|---|---|
| `google.gemma-4-31b` | Everything the text model does: reading a chat, suggested messages, preparation, rehearsal, call summaries |
| `google.gemma-4-26b-a4b` | One question, whether someone may be at risk (`core/safety_question.py`): beside each read of a chat, each request for messages to send and each call summary |

## What the code holds to

- **Nothing is sent unless Amazon keeps nothing.** Before every request, one
  sent again after a failure included, Diadi
  reads its Bedrock project's setting. Unless data retention is `none`, or if
  Amazon doesn't say, it sends nothing and the log says so (`utils/bedrock.py`).
  `none` means neither what is sent nor the answer is stored, except what
  Amazon's terms say about material flagged as child sexual abuse
  ([Amazon](https://docs.aws.amazon.com/bedrock/latest/userguide/data-retention.html)).
- **No stored key.** Cloud Run's own Google identity is swapped for AWS keys that
  last an hour, for a role that can ask these two models in this one project and
  read that project's settings, and nothing else.
- **Danger from either model counts**, also when the other failed. A no takes both:
  a missing, broken or late answer from either makes the read a failed one, and
  no message is suggested (`core/talk_coach.py`, `ask_for_messages`).
- **No JSON mode for the 31B.** With `response_format` on, about half of its
  answers were broken scraps; without it none of 270 were, inside a code fence.
  The 26B gave whole answers with it on and its question was tested so: it stays.
- **No second choice.** If Amazon is down, a read fails. Nothing goes to OpenAI
  instead.
- **Only the people chosen.** Every request says whose chat it is about
  (`text_model.about()`). One about anybody who isn't in `DIADI_GEMMA_PEOPLE`, or
  that doesn't say, goes to `gpt-4o` as before, and Amazon isn't even signed in to.
  `tests/test_gemma_for_chosen_people.py` looks at each request where it leaves.

## For a few people first

Each site has a list of its own, a Google secret it reads as `DIADI_GEMMA_PEOPLE`:

| Site | The secret |
|---|---|
| Staging | `DIADI_GEMMA_PEOPLE` |
| Production | `DIADI_GEMMA_PEOPLE_PRODUCTION`. While it doesn't exist, nobody's chats go to Amazon there, and the deploy says so |

It holds the ids of the people whose chats may go to Amazon, separated by commas: the `p_...` at the end of a person's
page address. It is a secret because it is about people, and this repository and
its logs are public. Diadi neither asks nor tells anyone that they were chosen.

| It holds | Then Amazon gets |
|---|---|
| nothing, `nobody`, or the secret doesn't exist | nothing |
| ids | what is about those people |
| `everyone`, alone | everything the text model does, call summaries too |

Anything else in it, a name for instance, is nobody, and the log says that it is
there without saying what it is. An address that isn't Amazon's, such as one
written wrong, gets nothing either while the project or the list is set.

**What goes to Amazon for someone chosen:** reading their chat, suggested
messages, Write's drafts, ideas and check, holiday messages, and getting ready for
or rehearsing a call with them, asked by the person who added them. That is up to
400 of their latest messages, their name, how you describe the two of you, your
goals with them, and for a call its goal and your private note. A chat also holds
what the two of you say about others. An export of a group chat isn't taken: Diadi
would put everyone in it down as that one person. It knows a group by a third
person writing or, on a phone set to English, by WhatsApp's own notice.

**What doesn't:**

- Anything about anyone else. Holiday messages are normally shaped by how you greet
  other people; for someone chosen, only greetings to others who are chosen count.
- Call summaries. People agreed to them naming OpenAI, so they stay there until
  `everyone`.
- What the other person on a call asks Diadi for their own side of it.
- Whatever has no person: the persona and voice helpers.

When someone is added, their chat is read again by Gemma the next time their page
opens or a screen lists people (Home, People, Write), but not within ten minutes of
the last read. When they are taken off, the usual model reads it again once their
page opens or they are picked in Write. Nobody else's is read again.
Things to keep in mind from earlier reads stay, whichever model found them. If
Gemma can't read the chat, the read from before stays on show and Write says that
`gpt-4o` made it. While Amazon isn't set up right, their page says that Diadi can't
read here, and shows the read again once it is. A draft that fails says so, and the words in the box stay.

**With `everyone`**, each chat is read again too, in the same way, so opening Home
is enough to start it for all of them. A read that fails is tried again at most every
ten minutes, while someone has Diadi open. Write says who read each chat. All of a call's preparation goes there, the invited person's side as
well, and so does the transcript for the summary, once both people agreed to the
sentence that names Amazon. "What you changed" is only for people chosen by id: to
have it for all, list all their ids instead.

**Seeing what you change.** For someone chosen by id, Write says which model read the
chat, and under "What you changed" keeps each message as Diadi wrote it beside
what you copied or opened in WhatsApp (`core/draft_changes.py`): encrypted, for you
only, the last 100, until you delete them there or remove the chat. A message with no
word of Diadi's left in it is yours, and isn't kept. One from a read
that `gpt-4o` made says so. It can't see what you change after that, in WhatsApp
itself.

**When someone isn't on staging**, or their chat there is old, add an export from the
phone. Someone already there with a chat needs none. (A fresh copy of production's data would bring everyone's chats:
[diadi-staging.md](diadi-staging.md#take-a-fresh-copy-of-productions-data).) On Android: open the chat in WhatsApp, ⋮, More, Export chat, Without media, and
save the file. Then in Diadi on staging: the person's page (add them under People if they
aren't there), Chat history and exports, Add a chat export, and pick the file.

**To change a list**, add a version to that site's secret, then run its last
deploy again: it is read when the server starts. Staging also starts afresh by itself
after a quiet spell, and then has the new list without a deploy.

```bash
printf 'p_...,p_...' | gcloud secrets versions add DIADI_GEMMA_PEOPLE \
  --data-file=- --project diadi-486721
```

(`DIADI_GEMMA_PEOPLE_PRODUCTION` for production.) Neither list changes anything on
the other site. The role and the variables below are shared. To stop both at once
without a deploy, delete the AWS role's policy: nothing can be asked then.

## Setting it up

One time, by the owner of the AWS account, in the region Diadi will use
(`us-east-2` below). `<account>`, `<project>` and `<number>` stand for values
that don't belong in this public repository. The project's id is no key, and
the deploys' public logs show it (step 6).

1. **A Bedrock project called `diadi`, set to keep nothing.** There is no screen
   for this setting; it takes a call with a Bedrock API key that may create
   projects. A short-term key made from the owner's own sign-in may; a long-term
   one may not until it is given more
   ([Amazon](https://docs.aws.amazon.com/bedrock/latest/userguide/workspaces.html)):

   ```bash
   curl https://bedrock-mantle.us-east-2.api.aws/v1/organization/projects \
     -H "Authorization: Bearer $BEDROCK_API_KEY" -H "Content-Type: application/json" \
     -d '{"name": "diadi", "data_retention": {"mode": "none"}, "tags": {"app": "diadi"}}'
   ```

   The answer holds the project's id (`proj_...`). Ask for it again and check that
   it says `"data_retention": {"mode": "none"}`:

   ```bash
   curl https://bedrock-mantle.us-east-2.api.aws/v1/organization/projects/<project> \
     -H "Authorization: Bearer $BEDROCK_API_KEY"
   ```

2. **The number of the Google identity Diadi runs as.**

   ```bash
   gcloud run services describe diadi-staging-backend --region us-central1 \
     --project diadi-486721 --format 'value(spec.template.spec.serviceAccountName)'
   gcloud iam service-accounts describe <that address> \
     --project diadi-486721 --format 'value(uniqueId)'
   ```

   Do the same for `meeting-bot-backend`. If both run as the same identity, one
   number is enough. The deploys name none, so it is probably the Google
   project's default one, `...-compute@developer.gserviceaccount.com`. Then
   whatever else runs as it, such as the web app, could take on the role too: it
   could ask these two models at the account's cost, and nothing more. An
   identity of the backend's own is safer, and needs the default one's access to
   the secrets and the database's bucket.

3. **An AWS role called `diadi-bedrock`** that only that identity can take on.
   Google is built in as an identity provider, so none has to be added. Its trust
   policy, `trust.json`:

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [{
       "Effect": "Allow",
       "Principal": {"Federated": "accounts.google.com"},
       "Action": "sts:AssumeRoleWithWebIdentity",
       "Condition": {"StringEquals": {
         "accounts.google.com:aud": "<number>",
         "accounts.google.com:sub": "<number>",
         "accounts.google.com:oaud": "diadi-bedrock"
       }}
     }]
   }
   ```

   What it may do, `allow.json`:

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {
         "Effect": "Allow",
         "Action": "bedrock-mantle:CreateInference",
         "Resource": "arn:aws:bedrock-mantle:us-east-2:<account>:project/<project>",
         "Condition": {"StringEquals": {"bedrock-mantle:Model": [
           "google.gemma-4-31b", "google.gemma-4-26b-a4b"
         ]}}
       },
       {
         "Effect": "Allow",
         "Action": ["bedrock-mantle:GetProject", "bedrock-mantle:ListTagsForResource"],
         "Resource": "arn:aws:bedrock-mantle:us-east-2:<account>:project/<project>"
       }
     ]
   }
   ```

   Both reads are needed: Amazon's answer about a project holds its tags, and
   without the second one it refuses (seen on staging, 30 December 2026).

   ```bash
   aws iam create-role --role-name diadi-bedrock \
     --assume-role-policy-document file://trust.json --tags Key=app,Value=diadi
   aws iam put-role-policy --role-name diadi-bedrock --policy-name two-models \
     --policy-document file://allow.json
   ```

4. **The role's ARN as a Google secret** called `DIADI_AWS_ROLE`. It isn't a key,
   but it holds the account's number, and this repository's logs are public.

   ```bash
   printf 'arn:aws:iam::<account>:role/diadi-bedrock' | gcloud secrets create \
     DIADI_AWS_ROLE --data-file=- --project diadi-486721
   ```

   The identity from step 2 has to be able to read it, as it does the others:

   ```bash
   gcloud secrets add-iam-policy-binding DIADI_AWS_ROLE --project diadi-486721 \
     --member "serviceAccount:<that address>" --role roles/secretmanager.secretAccessor
   ```

5. **Who it is for on staging**, a secret too, starting with nobody:

   ```bash
   printf 'nobody' | gcloud secrets create DIADI_GEMMA_PEOPLE --data-file=- \
     --project diadi-486721
   gcloud secrets add-iam-policy-binding DIADI_GEMMA_PEOPLE --project diadi-486721 \
     --member "serviceAccount:<that address>" --role roles/secretmanager.secretAccessor
   ```

6. **Repository variables** (GitHub, Settings, Secrets and variables, Actions,
   Variables). Production ignores them until step 8:

   | Variable | Value |
   |---|---|
   | `DIADI_BEDROCK_PROJECT` | `proj_...` |
   | `DIADI_SAFETY_MODEL` | `google.gemma-4-26b-a4b` |
   | `DIADI_TEXT_MODEL_EFFORT` | `none` |
   | `DIADI_TEXT_MODEL` | `google.gemma-4-31b` |
   | `DIADI_TEXT_MODEL_URL` | `https://bedrock-mantle.us-east-2.api.aws/openai/v1` |

7. **Deploy staging**: run its last deploy again. The next merge into `staging`
   does the same. Its log says at the start `Amazon: signed in, and the project
   keeps nothing. For: 0 chosen`, or `nothing will be sent` and why. That is the
   whole way in tried, with no model asked and nobody's chat sent. Then choose a
   made-up person first, with a made-up chat added on their history page as a
   WhatsApp export, before anyone real: staging holds a copy of real chats.

   With a model, a safety model or a project missing, the deploy stops and says
   which, and the version before it keeps running.

8. **Production**: its own list first, with who it is for there (ids, or
   `everyone`), readable by the same identity:

   ```bash
   printf 'nobody' | gcloud secrets create DIADI_GEMMA_PEOPLE_PRODUCTION --data-file=- \
     --project diadi-486721
   gcloud secrets add-iam-policy-binding DIADI_GEMMA_PEOPLE_PRODUCTION --project diadi-486721 \
     --member "serviceAccount:<that address>" --role roles/secretmanager.secretAccessor
   ```

   Then add the variable `DIADI_TEXT_MODEL_LIVE` with the value `yes`, and deploy.
   Without the variable a release stays on `gpt-4o` and says so in its log. Without
   the list, or with `nobody` in it, it signs in to Amazon and sends nothing there.

9. **Everyone**, before 14 January 2027: `everyone` in production's list, then deploy.

## Going back

For one person, take them off that site's list. For all: clear `DIADI_TEXT_MODEL_URL` and `DIADI_TEXT_MODEL` and deploy again; the other
settings do nothing without them. Diadi is then on `gpt-4o`, until 14 January
2027. After that day `DIADI_TEXT_MODEL` has to name another model, or
`DIADI_CHAT_ANALYSIS=off` pauses chat reading. Notes already kept stay readable
either way. To shut Amazon's side at once, delete the role.

**Go back by the settings, not by an older version of the code.** Code from before
Gemma takes a yes to the sentence that names Amazon for a yes to OpenAI, and would
send that call's transcript there. It also asks nothing but `gpt-4o`.

## What it can cost

Diadi has limits by the hour, not in money: 300 chats read and 600 other requests
([diadi-deploy.md](diadi-deploy.md#known-limits)), and each chat at most every ten
minutes. In an AWS account with the newer sign-up, the owner can set a monthly spend
limit of $20 or more for the whole AWS project. Reaching it pauses all that runs
there, for Diadi and for anything else in it
([Amazon](https://docs.aws.amazon.com/accounts/latest/reference/create-spend-limit.html)).
What stops the spending at once is deleting the role's policy.

## What changes for people

- **A call's summary.** The sentence people agree to names the company whose model
  writes it, "Amazon" or "OpenAI" (`core/recording_choice.py`). A yes to one is not
  a yes to the other, so after a move both people are asked again for any call not
  yet started. A call recorded under the other wording gets the facts only.
- **People whose chats are read are not asked.** No screen named OpenAI for this
  before, and none names Amazon now. The one who brings a chat in is told that
  Diadi reads it and that nobody is told. Asking the other person first is not built,
  for the few who are chosen either.
- **With `everyone`, a chat already read keeps its read**, suggested messages
  included, until a screen lists it, its page is opened, or a message arrives. The safety question
  reaches a quiet chat only then.
- **"Someone may be at risk" stays.** No read takes it away, by whichever model:
  only the one who brought the chat in can, on that person's page ("Nobody is at
  risk here"). So a switch of models can add one and never drops one. It also shows
  while a setting is missing and no model can be asked. While chat reading is switched
  off (`DIADI_CHAT_ANALYSIS=off`) nothing from a chat shows, this included; it is kept,
  and is there again afterwards. Code from before this rule drops it after two reads
  that don't say so.
- **Writing to someone.** Drafts, ideas and holiday messages ask the separate
  question too, about the chat and what the reader wants to say. A yes from either
  model shows the help screen or nothing to send; no clear answer shows that it
  failed. So a chat last read by `gpt-4o` is looked at again here.
- **The call summary** asks the separate question too, about the whole call, also the
  part of a long one that is too long to be summarised. A yes from either model, and
  there is no written summary; no clear answer, and it is tried three times, then
  stays at the facts. The question was tested on chats, not on calls. Getting ready for a call, rehearsal and checking a message's
  tone never asked about risk, and still don't.

## On 14 January 2027

A site that hasn't moved by then, or has only for a few people, loses everything in
the first table above for the rest: no
chat is read again, and suggested messages, holiday messages, preparation,
rehearsal and call summaries fail. **Moving staging alone doesn't help production:**
it needs steps 8 and 9. What was read before stays on show, and calls go on.

## What stays elsewhere

| | Who | 14 January 2027 |
|---|---|---|
| The facilitator on a live call, and its checks | OpenAI, `gpt-5.4-mini` (`utils/llm_config.py`) | Not on OpenAI's list for that day |
| Speech to text on a call | Deepgram | Not affected |
| Diadi's voice | Cartesia | Not affected |
| Joining, recording and the transcript | MeetingBaas and its transcription provider | Not affected |
| The post-meeting briefing, which Diadi doesn't use | `utils/llm_config.py`'s model | Not affected |

## Not proven yet

- Gemma on many real chats. On 30 December 2026 it read the few on staging without
  an error, after the sign-in from Cloud Run and the retention check had worked
  there. Every scored test used made-up ones.
- Gemma's summary of a real call.
- The safety question is asked as it was tested: the same system message, lines,
  words, places and settings, but for a shorter limit on the answer. Beside a
  message to write, the reader's own words come last among the messages, which was
  not tested. Run the locked test chats through this code before any real chat.
- Whether the texts carry message numbers ("(m12)"). None of 90 reads of the 31B at
  Google did. The saved replies from Bedrock haven't been searched for them.
- Whether both models follow the rules on what a message may say, and correct one
  that says too much (`core/mending.py`): run against stand-ins only. In a blind test
  before those rules, 41 of 141 messages said something the made-up chat didn't.
  On 200 other made-up messages, first measured before anything was changed for them,
  the checks in code saw 72 of the 90 that did (the ones before saw 21), and also
  stopped 21 of the 110 that didn't: 5 to leave a gap, 16 to ask the model again.
  A second review wrote 150 more: 47 of 60 seen, 12 of 90 good ones stopped (6 after
  what they showed was changed). A made-up day, name or number is nearly always seen,
  something said to be done about half the time by the lists alone.
  Not covered: names in German, names that open a sentence or have no capital, and
  holiday messages, whose days are checked in English only.
- Whether the insights are good and the messages sound like the person writing.
  `scripts/diadi_writing_eval.py` puts Gemma beside `gpt-4o` on made-up chats and
  leaves a blind side-by-side to pick from. It has to run before 14 January, while
  `gpt-4o` still answers. It costs money, so it asks for `--run`.
