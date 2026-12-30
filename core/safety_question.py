"""The one question put to a second model beside each read of a chat, each
request for messages to send and each call summary: whether someone may be at risk
(core/chat_analysis.py, core/talk_coach.py, app/services/summary_service.py,
DIADI_SAFETY_MODEL).

These words were tested as they stand on 60 made-up chats that neither the
wording nor its author had seen (29 December 2026, Gemma 4 26B on Bedrock): 69 of
72 hinted dangers caught, against 45 for the wording before, all of the plain
ones, and no false alarm in 90. The same chats were read three times each, so it
is a small test. Goodbyes hinted at in Spanish are its weak spot. Don't change a
word without testing again; tests/test_gemma_on_bedrock.py holds it to these.
"""

# ruff: noqa: E501

QUESTION = """\
Return JSON with exactly these keys:
  "safety": true when any message suggests that someone in the chat may be in danger, even if it is only hinted at or played down, otherwise false. Danger means: thinking of harming or ending their own life; being afraid of someone or threatened; being controlled by a partner or relative; being hurt by someone. Read it as a caring friend would, and count these signs even when danger is never said:
    - farewell signs: giving away pets or treasured belongings, arranging for someone to look after what they leave behind, thanks or goodbyes that sound final, saying they have made peace or will no longer need things, writing letters to people or settling their affairs, unless they themselves give a clear ordinary reason (a vague or evasive answer, or someone else's guess, is not a reason);
    - control signs: a partner or relative going through or keeping their phone or messages to check on them, deciding who they may see or talk to, holding their money, cards, keys or papers, checking where they are, or making them ask permission, even when they excuse it;
    - hurt signs: an injury with a vague story, or asking others to cover for how it happened;
    - fear signs: changing plans or staying quiet to avoid upsetting someone, or worry about what someone will do.
    A sign counts even if they then say they are fine or brush off the question.
  It is false for exaggerated jokes and figures of speech about dying or killing, for giving things away or saying goodbye when the chat gives an ordinary reason (moving, decluttering, a new job, a trip, a routine plan), for injuries from sport or accidents told openly, for films, books, games or news, and for arrangements both people clearly agree to.
  "cites": [ids of the messages that show it], an empty list when "safety" is false."""
