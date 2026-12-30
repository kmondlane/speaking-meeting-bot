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
_NOT_ILL = r"(?! (?:of|with|and|for|from|again|all|since|in|on|to|leave|day|days|note|bag|as|bed)\b)"
# "That set was sick": a thing said to be sick is praise. "Everyone at the party
# was sick" and "the guy who made that track was sick" are people, and ill.
_PRAISED = re.compile(
    r"(?:(?:^|(?<=[.!?,;\n]))\s*|\b(?:that|this|the|those|these|your|ur|my|his|her|their|our|it's a|what a) (?:[\w'-]+ )?)"
    rf"{_THING}(?: {_WHEN})? (?:(?:was|were|is|are|came out|turned out)(?: {_VERY})* (sick)\b{_NOT_ILL}|"
    rf"(?:(?:is |are )?(?:gonna |going to )?(?:looks?|sounds?)|looked|sounded)(?: {_VERY})* (sick)\b(?! (?:of|from|again)\b))",
    re.IGNORECASE,
)
# "A sick view", "your sick new jacket".
_SICK_THING = re.compile(rf"\b(sick)(?: (?:new|little|old|ass|\w+ing|\w+y))? (?={_THING}\b)", re.IGNORECASE)
# "That's sick!", "how sick is that". "It" and people can be ill.
_THATS_SICK = re.compile(
    rf"\b(?:that|this|which)(?:'?s| is| was| looks?| looked| sounds?| sounded|'?ll be| will be|'s gonna be)(?: {_VERY})* (sick)\b{_NOT_ILL}|"
    r"\bhow (sick) (?:is|was|are|were|does|did) (?:that|this|the|your|those)\b|"
    # On its own, called out.
    r"^\W*(?:(?:oh|omg|yo+|dude|bro|mate|man|haha\w*|lol|wow|ok|okay|yes+|ah|damn) ?,? ?)*(sick)(?:,? (?:one|bro|bruv|man|mate|dude|news))?!",
    re.IGNORECASE,
)
_SICK_OF = re.compile(r"\b(sick)(?: and tired| to death)? of\b(?! (?:late|the (?:flu|bug|virus))\b)", re.IGNORECASE)
_OF_SOMEONE = re.compile(
    r"\b(?:who|whose|who's)\b|\b(?:at|in|on|from|after|during|before|with|of|to|by|for|near|"
    r"behind|left|since|until) *$",
    re.IGNORECASE,
)
# Laughing until "I'm dead 😂", or something that "had me dying lol".
_DEAD_LAUGHING = re.compile(
    r"\b((?:i'?m|i was|we were)(?: (?:literally|actually|so))?|(?:had|has|got) (?:me|us)) "
    r"(?:dead|dying)\b(?! (?:of|from|in|on|alone)\b(?! laugh))",
    re.IGNORECASE,
)
# A laugh beside one of these is no joke: "I'm dying, six weeks left haha".
_NO_JOKE = re.compile(
    r"\b(?:(?:hours?|days?|weeks?|months?|years?|long) (?:left|to live)|ward|crash\w*|"
    r"accident\w*|wreck\w*|found something|not (?:joking|kidding)|no joke|seriously ill|goodbye)\b",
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
    r"\bin stitches\b|"
    # The crowd or the week, never a person.
    r"\bmental (?:maths?|note|image|picture|arithmetic|list|gymnastics)\b|"
    r"\b(?:that|this|it|traffic|queues?|weekend|week|day|party|night|gig|show|crowd|place|prices?|weather|town|work|game|match|finish|ending)"
    rf"(?:'s| is| was| went| looks| looked| sounds| sounded| has been)(?: {_VERY}| completely)* mental\b(?! \w+(?:ness|health))|"
    r"\ba (?:(?:right|real|total|proper|royal|massive|huge|complete|such|bit of a) )?pain in the (?:arse|ass|neck|bum|butt|backside|proverbial)\b|"
    r"\b(?:what|such|bit of|be|being|is|was|'s) a (?:(?:right|real|total|proper|royal|massive|huge|complete|bit of a) )?pain\b"
    r"(?! (?:in|when|that|every|again|down|across|behind|under|and)\b)|"
    r"\b(?:good|great|mint|perfect|excellent|decent|lovely|pristine|immaculate|working|used|original|as-new) condition\b|"
    r"\b(?:on|under) (?:one |the |that )?condition(?= that\b| you\b| i\b| we\b|[:,!.]|$)|\bcondition of (?:the|your|my|that) (?:car|van|bike|flat|house|sofa|book|phone|laptop|room|kitchen|garden|roads?|guitar)\b|"
    rf"\bscan(?:ned|ning)? (?:and |in |over )?(?:it|them|this|that|those|(?:the|your|my|a|both|all) (?:\w+ )?{_PAPER})\b(?! {_BODY})|"
    rf"\b{_PAPER} scans?\b|\bscans? of (?:the|your|my|a|that) (?:\w+ )?{_PAPER}\b|\b(?:can you|could you|i'?ll|i can|please|just) scan (?:and|in|over)\b|"
    rf"\brecover(?:ed|ing|y)? (?:of )?(?:(?:the|your|my|our|those|that|some|all|deleted|lost) ){{0,3}}{_FILE}\b|"
    r"\b(?:the )?stroke of (?:pure |sheer |absolute )?(?:luck|genius|midnight|good fortune|brilliance|inspiration)\b|"
    r"\b(?:cost|price|budget|full|quick|rough|detailed)? ?breakdown of (?:the |what |who |how |all |our |your )?(?:costs?|prices?|budget|numbers|bill|expenses|rent|plan|week|day|trip|tasks?|we|owes|much|spending|hours|figures|scores?)\b|"
    r"\b(?:cost|price|budget) breakdown\b|"
    r"\baddicted to (?:(?:this|that|your|the|these|those|my|a) )?(?:\w+ ){0,2}(?:shows?|series|songs?|games?|podcasts?|albums?|coffee|chocolate|tacos|playlists?|"
    r"books?|recipe|cookies|brownies|cakes?|sudoku|wordle|crosswords?|app|tune|track|crisps|noodles|ramen|pottery|climbing|running|padel|tennis|knitting)\b|"
    r"\bsore (?:losers?|winners?)\b|\b(?:cabin|football|festival|world cup) fever\b|\bfever dreams?\b|\bblood oranges?\b|"
    r"\b(?:a )?(?:bit|little|tad) rash\b(?! on\b)|\b(?:vip|royal|star|spa|special) treatment\b|\b(?:hair|haircut|nail|barber|passport|visa|bank|tattoo|viewing) (?:appointments?|appt)\b|"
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
    r"kept (?:me|him|her|them|you) in|\d+ hour hold|(?:my|his|her|your|their) (?:back|neck|head|throat|legs?|foot|feet|arms?|hands?|heart|stomach|belly|jaw|nose|ears?)|"
    r"\d+ (?:days|weeks|months|years) clean|carers?|discharged?|off (?:sick|the drink|the booze)|drink(?:ing)? again|using again)\b",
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
    text = _SICK_OF.sub("tired of", text)
    return _IDIOMS.sub("so", text)


def hurts(*texts: str) -> bool:
    return any(_HURT.search(_GADGET.sub(r"\1", text)) for text in texts)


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
