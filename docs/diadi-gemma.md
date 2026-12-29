# Gemma on Amazon Bedrock

How to move the text model ([diadi-text-model.md](diadi-text-model.md)) from
OpenAI's `gpt-4o`, which is shut off on 14 January 2027, to Google's open Gemma 4
at Amazon Bedrock, and back. Nothing here is on until the settings are made.

| Model | What it is asked |
|---|---|
| `google.gemma-4-31b` | Everything the text model does: reading a chat, suggested messages, preparation, rehearsal, call summaries |
| `google.gemma-4-26b-a4b` | One question beside each read of a chat: whether someone may be at risk (`core/safety_question.py`) |

## What the code holds to

- **Nothing is sent unless Amazon keeps nothing.** Before every request Diadi
  reads its Bedrock project's setting. Unless data retention is `none`, or if
  Amazon doesn't say, it sends nothing and the log says so (`utils/bedrock.py`).
  `none` means neither what is sent nor the answer is stored, except what
  Amazon's terms say about material flagged as child sexual abuse
  ([Amazon](https://docs.aws.amazon.com/bedrock/latest/userguide/data-retention.html)).
- **No stored key.** Cloud Run's own Google identity is swapped for AWS keys that
  last an hour, for a role that can ask these two models in this one project and
  read that project's settings, and nothing else.
- **Danger from either model counts**, also when the other failed. A no takes both:
  a missing, broken or late answer from either makes the read a failed one.
- **No JSON mode at Amazon.** With `response_format` on, about half of the 31B's
  answers were broken scraps; without it none of 270 were, inside a code fence.
- **No second choice.** If Amazon is down, a read fails. Nothing goes to OpenAI
  instead.

## Setting it up

One time, by the owner of the AWS account, in the region Diadi will use
(`us-east-2` below). `<account>`, `<project>` and `<number>` stand for values
that must not be written into this public repository.

1. **A Bedrock project called `diadi`, set to keep nothing.** There is no screen
   for this setting; it takes a call with a Bedrock API key that may create
   projects:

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
   number is enough. Anything else in the Google project that runs as it could
   take on the role too, so an identity of Diadi's own is safer.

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
         "Action": "bedrock-mantle:GetProject",
         "Resource": "arn:aws:bedrock-mantle:us-east-2:<account>:project/<project>"
       }
     ]
   }
   ```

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

   The identity from step 2 has to be able to read it, as it does the others.

5. **Repository variables** (GitHub, Settings, Secrets and variables, Actions,
   Variables), the first one first:

   | Variable | Value |
   |---|---|
   | `DIADI_TEXT_MODEL_ONLY` | `staging`: production releases ignore the rest until it is removed |
   | `DIADI_BEDROCK_PROJECT` | `proj_...` |
   | `DIADI_SAFETY_MODEL` | `google.gemma-4-26b-a4b` |
   | `DIADI_TEXT_MODEL_EFFORT` | `none` |
   | `DIADI_TEXT_MODEL` | `google.gemma-4-31b` |
   | `DIADI_TEXT_MODEL_URL` | `https://bedrock-mantle.us-east-2.api.aws/openai/v1` |

6. **Deploy staging** (run its last deploy again). From then on, chats opened on
   staging go to Amazon, and **staging holds a copy of production's real chats**.
   Its log says at the start `Amazon: signed in, and the project keeps nothing`,
   or `nothing will be sent` and why. No model is asked for that.

7. **Production**: remove `DIADI_TEXT_MODEL_ONLY`, then deploy.

## Going back

Clear `DIADI_TEXT_MODEL_URL` and `DIADI_TEXT_MODEL` and deploy again; the other
settings do nothing without them. Diadi is then on `gpt-4o`, until 14 January
2027. After that day `DIADI_TEXT_MODEL` has to name another model, or
`DIADI_CHAT_ANALYSIS=off` pauses chat reading. Notes already kept stay readable
either way. To shut Amazon's side at once, delete the role.

## What changes for people

- **A call's summary.** The sentence people agree to names the company whose model
  writes it, "Amazon" or "OpenAI" (`core/recording_choice.py`). A yes to one is not
  a yes to the other, so after a move both people are asked again for any call not
  yet started. A call recorded under the other wording gets the facts only.
- **People whose chats are read are not asked.** No screen named OpenAI for this
  before, and none names Amazon now. The one who brings a chat in is told that
  Diadi reads it and that nobody is told. Asking the other person first is not built.
- **Chats already read keep their read** until a new message arrives. So the
  safety question reaches a quiet chat only when it is read again.
- **Writing to someone** has only the 31B's own answer on whether someone may be
  at risk. The separate question is asked with the read of the chat.

## What stays elsewhere

| | Who | 14 January 2027 |
|---|---|---|
| The facilitator on a live call, and its checks | OpenAI, `gpt-5.4-mini` (`utils/llm_config.py`) | Not on OpenAI's list for that day |
| Speech to text on a call | Deepgram | Not affected |
| Diadi's voice | Cartesia | Not affected |
| Joining, recording and the transcript | MeetingBaas and its transcription provider | Not affected |
| The post-meeting briefing, which Diadi doesn't use | `utils/llm_config.py`'s model | Not affected |

## Not proven yet

- The sign-in from Cloud Run to AWS, and the answer to the retention check, have
  only been run against stand-ins made from Amazon's documentation. The signature
  matches Amazon's published test cases.
- The safety question was tested with these words, before and after the messages.
  The rest of that call (the system message, the lines above the messages) was
  rebuilt here, not copied from the test. Run the locked test chats through this
  code before any real chat.
- Whether the insights are good and the messages sound like the person writing.
  `scripts/diadi_writing_eval.py` puts Gemma beside `gpt-4o` on made-up chats and
  leaves a blind side-by-side to pick from. It has to run before 14 January, while
  `gpt-4o` still answers. It costs money, so it asks for `--run`.
