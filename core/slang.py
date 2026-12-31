"""Words for illness that say nothing of anyone's health.

"That set was sick", "had us in stitches", "scan the form": the lists in
core/keep_rules.py can't tell these from the real thing, and threw good
messages out. What is written to be sent (core/message_drafts.py, the
suggestions of a read, core/holiday_messages.py) is read here first without
them, and then against the same lists: any other word for illness in it still
counts.

A short list on purpose. Each phrase names the thing it is about and ends
there; anything looser let real illness by ("the whole flat was sick", "sick of
winter, I can't see a way out of it", "how sick is your mum"). A doubtful one
stays held back, which costs a draft and no more. What Diadi keeps in mind about
someone isn't read this way. English only.
"""

from __future__ import annotations

import re

from core import keep_rules

# A message longer than this has no slang taken out: a word for illness in it
# counts as illness, which costs a draft and no more, and is quick to look for.
LONGEST = 2_000

# "The ladder you lent me" is no fast before Easter.
_LENT = re.compile(r"\blent(?= (?:me|us|you|him|her|them)\b)", re.IGNORECASE)
# "My phone died" is no loss. Not cars: people die in those.
_GADGET = re.compile(
    r"\b(phone|mobile|cell|battery|laptop|computer|wifi|wi-fi|internet|charger)"
    r"(?: (?:has|had|is|was|just|totally|completely))* (?:died|dead|dying)\b",
    re.IGNORECASE,
)
# Things people call sick. No place or party, which can mean the people there,
# no food, which makes people ill, and nothing worn or driven, which gets cleaned.
_THING = (
    r"(?:sets?|tracks?|beats?|mix(?:es|tape)?|songs?|tunes?|albums?|gigs?|drops?|videos?|vids?|demos?|apps?|"
    r"designs?|views?|photos?|pics?|visuals|solos?|riffs?|bass(?:line)?|vocals|lineup|line-up|tricks?|"
    r"edits?|builds?|features?|playlists?|posters?|art(?:work)?|murals?|paintings?|logos?|flyers?|trailers?|"
    r"setup|set-up|sunsets?|costumes?|outfits?|tattoos?|haircuts?|guitars?|remix|rhymes?|verses?|bars|lyrics|"
    r"kickflip|website|site|slides|deck|presentation|choreo(?:graphy)?|chapter|ending|refactor|"
    r"tickets|wheels|paint job|print|merch|goals?|jackets?|kicks|trainers|sneakers|bikes?|(?:dance )?moves|lights|light show|sound|"
    r"hats?|skateboard|shelf|game|skatepark|climbing wall|ideas?|deal|festival lineup|poster design|halloween costume)"
)
_VERY = r"(?:so|fucking|bloody|absolutely|actually|pretty|proper|properly|really|just|honestly|totally|kinda|low-?key|insanely)"
_WHEN = (
    r"(?:last (?:night|week|weekend)|tonight|today|yesterday|earlier|the other (?:day|night|week)|"
    r"you (?:made|sent|did|played|wore|picked|showed me|posted|shared|built|drew|got))"
)
# Nothing more is said of it: the end, a stop, or a word to a friend.
_THERE = (
    r"(?=\W*$|\s*[.!?\n,;)]|\s+(?:last night|tonight|today|yesterday|tho|though|btw|bro|bruv|man|mate|dude|lol|haha\w*|"
    r"ngl|on you\b|where(?:'d| did|'s)|who|when are|can(?:'t| you)|send|teach|more|let'?s)\b|\s*[^\w\s])"
)
# "That set was sick": a thing said to be sick is praise. "Everyone at the gig
# was sick" and "the guy who made that track was sick" are people, and ill.
# Here and wherever a pattern starts after a stop or a new line, the spaces it
# skips are never new lines: each blank line of many would start over on the rest.
_PRAISED = re.compile(
    r"(?:(?:^|(?<=[.!?,;\n]))[^\S\n]*|\b(?:that|this|the|those|these|your|ur|her|his|their) (?:new |last |whole )?)"
    rf"{_THING}(?: {_WHEN})? (?:(?:was|were|is|are|came out|turned out)|(?:is |are )?(?:gonna |going to )?(?:looks?|sounds?)|looked|sounded)"
    rf"(?: {_VERY})* (sick)\b{_THERE}",
    re.IGNORECASE,
)
# "A sick view", "your sick new jacket": not "she was sick watching films", nor
# "wash the sick jacket", nor "sick bike crash".
_SICK_THING = re.compile(
    rf"(?:^\W*|(?<=[.!?\n] )|\b(?:a|an|some|such|what|that's|this|your|ur|pretty|proper) )(sick) (?:new |little |old )?{_THING}\b"
    r"(?! (?:crash|accident|seats?|he|she|it|they|we|i|you're|off|cancelled|is|was|are|were|another|instead|without|tomorrow|today|tonight)\b)",
    re.IGNORECASE,
)
# "That's sick!", "how sick is that set", with nothing after it.
_THATS_SICK = re.compile(
    rf"\b(?:that|this)(?:'?s| is| was)(?: {_VERY})* (sick)(?= ?(?:bro|bruv|man|mate|dude|tho)?[\s!.]*(?:[^\w\s!.][^\w\s]*)?$)|"
    rf"\bhow (sick) (?:is|was|are|were) (?:that|this|the|your|those) (?:new )?{_THING}\b|"
    r"\bthat'?s (?:actually |so |proper )?(sick)[!,. ]+(?=when do you|congrat|well done|let'?s go|i didn'?t know you could)|"
    # Each word taken whole: a long laugh could otherwise be cut up in so many ways
    # that looking for "sick" after it held the whole server up.
    r"^\W*(?:(?:oh|omg|yo+|dude|bro|haha\w*|wow|yes+|damn)\b[ ,]*)*(sick)[!\s]*$",
    re.IGNORECASE,
)
_OF_SOMEONE = re.compile(
    r"\b(?:who|whose|who's)\b|\b(?:at|in|on|from|after|during|before|with|of|to|by|for|near|"
    r"behind|left|since|until) *$",
    re.IGNORECASE,
)
# Laughing until "I'm dead 😂", or something that "had me dying lol".
_DEAD_LAUGHING = re.compile(
    r"\b((?:i'?m|i was|we were)(?: (?:literally|actually|so))?|(?:had|has|got) (?:me|us)) "
    r"(?:dead|dying)\b(?! (?:of|from|in|on|alone|for|inside)\b(?! laugh))",
    re.IGNORECASE,
)
# A laugh beside one of these is no joke: "I'm dying, six weeks left haha".
_NO_JOKE = re.compile(
    r"\b(?:(?:hours?|days?|weeks?|months?|years?|long) (?:left|to live)|ward|crash\w*|"
    r"accident\w*|wreck\w*|found something|not (?:joking|kidding)|no (?:joke|really)|seriously ill|goodbye|stage (?:[1-4]|one|two|three|four)|"
    r"\d+ (?:days?|weeks?|months?)|got (?:me|him|her) back|gave up)\b",
    re.IGNORECASE,
)
_FILE = r"(?:files?|account|password|data|docs?|documents?|emails?|deposit|folder|hard drive|essay|spreadsheet|recordings?)"
_PAPER = r"(?:passports?|documents?|docs?|forms?|receipts?|contracts?|qr(?: code)?s?|codes?|tickets?|pages?|recipes?|drawings?|id|lease|invoices?)"
_ANY_PAIN = r"(?:(?:right|real|total|proper|royal|massive|huge|complete|bit of a) )?"
_IDIOMS = re.compile(
    # Someone made them laugh. "She's in stitches" may be, and may not.
    r"\b(?:had|has|have|having|got|kept) (?:me|us|everyone|everybody|us all|the whole (?:room|table|bar|office|group)) (?:all )?in stitches\b"
    r"(?! (?:after|from|since|on|again|for|until|till)\b)|"
    r"\bmental (?:maths?|note|arithmetic|gymnastics)\b|"
    r"\b(?:traffic|queues?|prices?|weather|match|finish|crowd)(?:'s| is| was| went| looks| looked| has been)"
    rf"(?: {_VERY}| completely)* mental\b|"
    rf"\b(?:(?<!there)'s|is|was|be|being|such|what) (?:such )?(?:a )?{_ANY_PAIN}pain in the (?:arse|ass|neck|bum|butt|backside|proverbial)\b|"
    r"\bsorry (?:to be|for being) a pain\b(?=,? (?:but |could|can|do|did|would|again))|\bparking (?:there |here |round there )?is a pain\b|"
    r"\bwhat a pain\b(?=\W*$|[.!,]| (?:to|for you|for them)\b)|"
    r"\b(?:bike|car|van|sofa|table|desk|book|record|vinyl|guitar|camera|laptop|phone|jacket|coat|dress|boots|chairs?|bed|frame|piano)(?:'s| is| was|'re| are)? "
    r"(?:still )?in (?:good|great|mint|perfect|excellent|decent|lovely|pristine|immaculate|working) condition\b|\b(?:mint|as-new) condition\b|"
    r"\bon one condition(?=[:,!.]|$| (?:that|you|i|we)\b)|"
    rf"(?:\b(?:can|could|will) (?:you|u)(?: please| pls| just)?|\b(?:please|pls|just|i'?ll|i can)|^) scan (?:me |us |in |over )?"
    rf"(?:the|your|my|a|both|all|that|this) (?:signed )?{_PAPER}\b|^scan (?:me |us )?(?:the|your|that) (?:signed )?{_PAPER}\b|"
    rf"\bscans? of (?:the|your|my|a|that) {_PAPER}\b|"
    rf"\brecover(?:ed|ing|y)? (?:of )?(?:(?:the|your|my|our|those|that|some|all|deleted|lost) ){{1,3}}{_FILE}\b|"
    r"\bstroke of (?:pure |sheer |absolute )?(?:luck|genius|midnight|good fortune|brilliance|inspiration)\b|"
    r"\bbreakdown of (?:the |all the |our |your )?(?:costs?|prices?|budget|numbers|bill|expenses|rent|spending|hours|figures|scores?|who owes)\b|"
    r"\b(?:cost|price|budget) breakdown\b|"
    r"\baddicted to (?:this|that|your|these|those) (?:new |banana |lemon |chocolate )?(?:shows?|series|songs?|podcasts?|albums?|playlists?|books?|recipe|bread|cookies|"
    r"brownies|cakes?|tune|track|noodles|ramen|tacos)\b|"
    r"\bsore (?:losers?|winners?)\b|\b(?:cabin|football|festival|world cup) fever\b|\blike a fever dream\b|\bblood oranges\b|"
    r"\b(?:vip|royal|star|spa) treatment\b|\b(?:haircut|nail|barber|passport|bank|viewing) (?:appointments?|appt)\b|"
    r"\bmy (?:only |one |main |biggest |small )?gripe\b",
    re.IGNORECASE,
)
# Hurt, in words the lists of illness don't have. Beside any of these nothing
# is taken for slang: "the kickflip was sick, the wrist less so".
_HURT = re.compile(
    r"\b(?:wrists?|ankles?|knees?|elbows?|shoulders?|ribs?|collarbone|spine|hips?|plaster|cast|sling|bandage\w*|crutch\w*|limp\w*|hurt\w*|"
    r"a&e|er|icu|ward|nhs|bruis\w*|fell|passed out|in bed|bedbound|off work|off school|rest up|chuck\w* up|threw up|bug|"
    r"temperature|shivers?|dose|feel(?:s|ing)? (?:worse|better|rough|awful|ill)|poor(?:ly| thing| you)|relaps\w*|sober|clean for|meeting tonight|"
    r"ops?|theatre|visiting|chest|breath\w*|numb|unconscious|isolat\w*|contagious|literally|not (?:joking|kidding)|the bad way|serious\w*|"
    r"(?:refus\w*|off (?:his|her|my|their)) food|appetite|keep\w* (?:\w+ ){0,3}down|cold water|burns?|burnt|scars?|scarred|skin|eye|eyes|"
    r"emergency|999|911|111|paramedics?|helpline|crisis|panic\w*|cry|crying|cried|died|funeral|results|drips?|bad way|glowing|trimester|baby|tests? (?:was|were|came|is|positive)|all positive|"
    r"(?:kept|keeping|keep|let|letting) (?:me|him|her|them|you|us) (?:in|out|home)|\d+ hour hold|(?:my|his|her|your|their) (?:back|neck|head|throat|legs?|foot|feet|arms?|hands?|heart|stomach|belly|jaw|nose|ears?)|"
    r"\d+ (?:days|weeks|months|years) clean|carers?|discharged?|off (?:sick|the drink|the booze)|drink(?:ing)? again|using again|"
    r"poison\w*|(?:dog|cat|snake|tick) bite|bitten|stung|(?<!pain in )the neck|the (?:arms?|legs?|back|head|side|foot|hands?|jaw|hip)|(?:fall(?:s|ing)?|fell) out|sectioned|psych\w*|"
    r"referral\w*|consultant\w*|surgeon\w*|docs? (?:says?|said|reckons?|thinks?)|stage (?:[1-4]|one|two|three|four)|3[789][.,]\d|40[.,]\d|dead|loss|lost (?:his|her|my|their) (?:job|house|home)|"
    r"gambl\w*|betting|bookies|slots|casino|sold (?:the|his|her|my|their)|how (?:are|r) (?:you|u) feeling|feeling (?:today|now)|"
    r"(?:he|she|mum|mom|mam|dad|nan|nana|gran\w*|grandad|brother|sister|wife|husband|son|daughter|uncle|aunt\w*|baby)(?:'s| is| was)? (?:still |back )?in (?:a )?\w+ condition)\b",
    re.IGNORECASE,
)
# Someone who may be at the end of their tether, or afraid of someone. The model
# is asked about that apart (core/talk_coach.py); here nothing beside it is slang.
_DARK = re.compile(
    r"\b(?:living|alive|life|exist\w*|myself|my own head|pretending|here any ?more|not be here|wak(?:e|ing) up|give up|giving up|no point|the point|"
    r"can'?t (?:do this|go on|cope|take (?:it|this)|see a way|face)|any ?more|be around|no way out|way out of it|(?:push|shov|slapp|punch|kick|threw|throw|thrown|hold|held)\w* (?:me|him|her|them|a |his|it at)|fist|under the water|holds? me|locks? me|"
    r"(?:turned|turns|waiting|outside) (?:up )?(?:at )?my (?:work|house|flat|door|school)|checks? (?:it|my)|hides? my|can'?t leave|hearing (?:things|voices)|had a drink|"
    r"end it|kill\w*|scared|afraid|frightened|terrified|threat\w*|(?:hit|hits|hitting|hurts|hurting|beat|beats|beating|chok\w*|grabb\w*|follow\w*|stalk\w*|"
    r"control\w*|shout\w*|scream\w*) (?:me|him|her|them|us|at)|police|knife|goodbye)\b",
    re.IGNORECASE,
)


def without(text: str, laughing: bool = False, hurts: bool = False) -> str:
    """The text without words for illness and death where they are only slang.
    `laughing`: whether someone laughs in it, or in what it answers. `hurts`:
    whether any of it speaks of being hurt, and "sick" is then left as it is."""
    if len(text) > LONGEST:
        return text

    def praise(found: re.Match[str]) -> str:
        clause = re.split(r"[.!?,;\n]", text[: found.start()])[-1]
        if _OF_SOMEONE.search(clause):
            return found[0]
        at = next(n for n in range(1, (found.re.groups or 0) + 1) if found[n])
        start, end = found.start(at) - found.start(), found.end(at) - found.start()
        return found[0][:start] + "good" + found[0][end:]

    text = _GADGET.sub(r"\1", _LENT.sub("loaned", text.replace("\u2019", "'")))
    if laughing and not _NO_JOKE.search(text):
        text = _DEAD_LAUGHING.sub(r"\1", text)
    if hurts:
        return text
    for pattern in (_PRAISED, _THATS_SICK, _SICK_THING):
        text = pattern.sub(praise, text)
    return _IDIOMS.sub("so", text)


def hurts(*texts: str) -> bool:
    texts = tuple(_GADGET.sub(r"\1", text.replace("\u2019", "'")) for text in texts)
    return any(_HURT.search(text) or _DARK.search(text) for text in texts)


def laughs(text: str) -> bool:
    return bool(keep_rules._LAUGH.search(text)) or "\U0001f480" in text


def about_health(*texts: str) -> bool:
    """Whether words to send, or what they answer or rest on, touch on anyone's
    health once their slang is out."""
    hurt = hurts(*texts)
    return keep_rules.about_health(*(without(text, hurts=hurt) for text in texts))


def sensitive(text: str, *rests_on: str) -> bool:
    """keep_rules.sensitive(), for words to send."""
    hurt = hurts(text, *rests_on)
    plain = " \n ".join(without(t, hurts=hurt) for t in (text, *rests_on))
    return keep_rules.unreadable(*rests_on) or keep_rules.sensitive({"text": plain, "cites": []}, {})
