"""Words for illness that say nothing of anyone's health.

"That set was sick", "had us in stitches", "scan the form": the lists in
core/keep_rules.py can't tell these from the real thing, and threw good
messages out. What is written to be sent (core/message_drafts.py, the
suggestions of a read, core/holiday_messages.py) is read here first without
them, and then against the same lists: any other word for illness in it still
counts. Only the plainest phrases are here, each with what makes it slang, so
a doubtful one stays held back: "she was sick on the track", "sick all night
haha", "the pain is back".

What Diadi keeps in mind about someone isn't read this way: there a harmless
point left out now and then is the right way round. English only.
"""

from __future__ import annotations

import re

from core import keep_rules

# "The ladder you lent me" is no fast before Easter.
_LENT = re.compile(r"\blent(?= (?:me|us|you|him|her|them|my|your|our|his|the|a|out)\b)", re.IGNORECASE)
# "My phone died" is no loss. Not cars: people die in those.
_GADGET = re.compile(
    r"\b(phone|mobile|cell|battery|laptop|computer|wifi|wi-fi|internet|charger)"
    r"(?: (?:has|had|is|was|just|totally|completely))* (?:died|dead|dying)\b",
    re.IGNORECASE,
)
# Things people call sick, none of them alive.
_THING = (
    r"(?:sets?|tracks?|beats?|mix(?:es|tape)?|songs?|tunes?|albums?|gigs?|shows?|party|drops?|videos?|vids?|demos?|apps?|"
    r"designs?|views?|photos?|pics?|visuals|spots?|jackets?|kicks|cars?|games?|goals?|moves?|solos?|riffs?|bass(?:line)?|"
    r"vocals|lineup|line-up|festival|venue|tricks?|shots?|edits?|builds?|features?|code|scripts?|playlists?|posters?|art(?:work)?|"
    r"murals?|paintings?|drawings?|covers?|logos?|flyers?|trailers?|films?|movies?|episodes?|series|burgers?|food|ramen|tacos?|"
    r"pizzas?|cakes?|curry|place|flat|apartment|house|studio|setup|set-up|bikes?|boards?|waves?|slopes|hikes?|trip|holiday|sunsets?|"
    r"ideas?|deal|costumes?|outfits?|fits?|trainers|sneakers|shoes|boots|hats?|coats?|dress(?:es)?|tattoos?|haircuts?|guitars?|remix|"
    r"rhymes?|verses?|bars|lyrics|finish|save|catch|kickflip|website|site|slides|deck|presentation|speech|performance|"
    r"choreo(?:graphy)?|dance|chapter|ending|wall|skatepark|park|pitch|stadium|function|refactor|combo|dish|sauce|starter|dessert|"
    r"brisket|barbecue|bbq|menu|cocktails?|coffee|bar|club|rooftop|hotel|villa|beach|road|shelf|table|garden|mug|pot|bowl|vase|"
    r"playthrough|seats|tickets|wheels|paint job|colou?rs?|print|merch|hoodies?|tees?|shirts?|lights|sound)"
)
_VERY = r"(?:so|too|fucking|bloody|absolutely|actually|pretty|proper|properly|really|just|honestly|well|totally|kinda|low-?key|insanely)"
_WHEN = (
    r"(?:last (?:night|week|weekend)|tonight|today|yesterday|earlier|the other (?:day|night|week)|(?:on )?(?:mon|tues|wednes|thurs|fri|satur|sun)day(?: night)?|"
    r"you (?:made|sent|did|played|wore|picked|showed me|posted|shared|built|drew|got))"
)
# What follows makes it illness, or being fed up, which has its own line below.
_NOT_ILL = r"(?! (?:of|with|and|for|from|again|all|since|in|on|to|leave|day|days|note|bag|as|bed|after|over|before|by|until|that week|(?:all )?last week|this week)\b)"
# "The whole house was sick", "our flat was sick": the people in it.
_ALL_OF_THEM = (
    r"(?!(?:(?:the|this|that|my|our|your|his|her|their) )?(?:whole|entire|half(?: the| of the)?) (?:house|flat|apartment|place|party|bar|club|"
    r"hotel|villa|studio|festival|function|show|venue|dance|park|beach|table|pitch|lineup|line-up|performance|car|trip)\b|"
    r"(?:my|our|his|her|their) (?:\w+ )?(?:house|flat|apartment|place|table)\b)"
)
# "That set was sick": a thing said to be sick is praise. "Everyone at the party
# was sick" and "the guy who made that track was sick" are people, and ill.
_PRAISED = re.compile(
    r"(?:(?:^|(?<=[.!?,;\n]))\s*" + _ALL_OF_THEM + r"|"
    r"\b" + _ALL_OF_THEM + r"(?:that|this|the|those|these|your|ur|my|his|her|their|our|it's a|what a) (?:[\w'-]+ )?)"
    rf"{_THING}(?: {_WHEN})? (?:(?:was|were|is|are|came out|turned out)(?: {_VERY})* (sick)\b{_NOT_ILL}|"
    rf"(?:(?:is |are )?(?:gonna |going to )?(?:looks?|sounds?)|looked|sounded)(?: {_VERY})* (sick)\b(?! (?:of|from|again)\b))",
    re.IGNORECASE,
)
# "A sick view", "your sick new jacket".
# Not "the sick bowl" or "sick puppy photos".
_SICK_THING = re.compile(
    rf"\b(sick)(?: (?:new|little|old|ass|(?!sibling|darling)\w+ing|(?!(?:bab|pupp|kitt|famil|dadd|mumm|momm|nann|grann|bunn|bod|gu|bo|lad)y\b)\w+y))? "
    rf"(?!(?:bowl|pot|pots|bowls|house|flat|apartment|place)\b)(?={_THING}\b)",
    re.IGNORECASE,
)
# "That's sick!", "how sick is that". "It" and people can be ill.
_THATS_SICK = re.compile(
    rf"\b(?:that|this|which)(?:'?s| is| was| looks?| looked| sounds?| sounded|'?ll be| will be|'s gonna be)(?: {_VERY})* (sick)\b{_NOT_ILL}|"
    r"\bhow (sick) (?:is|was|are|were|does|did) (?:that|this|the|your|those)\b|"
    # On its own, called out.
    r"^\W*(?:(?:oh|omg|yo+|dude|bro|mate|man|haha\w*|lol|wow|ok|okay|yes+|ah|damn) ?,? ?)*(sick)(?:,? (?:one|bro|bruv|man|mate|dude|news))?!",
    re.IGNORECASE,
)
# Fed up with something everyday. Only these: "sick of living", "sick of him
# shouting" and "sick of feeling like this" are no figure of speech to wave through.
_SICK_OF = re.compile(
    r"\b(sick)(?: and tired| to death)? of (?:all )?(?:(?:this|that|the|these|those|my|your|our|bloody|fucking|having|eating|making|doing|seeing|hearing|listening to|"
    r"waiting for|cooking|talking about|looking at|getting|watching|carrying|cleaning|paying for) ){0,3}(?:\w+ )?"
    r"(?=(?:rain\w*|weather|cold|snow|heat|winter|summer|wind|mud|grey|dark (?:mornings|evenings)|traffic|trains?|tubes?|bus(?:es)?|commut\w*|queues?|roadworks|parking|"
    r"emails?|(?:group )?chats?|meetings?|spreadsheets?|slides|decks?|zoom|teams|calls|admin|paperwork|homework|revision|deadlines?|invoices?|adverts?|ads|spam|passwords?|updates|"
    r"leftovers|pasta|rice|soup|turkey|sandwiches|salads?|porridge|chicken|cook|cooking|dishes|washing(?:[- ]up)?|laundry|ironing|hoovering|tidying|diy|boxes|packing|"
    r"unpacking|painting|noise|drilling|seagulls|pigeons|song|songs|playlist|film|show|series|game|football|cricket|politics|news|telly|jokes?|puns|memes|"
    r"carols|christmas music|mince pies|wifi|printer|phone|laptop|app|website|sofa|wallpaper|carpet|curry|pizza|takeaways?|coffee|tea|toast|beans)\b)",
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
_BODY = (
    r"(?:baby|brain|heart|head|knees?|back|chest|hips?|leg|foot|feet|arm|hand|wrist|ankle|neck|shoulder|lungs?|liver|kidneys?|"
    r"stomach|bump|womb|breasts?|spine|eyes?|teeth|body|lump|him|her|me)"
)
_FILE = (
    r"(?:files?|photos?|pictures?|pics|account|password|data|docs?|documents?|chats?|emails?|laptop|phone|money|deposit|costs|"
    r"ball|code|notes|drafts?|recordings?|videos?|folder|hard drive|drive|essay|spreadsheet)"
)
_PAPER = r"(?:passports?|documents?|docs?|forms?|receipts?|contracts?|qr(?: code)?s?|codes?|tickets?|letters?|photos?|pages?|recipes?|drawings?|id|lease|invoices?)"
_IDIOMS = re.compile(
    r"\b(?:had|have|has|having|got|left|kept|keeps|'ve|'s) (?:(?!been\b)\w+ ){1,3}in stitches\b|"
    r"\b(?:we|everyone|everybody|i|you|they|all of us)(?:'re|'m| were| was| are)? (?:all |both |literally |actually |absolutely |proper )*in stitches\b"
    r"(?! (?:from|since|on|again|for|until|till)\b)|"
    # The crowd or the week, never a person.
    r"\bmental (?:maths?|note|image|picture|arithmetic|list|gymnastics)\b|"
    r"\b(?:that|this|it|traffic|queues?|weekend|week|day|party|night|gig|show|crowd|place|prices?|weather|town|work|game|match|finish|ending)"
    rf"(?:'s| is| was| went| looks| looked| sounds| sounded| has been)(?: {_VERY}| completely)* mental\b(?! \w+(?:ness|health))|"
    r"\ba (?:(?:right|real|total|proper|royal|massive|huge|complete|such|bit of a) )?pain in the (?:arse|ass|neck|bum|butt|backside|proverbial)\b|"
    r"\b(?:what|such|bit of|be|being|is|was|'s) a (?:(?:right|real|total|proper|royal|massive|huge|complete|bit of a) )?pain\b"
    r"(?! (?:in|when|that|every|again|down|across|behind|under|and)\b)|"
    r"\b(?:good|great|mint|perfect|excellent|decent|lovely|pristine|immaculate|working|used|original|as-new) condition\b|"
    r"\b(?:on|under) (?:one |the |that )?condition(?= that\b| you\b| i\b| we\b|[:,!.]|$)|\bcondition of (?:the|your|my|that) (?:car|van|bike|flat|house|sofa|book|phone|laptop|room|kitchen|garden|roads?|guitar)\b|"
    # "They want to scan it again" is a doctor.
    r"\b(?:can|could|will) (?:you|u) scan (?:and |in |over )?(?:it|them|this|that|those)\b(?! again\b)|\b(?:i'?ll|i can|i|please|pls|let me|lemme|just) "
    r"scan(?:ned)? (?:and |in |over )?(?:it|them|this|that|those)\b(?! again\b)|"
    rf"\bscan(?:ned|ning)? (?:and |in |over )?(?:(?:the|your|my|a|both|all) (?:\w+ )?{_PAPER})\b(?! {_BODY})|"
    rf"\b{_PAPER} scans?\b|\bscans? of (?:the|your|my|a|that) (?:\w+ )?{_PAPER}\b|\b(?:can you|could you|i'?ll|i can|please|just) scan (?:and|in|over)\b|"
    rf"\brecover(?:ed|ing|y)? (?:of )?(?:(?:the|your|my|our|those|that|some|all|deleted|lost) ){{0,3}}{_FILE}\b|"
    r"\b(?:the )?stroke of (?:pure |sheer |absolute )?(?:luck|genius|midnight|good fortune|brilliance|inspiration)\b|"
    r"\b(?:cost|price|budget|full|quick|rough|detailed)? ?breakdown of (?:the |what |who |how |all |our |your )?(?:costs?|prices?|budget|numbers|bill|expenses|rent|plan|week|day|trip|tasks?|we|owes|much|spending|hours|figures|scores?)\b|"
    r"\b(?:cost|price|budget) breakdown\b|"
    r"\baddicted to (?:(?:this|that|your|the|these|those|my|a) )?(?:\w+ ){0,2}(?:shows?|series|songs?|podcasts?|albums?|coffee|chocolate|tacos|playlists?|"
    r"books?|recipe|cookies|brownies|cakes?|sudoku|wordle|crosswords?|tune|track|crisps|noodles|ramen|pottery|climbing|running|padel|tennis|knitting)\b|"
    r"\bsore (?:losers?|winners?)\b|\b(?:cabin|football|festival|world cup) fever\b|\bfever dreams?\b(?! (?:all|last|every|again|and)\b)|\bblood oranges?\b|"
    # "A bit rash" of someone, but "she's got a little rash".
    r"(?:(?<!there)'s|\b(?:is|was|were|be|being|been|seems?|seemed|sounds?|sounded|looks?)) (?:a (?:bit|tad)|too|very|rather) rash\b(?! (?:on|all|over|again|from|with)\b)|"
    r"\b(?:vip|royal|star|spa) treatment\b|\b(?:hair|haircut|nail|barber|passport|visa|bank|tattoo|viewing) (?:appointments?|appt)\b|"
    r"\b(?:my|the|one|only|main|biggest|small|no|any|a) (?:\w+ )?gripes?\b",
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
    r"end it|kill\w*|scared|afraid|frightened|terrified|threat\w*|(?:hit|hits|hitting|hurts|hurting|beat|beats|beating|chok\w*|grabb\w*|follow\w*|stalk\w*|"
    r"control\w*|shout\w*|scream\w*) (?:me|him|her|them|us|at)|police|knife|goodbye)\b",
    re.IGNORECASE,
)


def without(text: str, laughing: bool = False, hurts: bool = False) -> str:
    """The text without words for illness and death where they are only slang.
    `laughing`: whether someone laughs in it, or in what it answers. `hurts`:
    whether any of it speaks of being hurt, and "sick" is then left as it is."""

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
    for pattern in (_PRAISED, _THATS_SICK):
        text = pattern.sub(praise, text)
    text = _SICK_THING.sub("good ", text)
    text = _SICK_OF.sub("tired of ", text)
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
