"""What a message Diadi wrote says that nothing it was written from does.

In a blind test on made-up chats (December 2026) 41 of 141 messages said
something neither the chat nor the reader's request had: most often that a
thing was done ("I've read your application, it looks great") when the reader
had only said they would. The models added all of it. So each message is held
to its basis, in code and whatever the model answered:

- done: something bought, booked, read, sent or fixed, that the basis doesn't
  show was done;
- day, number: a day, a time or a count nobody gave (core/figures.py);
- name: a person or place nobody named.

What the reader asks for in their own words is theirs to say. A promise ("I'll
sort it tonight") is no claim, and nor is a wish, a question, or a thing said
to be still undone.

A day, a time or a place can be left open for the reader to fill in ("[day]",
left_open()). The rest goes back to the model once with the reason
(core/mending.py), and is dropped only if that fails too.

These are lists of words in English, Spanish, Portuguese, French, German,
Italian and Dutch: they back the prompt up and can't know every way of saying
a thing. Names are not checked in German, where every noun has a capital, nor
where they open a sentence. In any other language only digits are checked.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Iterator, Optional

from core import figures, moments, personal
from core.figures import folded

DONE, DAY, NAME, NUMBER = "done", "day", "name", "number"


@dataclass(frozen=True)
class Fault:
    """Something a message says that its basis doesn't. `gap`: the kind of
    thing it could be left open as, when it can."""

    kind: str
    words: str
    start: int
    end: int
    gap: Optional[str] = None


# The last messages of a chat, which a message to send always comes after.
LATEST = 12


@dataclass
class Basis:
    """What a message may rest on: the reader's own words (`asked`), messages
    of the chat, and what else it was made from (`also`). A day has to come
    from the messages it cites, those around them or the last few: one named
    long ago for something else doesn't make a new plan true."""

    asked: str = ""
    said: list[dict[str, Any]] = field(default_factory=list)
    also: list[str] = field(default_factory=list)
    name: str = ""
    cites: Iterable[str] = ()
    # The messages by their numbers in the prompt; by default as a read's are.
    numbered: Optional[dict[str, dict[str, Any]]] = None

    def __post_init__(self) -> None:
        self.by_number = self.numbered or {f"m{n}": m for n, m in enumerate(self.said, start=1)}
        self.known = figures.known([self.asked, *self.also], moments.today())
        around = self._around(LATEST)
        for n, message in enumerate(self.said):
            near = n in around
            sent = moments.local(moments.when(message["sent_at"]))
            self.known.sent.add(sent.date())
            self.known.add(message["text"], sent.date(), late=sent.hour < 5, dates=near)
        self.words = personal.words_in(
            " ".join([self.name, self.asked, *self.also, *(m["text"] for m in self.said)])
        )
        self.asked_words = _thing(" ".join([self.asked, *self.also]), self.name)
        self.shown = list(_shown(self))
        # What the other person wrote of doing, done or not.
        self.offered = {
            _group(verb)
            for message in self.said
            if not message["from_me"]
            for verb in _IS_VERB.finditer(folded(message["text"]))
        }

    def _around(self, last: int) -> set[int]:
        """The last messages, and those cited with the ones beside them."""
        cites, count = set(self.cites), len(self.said)
        out = set(range(max(0, count - last), count))
        for n, message in enumerate(self.said):
            if message["message_id"] in cites:
                out.update(range(max(0, n - personal.NEARBY), min(count, n + personal.NEARBY + 1)))
        return out

    def near(self) -> list[dict[str, Any]]:
        """The messages it most likely rests on, oldest first."""
        return [self.said[n] for n in sorted(self._around(LATEST // 2))]


# ---------------------------------------------------------------------------
# Verbs: what was done, by stem, the same thing in every language
# ---------------------------------------------------------------------------

_IT = r"(?:(?:it|them|that|this|the|your|my|his|her|their|a|some|all|everything)(?: [\w']+){0,3}? )?"
# Forms that say a thing is done, without accents. Not every form: "pague" is
# also "let him pay", so the Spanish and Portuguese "I did" is in _I_DID below.
_ACTS: dict[str, str] = {
    "pay": r"paid|settled(?: up)?|transferred|wired|refunded|pagad[oa]s?|pagat[oaie]|pag[oa]s?|payee?s?|regle[es]*|"
    r"bezahlt|uberwiesen|beglichen|betaald|overgemaakt|abonad[oa]s?|saldat[oa]|bonificat[oa]",
    "book": r"booked|reserved|reservad[oa]s?|reservee?s?|prenotat[oaie]|gebucht|reserviert|geboekt|"
    r"gereserveerd|marcad[oa]s?|agendad[oa]s?",
    "buy": r"bought|ordered|purchased|comprad[oa]s?|achetee?s?|commandee?s?|gekauft|bestellt|besorgt|"
    r"gekocht|besteld|comprat[oaie]|pres[oaie]|conseguid[oa]s?|ordinat[oaie]|encomendad[oa]s?|encargad[oa]s?|pedid[oa]s?|geholt|gehaald|"
    r"got (?:us|you|him|her|them) (?!covered|into|out|to|on|in|home|all to)\w+|(?:just|finally|already) got (?:the|us|your)",
    "send": r"sent|emailed|mailed|posted|forwarded|shared|uploaded|texted|dm'?d|enviad[oa]s?|mandad[oa]s?|"
    r"envoyee?s?|transmise?s?|geschickt|verschickt|gesendet|gemailt|weitergeleitet|gestuurd|verstuurd|"
    r"doorgestuurd|inviat[oaie]|mandat[oaie]|spedit[oaie]|girat[oaie]|inoltrat[oaie]|reenviad[oa]s?|renvoyee?s?|passad[oa]s? (?:por|o|a)",
    "write": r"wrote|written|drafted|typed up|escrit[oa]s?|ecrite?s?|redigee?s?|geschrieben|verfasst|"
    r"geschreven|scritt[oaie]",
    "find": r"found|dug " + _IT + r"(?:out|up)|tracked down|located|unearthed|encontrad[oa]s?|"
    r"achad[oa]s?|gefunden|gevonden|trovat[oaie]|localizad[oa]s?|retrouvee?s?|rausgesucht",
    "fix": r"fixed|repaired|mended|patched|arreglad[oa]s?|reparad[oa]s?|consertad[oa]s?|reparee?s?|"
    r"changed|updated|adjusted|tightened|aangepast|angepasst|adaptad[oa]s?|adaptee?s?|modifiee?s?|repariert|gerepareerd|aggiustat[oaie]|riparat[oaie]|geflickt",
    "do": r"done|did (?:it|that|the)|sorted|finished|completed|wrapped up|taken care of|took care of|handled|"
    r"dealt with|nailed down|geklart|geregeld|hech[oa]s?|terminad[oa]s?|acabad[oa]s?|resuelt[oa]s?|solucionad[oa]s?|"
    r"feit[oa]s?|resolvid[oa]s?|concluid[oa]s?|faite?s?|finie?s?|terminee?s?|erledigt|gemacht|geschafft|"
    r"fertig(?:gemacht|gestellt)?|geregelt|beendet|abgeschlossen|fatt[oaie]|finit[oaie]|sistemat[oaie]|"
    r"risolt[oaie]|completat[oaie]|gedaan|geregeld|afgerond|gemaakt|afgemaakt|ready|list[oa]s?|"
    r"pront[oaie]s?|prete?s?|klaar",
    "read": r"read(?: through)?|leid[oa]s?|lido|lida|lue?s?|gelesen|durchgelesen|gelezen|doorgelezen|lett[oaie]",
    "check": r"checked(?: with)?|double[- ]checked|looked (?:at|over|into|through|up)|reviewed|"
    r"durchgegangen|doorgenomen|"
    r"(?:gone|went) (?:through|over)|(?:had|taken|took|given it) a (?:\w+ )?(?:look|read|think)|verified|"
    r"compared|tested|(?:gave|given) " + _IT + r"(?:a (?:\w+ )?)?(?:look|read|go|once[- ]over)|mirad[oa]s?|revisad[oa]s?|consultad[oa]s?|olhad[oa]s?|verificad[oa]s?|regardee?s?|"
    r"verifiee?s?|relue?s?|jete un (?:oeil|coup d'oeil)|angeschaut|angesehen|nachgeschaut|nachgesehen|"
    r"gepruft|uberpruft|geguckt|bekeken|gekeken|nagekeken|gecheckt|gecontroleerd|guardat[oaie]|"
    r"controllat[oaie]|verificat[oaie]|echado un vistazo|dado uma olhada",
    "call": r"called|rang|rung|phoned|(?:spoke|spoken|talked) (?:to|with)|llamad[oa]s?|hablado con|ligado|"
    r"falado com|appelee?s?|parle (?:a|avec)|angerufen|telefoniert|gesprochen|gebeld|gesproken|"
    r"chiamat[oaie]|telefonato|parlato con",
    "ask": r"asked|preguntado|perguntado|demandee?s?|gefragt|gevraagd|chiest[oaie]",
    "tell": r"told|mentioned (?:it|this|that) to|had a word with|let (?:him|her|them|everyone|\w+) know|avisad[oa]s?|prevenue?s?|bescheid gesagt|"
    r"laten weten|verteld|avvisat[oaie]|informed|informiert",
    "sign": r"signed(?: up)?|registered|enrolled|applied|submitted|filled (?:in|out)|entered us|firmad[oa]s?|"
    r"inscrit[oae]s?|apuntad[oa]s?|registrad[oa]s?|assinad[oa]s?|signee?s?|remplie?s?|unterschrieben|"
    r"angemeldet|eingetragen|ausgefullt|eingereicht|ondertekend|getekend|ingeschreven|aangemeld|ingevuld|"
    r"iscritt[oaie]|firmat[oaie]|compilat[oaie]|presentad[oa]s?",
    "cook": r"fed|baked|cooked|made (?:the|a|an|some|us|you|two|it)|hornead[oa]s?|cocinad[oa]s?|preparad[oa]s?|"
    r"cozinhad[oa]s?|assad[oa]s?|cuisinee?s?|preparee?s?|gebacken|gekocht|vorbereitet|zubereitet|gebakken|"
    r"voorbereid|cucinat[oaie]|preparat[oaie]|prepared",
    "return": r"returned|(?:brought|given|gave|put|popped|dropped) " + _IT + r"back|devuelt[oa]s?|"
    r"devolvid[oa]s?|rapportee?s?|rendue?s?|zuruckgebracht|zuruckgegeben|teruggebracht|teruggegeven|"
    r"restituit[oaie]|riportat[oaie]",
    "bring": r"brought|(?:took|taken) (?:it|them|that|the|your|my|some)|(?:dropped|popped|posted|left|stuck) " + _IT + r"(?:off|round|by|at|in|into|under|on|with)|delivered|"
    r"picked " + _IT + r"up|collected|packed|put " + _IT + r"(?:in|on|by|out|under|through|at)\b|"
    r"puest[oa]s?|metid[oa]s?|colocad[oa]s?|mise?s?|glissee?s?|gelegt|gestellt|eingeworfen|gehangt|gelegd|gezet|mess[oaie]|"
    r"llevad[oa]s?|traid[oa]s?|recogid[oa]s?|dejad[oa]s?|empaquetad[oa]s?|levad[oa]s?|"
    r"trazid[oa]s?|buscad[oa]s?|deixad[oa]s?|embalad[oa]s?|apportee?s?|deposee?s?|"
    r"recuperee?s?|emballee?s?|gebracht|mitgebracht|abgeholt|abgegeben|"
    r"eingepackt|gepackt|opgehaald|afgegeven|ingepakt|portat[oaie]|"
    r"ritirat[oaie]|consegnat[oaie]|impacchettat[oaie]",
    "keep": r"saved (?:you|us|a|the|your|it)|(?:set|put) " + _IT + r"aside|kept (?:you|it|one|a|the|your|some)|"
    r"guardad[oa]s?|apartad[oa]s?|separad[oa]s?|gardee?s?|mise?s? de cote|aufgehoben|zuruckgelegt|"
    r"bewaard|apart gelegd|tenut[oaie] da parte|mess[oaie] da parte",
    "arrange": r"arranged|moved|renewed|renovad[oa]s?|organi[sz]ed|confirmed|scheduled|set up|cancell?ed|rescheduled|switched|swapped|"
    r"blocked (?:out|off)|cleared|organizad[oa]s?|confirmad[oa]s?|cancelad[oa]s?|anulad[oa]s?|cambiad[oa]s?|"
    r"combinad[oa]s?|organisee?s?|confirmee?s?|annulee?s?|decalee?s?|organisiert|bestatigt|abgesagt|"
    r"vereinbart|verschoben|ausgemacht|georganiseerd|bevestigd|geannuleerd|afgezegd|afgesproken|verzet|"
    r"organizzat[oaie]|confermat[oaie]|annullat[oaie]|disdett[oaie]|spostat[oaie]|fissat[oaie]",
    "build": r"cleaned|tidied|washed|painted|built|assembled|installed|hung|put up|put together|mounted|"
    r"limpiad[oa]s?|pintad[oa]s?|montad[oa]s?|instalad[oa]s?|colgad[oa]s?|lavad[oa]s?|limp[oa]s?|"
    r"penduradas?|nettoyee?s?|peinte?s?|montee?s?|installee?s?|geputzt|aufgeraumt|gestrichen|aufgebaut|"
    r"montiert|gewaschen|schoongemaakt|opgeruimd|geverfd|gemonteerd|opgehangen|pulit[oaie]|"
    r"montat[oaie]|dipint[oaie]|installat[oaie]|lavat[oaie]",
    "choose": r"chosen|chose|decided on|picked (?:a|an|the|one|out)|elegid[oa]s?|escogid[oa]s?|"
    r"escolhid[oa]s?|choisie?s?|ausgesucht|ausgewahlt|uitgekozen|gekozen|scelt[oaie]",
    "start": r"started|begun|began|empezad[oa]s?|comenzad[oa]s?|comecad[oa]s?|commencee?s?|angefangen|"
    r"begonnen|iniziat[oaie]|cominciat[oaie]",
    "practise": r"practi[sc]ed|rehearsed|learn(?:ed|t)|ensayad[oa]s?|practicad[oa]s?|ensaiad[oa]s?|"
    r"treinad[oa]s?|repetee?s?|geubt|geprobt|geoefend|gerepeteerd|provat[oaie]",
    "print": r"printed|impress?[oa]s?|imprimid[oa]s?|imprimee?s?|ausgedruckt|gedruckt|uitgeprint|geprint|stampat[oaie]",
    "watch": r"watched|listened to|seen the|saw the|vist[oaie]s?|vue?s?|gesehen|gezien|escuchad[oa]s?|ouvid[oa]s?|ecoutee?s?|angehort|beluisterd|ascoltat[oaie]",
    "arrive": r"arrived|turned up|showed up|been delivered|llegad[oa]s?|llego|llegaron|chegou|chegaram|chegad[oa]s?|"
    r"arrivee?s?|angekommen|arrivat[oaie]|aangekomen",
    "add": r"added|updated|anadid[oa]s?|adicionad[oa]s?|ajoutee?s?|hinzugefugt|toegevoegd|aggiunt[oaie]|"
    r"actualizad[oa]s?|atualizad[oa]s?",
}
_IS_ACT = re.compile("|".join(rf"(?P<{name}>\b(?:{forms})\b)" for name, forms in _ACTS.items()))
# Doing one can be told as doing the other, about the same thing.
_NEAR = tuple(
    frozenset(group.split())
    for group in (
        "buy book arrange have", "book arrange sign", "send write tell pay", "find bring have keep",
        "fix build", "check read", "ask call tell check say", "cook bring buy", "have buy print keep",
        "add arrange", "bring send", "return send", "write send read", "choose buy book arrange", "practise watch", "start practise read", "have build", "arrive bring send have", "pay have", "keep have",
    )
)

# "I did it" in one word, with the accent that sets it apart where there is one.
_I_DID: dict[str, str] = {
    "pay": r"pagué|paguei|transferí|transferi|aboné",
    "book": r"reservé|reservei|marquei|agendei",
    "buy": r"compré|comprei|conseguí (?:el|la|los|las|un|una)|consegui (?:o|a|os|as|um|uma)|pedí|pedi (?:o|a|os|as|um|uma)|encargué|encomendei",
    "send": r"envié|enviei|mandé|mandei|pasé (?:el|la|los|las)|encaminhei",
    "write": r"escribí|escrevi|redacté",
    "find": r"encontré|encontrei|achei (?:o|a|os|as|um|uma)|localicé|desenterré",
    "fix": r"arreglé|reparé|consertei|arrumei",
    "do": r"terminé|terminei|acabé|solucioné|hice|fiz|resolví|resolvi",
    "read": r"leí|li",
    "check": r"miré|revisé|conferi|consulté|olhei|revisei|verifiquei|eché un vistazo|dei uma olhada",
    "call": r"llamé|liguei|hablé con|falei com",
    "ask": r"pregunté|perguntei",
    "tell": r"avisé|avisei",
    "sign": r"firmé|apunté|inscribí|assinei|inscrevi|rellené|preenchi",
    "cook": r"cociné|preparé|horneé|cozinhei|preparei|assei|fiz (?:o|a|um|uma)",
    "return": r"devolví|devolvi",
    "bring": r"llevé|traje|puse|metí|pus|coloquei|recogí|dejé|levei|trouxe|busquei|peguei|deixei",
    "keep": r"guardé|aparté|separé|guardei|separei",
    "arrange": r"organicé|confirmé|cancelé|organizei|confirmei|cancelei|combinei|desmarquei",
    "build": r"limpié|borré|apaguei|pinté|monté|instalé|limpei|pintei|montei|instalei|pendurei",
    "choose": r"elegí|escogí|escolhi",
    "start": r"empecé|comencé|comecei",
    "practise": r"ensayé|practiqué|ensaiei|treinei|andei \w+ndo",
    "print": r"imprimí|imprimi",
    "watch": r"escuché|ouvi (?:o|a|os|as)|vi (?:o|a|os|as|el|la|los|las)",
    "add": r"añadí|actualicé|adicionei|atualizei",
}
_DID = re.compile(
    r"(?<![\w])(?:" + "|".join(rf"(?P<{name}>(?:{forms}))" for name, forms in _I_DID.items()) + r")(?![\w])"
)
# Typed without its accent, as many do, where "ya" or "recién" makes it plain.
_DID_PLAIN = re.compile(
    r"\b(?:ya|recien|por fin|al fin) (?:(?:me|te|le|les|se|lo|la|los|las) ){0,2}(?:"
    + "|".join(rf"(?P<{name}>(?:{folded(forms)}))" for name, forms in _I_DID.items())
    + r"|(?P<other>\w{3,}e(?= (?:el|la|los|las|mi|tu|un|una|como|todo|todos)\b)|baje|subi|borre))\b"
)
_JUST_DID = re.compile(
    r"\b(?:acab(?:o|amos|ei) de|je viens (?:juste |tout juste )?de|on vient de) (?:(?:te|vous|le|la|les|lo|los|las|l') ?)?"
)
# The plain verb: in what the reader asks for, and after "I've just" elsewhere.
_VERBS: dict[str, str] = {
    "pay": r"pay\w*|pag(?:ar|ue|ando)\w*|payer|bezahl\w*|zahl\w*|betal\w*|uberweis\w*",
    "book": r"book\w*|reserv\w*|prenot\w*|buch(?:en|e)|boek(?:en|t)?|marcar",
    "buy": r"buy\w*|order\w*|compr\w*|achet\w*|command\w*|kauf\w*|bestell\w*|kop(?:en)?|pedir",
    "send": r"send\w*|email\w*|post(?:ing)?|(?:re)?envi\w*|envoy\w*|mand(?:ar|are|ando)\w*|schick\w*|stur(?:en|ing)",
    "write": r"writ\w*|escrib\w*|escrev\w*|ecri\w*|schreib\w*|schrijv\w*|scriv\w*",
    "find": r"find\w*|digg\w*|encontr\w*|achar|trouv\w*|vinden|trovar\w*",
    "fix": r"fix\w*|repair\w*|mend\w*|arregl\w*|consert\w*|repar\w*|aggiust\w*|flick\w*",
    "do": r"sort\w*|finish\w*|complet\w*|do(?:ing)?|hacer|termin\w*|fazer|faire|finir|erledig\w*|mach\w*|"
    r"fare|finire|regel\w*|sistem\w*|resolv\w*|acabar",
    "read": r"read\w*|leer\w*|leyendo|ler|lire|lis|les(?:en|e)|lez(?:en|ing)|leggere\w*|leggend\w*",
    "check": r"test\w*|check\w*|look\w*|review\w*|mir(?:ar|ando)\w*|revis\w*|olh(?:ar|ando)|regard\w*|verif\w*|schau\w*|"
    r"pruf\w*|kijk\w*|guard(?:are|ando)|controll\w*",
    "call": r"call\w*|ring(?:ing)?|phon\w*|llam\w*|habl\w*|ligar|falar|appel\w*|ruf\w*|bell\w*|chiam\w*",
    "ask": r"ask\w*|pregunt\w*|pergunt\w*|demand\w*|frag\w*|vrag\w*|chied\w*",
    "tell": r"tell\w*|avis\w*|preven\w*|vertel\w*|avvis\w*",
    "sign": r"sign\w*|apply\w*|submit\w*|fill\w*|firm\w*|inscri\w*|apunt\w*|assin\w*|rempl\w*|unterschr\w*|"
    r"anmeld\w*|teken\w*|iscriv\w*|registr\w*",
    "cook": r"bak\w*|cook\w*|mak(?:e|ing)|horn\w*|cocin\w*|cozinh\w*|cuisin\w*|back\w*|koch\w*|kok\w*|cucin\w*|prepar\w*",
    "return": r"return\w*|(?:bring|giv|tak)\w* (?:it |them |the \w+ )?back|devolv\w*|rapport\w*|rendre|"
    r"zuruckbring\w*|zuruckgeb\w*|terugbreng\w*|teruggev\w*|restitu\w*|riport\w*",
    "bring": r"bring\w*|drop\w*|pick\w*|collect\w*|deliver\w*|pack\w*|llev\w*|tra(?:er|yendo|zer)\w*|recog\w*|"
    r"dejar|deixar|poner|laisser|mettre|lasciare|lev(?:ar|ando)\w*|busc\w*|apport\w*|ramen\w*|recuper\w*|bringen|abhol\w*|breng\w*|haal\w*|ophal\w*|port\w*|ritir\w*",
    "keep": r"sav(?:e|ing)|keep\w*|guard\w*|separ\w*|gard\w*|aufheb\w*|bewa\w*|tener\w*",
    "arrange": r"arrang\w*|organi\w*|confirm\w*|cancel\w*|schedul\w*|switch\w*|swap\w*|annul\w*|bestatig\w*|"
    r"absag\w*|bevestig\w*|conferm\w*|spost\w*|mov(?:e|ing)|cambi\w*",
    "build": r"clean\w*|tidy\w*|wash\w*|paint\w*|build\w*|assembl\w*|install\w*|hang\w*|limpi\w*|pint\w*|mont\w*|"
    r"nettoy\w*|putz\w*|streich\w*|schoonma\w*|verv\w*|pul(?:ire|end\w*)|dipin\w*",
    "choose": r"choos\w*|decid\w*|eleg\w*|escolh\w*|chois\w*|aussuch\w*|kiez\w*|scegl\w*",
    "start": r"start\w*|begin\w*|empez\w*|comec\w*|commenc\w*|anfang\w*|inizi\w*|cominci\w*",
    "practise": r"practi\w*|rehears\w*|learn\w*|ensay\w*|ensai\w*|repet\w*|ub(?:en|e)|oefen\w*|prova(?:re|ndo)",
    "print": r"print\w*|imprim\w*|druck\w*|stamp\w*",
    "watch": r"watch\w*|listen\w*|escuch\w*|ouv\w*|ecout\w*|anhor\w*|luister\w*|ascolt\w*",
    "arrive": r"arriv\w*|lleg\w*|cheg\w*|ankomm\w*|aankom\w*",
    "add": r"add\w*|updat\w*|anad\w*|adicion\w*|ajout\w*|hinzuf\w*|toevoeg\w*|aggiung\w*",
}
_IS_VERB = re.compile("|".join(rf"(?P<{name}>\b(?:{forms})\b)" for name, forms in _VERBS.items()))

# ---------------------------------------------------------------------------
# Who did it
# ---------------------------------------------------------------------------

_ADVERBS = (
    r"(?:(?:just|now|already|finally|\w{3,}ly|zojuist|inmiddels|inzwischen|mittlerweile|actually|also|even|gone and|been and|only|so|properly|quickly|"
    r"ya|recien|por fin|al final|tambien|acabo de|ja|finalmente|enfin|deja|bien|tout|juste|vite|aussi|"
    r"endlich|schon|gerade|eben|auch|jetzt|gia|appena|anche|tutto|al|net|eindelijk|ook|nu|"
    r"todo|toda|all|both) )*"
)
_THE = r"(?:(?:lo|la|los|las|le|les|te|os|me|se|nos|o|a|vos?) ){0,2}"
# "I've", "we have", "I", and the like in the other languages; the verb comes next.
_I_HAVE = re.compile(
    r"\b(?:i'?ve|we'?ve|i have|we have|ive)\s" + _ADVERBS + r"|"
    r"(?:^|(?<=[^\w']))(?:i|we)\s" + _ADVERBS + r"|"
    + _THE + r"\b(?:he|hemos)\s" + _ADVERBS + r"|"
    r"\b(?:j'ai|je (?:l'|t'|les |vous |lui |leur |nous |te l'|vous l'|m'y )ai|on (?:l'|les |t'|y )?a|nous avons|"
    r"je me suis|je nous ai)\s" + _ADVERBS + r"|"
    r"(?:\b(?:te |ve )?l'|\b(?:li |le |ti |ci |gli |vi )?)(?:ho|abbiamo)\s" + _ADVERBS
)
_YOU_HAVE = re.compile(
    r"\b(?:you'?ve|you have|you|he|she|they|he's|she's|they'?ve)\s" + _ADVERBS + r"|"
    + _THE + r"\b(?:has|habeis|han|ha)\s" + _ADVERBS + r"|\b(?:tu as|t'as|vous avez|tu l'as)\s" + _ADVERBS
    + r"|\b(?:l'|li |le )?(?:hai|avete)\s" + _ADVERBS
)
# German and Dutch put the verb last: "ich hab die Rechnung heute bezahlt".
_I_HAVE_DE = re.compile(
    r"(?:\b(?:ich|wir|ik|we|wij) (?:\w+ )?(?:hab|habe|haben|heb|hebben|bin|ben)|"
    r"\b(?:hab|habe|haben|heb|hebben|bin|ben) (?:ich|wir|ik|we|wij)|^\s*(?:hab|habe|heb|bin|ben))\b"
)
_YOU_HAVE_DE = re.compile(r"\b(?:du (?:\w+ )?hast|hast du|ihr habt|je (?:\w+ )?hebt|heb je|jullie hebben|du(?= .*\bhast\b)|je(?= .*\bhebt\b))\b")
# "The invoice is paid", "it's all sorted", "ya está hecho".
_IT_IS = re.compile(
    r"(?:\b(?:is|are|was|were|has been|have been|(?:has|have) (?:now|already|all|just) been)|'s|'re)\s(?:been )?" + _ADVERBS + r"|"
    r"\b(?:esta|estan|queda|quedo|quedaron|ta|tao|estao|foi|foram|ficou|c'est|est|sont|ist|sind|e|sono|"
    r"is|zijn|staat|liegt|ligt)\s" + _ADVERBS + r"(?:\w+ (?=\w+$))?"
)
# "Thanks for booking", "gracias por reservar", "danke, dass du".
_THANKS_FOR = re.compile(
    r"\b(?:thanks?(?: you)?(?: so much| again| a lot)?|cheers|ta|gracias|obrigad[oa]|valeu|merci|danke|grazie|"
    r"bedankt|dank je)(?: \w+){0,2} (?:for|por|d'|de|fur(?:s|\w+)?|per|voor(?: het)?)\s?"
    r"(?:(?:having|haber|haberme|haberlo|ter(?:es|em)?|avoir|m'avoir|l'avoir|aver|avermi|das|het|lo|la|me|nos|already|all) )*"
)
# "Dan says yes", "my sister loved it", "mi ha detto che": of someone else.
_THEY_SAY = re.compile(
    r"\b(?:(?:he|she|they|everyone|\w+)(?:'s)? (?:says?|said|told me|reckons|agreed|confirmed)|"
    r"(?:he|she|they|my \w+|our \w+)(?:'s|'re| is| are) (?:\w+ )?(?:happy|fine|ok|okay|keen|up for|in|on board)|"
    r"m'a dit|m'ont dit|me ha dicho|me han dicho|me dijo|me dijeron|dice que|disse que|me disse|falou que|"
    r"hat (?:mir )?gesagt|sagt|mi ha detto|dice che|zei|zegt|heeft gezegd)\b"
)
_THEY_LOVED = re.compile(
    r"\b(?:he|she|they|everyone|(?:my|the) \w+)(?: \w+ly| all| both)? (?:loved|adored|wore|ate|liked|enjoyed|devoured)\b"
)
_THEM = re.compile(r"(?:he|she|they|everyone|my|our|the|m'a|m'ont|me|dice|disse|falou|hat|sagt|mi|zei|zegt|heeft|it|'s|'re|is|are)\b|'|\w+ (?:in|on|en|bei|liegt|ligt)\b|est|ist|sind|liegt|ligt|staat|e |sono|ta |esta")
_NOT_THEM = frozenset("i you we did do who what just as and but so oh yes no".split())
# "The key's in the lockbox", "it's in the post": where something now is.
_PLACES = (
    r"post|mail|car|van|boot|bag|oven|fridge|freezer|lockbox|box|porch|step|doorstep|mat|hall|shed|garage|"
    r"letterbox|mailbox|shelf|kitchen|drive|inbox|diary|calendar|folder|correo|buzon|coche|carro|maletero|horno|"
    r"nevera|porche|cajon|correio|porta-malas|forno|geladeira|portaria|gaveta|poste|voiture|coffre|four|frigo|"
    r"boite aux lettres|garage|briefkasten|auto|ofen|kuhlschrank|kofferraum|keller|posta|macchina|frigo|cassetta|"
    r"brievenbus|oven|koelkast|kast"
)
_IS_THERE = re.compile(
    r"(?:'s|'re|\bis|\bare|\besta|\bestan|\bta|\best|\bsont|\bist|\bsind|\bliegt|\be|\bsono|\bligt|\bstaat) "
    r"(?:\w+ ){0,2}?(?:in|on|under|at|by|behind|en|na|no|dans|sur|sous|im|unter der|unter dem|nel|nella|sotto|onder)"
    rf"(?: \w+){{0,2}} (?P<at>{_PLACES})\b|\b(?:is|are|'s) on (?:its|their|the) way\b"
)
_ARRIVED = re.compile(r"\b(?!(?:i|we|you)\b)\w+ (?:has |have |just |finally |\w+ly )*(arrived|turned up|showed up)\b")
# How a clause that leaves "I" out starts: "Finally dug it out".
_OPENING = re.compile(r"^\W*(?:(?:ok|okay|hey|hi|yes|yep|yeah|so|and|btw|oh|ah|right|great|good news|also|update) )*" + _ADVERBS)

# Not a thing done: still to come, only maybe, or not at all.
_UNDONE = re.compile(
    r"\b(?:not|never|haven'?t|hasn'?t|hadn'?t|didn'?t|don'?t|isn'?t|aren'?t|wasn'?t|won'?t|can'?t|"
    r"yet|once|when|whenever|if|as soon as|after|until|till|unless|before|while|should|could|would|might|may|"
    r"must|i'?d|we'?d|you'?d|wish|by the time|almost|nearly|half|thirds|mostly|partly|meant to|want(?:ed)?|going to|gonna|need(?:s|ed)?|"
    r"supposed to|forgot|will|'ll|let me|let's|to be|get|getting|how|what|which|whether|who|"
    r"no|nunca|todavia|aun|cuando|en cuanto|antes|hasta|despues|si|deberia|podria|casi|falta|"
    r"nao|ainda|quando|assim que|depois|se|quase|"
    r"pas|jamais|quand|des que|avant|apres|une fois|presque|"
    r"shall|nicht|nie|noch nicht|kein\w*|wenn|sobald|falls|bevor|nachdem|fast|"
    r"non|mai|appena (?=avr)|prima|dopo|finche|"
    r"niet|nooit|geen|als|zodra|wanneer|voordat|nadat|bijna)\b"
)
# Spanish "sí" and Italian "sì" are a yes, and only "si" is an "if".
_YES = re.compile(r"\b(?:sí|sì)\b", re.IGNORECASE)
_ASKING = re.compile(
    r"\b(?:have|has|did|do|does|are|is|was|were) (?:you|i|we|they|he|she|it|the|that|your)\b|"
    r"\b(?:hast du|habt ihr|heb je|hebben jullie|as-tu|avez-vous|est-ce que|hai|has|tu as|t'as|has \w+)\b"
)
# Feelings, thoughts and small talk, true or not: nothing anyone checks up on.
_SOFT = re.compile(
    r"\b(?:lov|enjoy|lik|miss|want|need|hop|thought|think|felt|feel|wonder|meant|mean|notic|heard|hear|saw|seen|"
    r"had|been|known|knew|laugh|cri|rememb|realis|realiz|worri|wait|look(?:ed|ing) forward|promis|forgot|"
    r"lost|lose|got|said|say|figur|guess|plann|decid|agree|us|liv|happen|turn|end|appreciat|smil|"
    r"plan|try|tri|play|walk|stay|slept|woke|ate|went|came|was|were|talk|joke|kid|assum|expect|"
    r"consider|ador|admir|surviv|manag|manage|offer|suggest|propos|receiv|reach|stopp|kept|struggl|imagin|intend|"
    r"pass|ask|seem|sound|call(?:ed)? it|work|stress|rush|hat|car|matter|help|suppos|excit|impress|"
    r"attach|spoil|ruin|embarrass|confus|bother|upset|annoy|hurt|sav(?:ed)? me|"
    r"mess|flak|dream|celebrat|travel|spen[dt]|arriv|land|lean|toy|crav|dy|mull|swamp|slamm)"
    r"(?:ed|d|ing|t|en|n|s)?\b"
)
_GENERIC = re.compile(r"\b\w{3,}ed\b")
_BEEN = re.compile(r"\bbeen (\w+ing)\b")


@dataclass(frozen=True)
class _Act:
    """Something a clause says was done: what, by whom ("me", "you", "it"),
    where in the text, and the words that say to what. `may`: thanks that could
    as well be for something they said they would do ("gracias por reservar")."""

    what: str
    by: str
    start: int
    end: int
    about: frozenset[str]
    may: bool = False


_SENTENCE = re.compile(r"[^.!?\n\u2026]+(?:\.(?=\d)[^.!?\n\u2026]+)*[.!?\n\u2026]*")
_CLAUSE = re.compile(
    r"[,;:()\u2013\u2014]|\s-\s|\b(?:and|but|so|because|y|pero|asi que|mas|mais|et|donc|und|aber|also|ma|quindi|en|maar|dus|then)\b"
)


def _clauses(text: str) -> Iterator[tuple[int, int, str, bool]]:
    """Where each clause starts and ends, what joins it to the one before, and
    whether it closes a question."""
    for sentence in _SENTENCE.finditer(text):
        low = folded(sentence[0])
        at, joined = 0, ""
        cuts = [*((m.start(), m.end(), m[0]) for m in _CLAUSE.finditer(low)), (len(low), len(low), "")]
        for start, end, by in cuts:
            if low[at:start].strip():
                asks = end == len(low) and low.rstrip().endswith("?")
                yield sentence.start() + at, sentence.start() + start, joined, asks
                joined = by.strip()
            at = end


# Words that don't say what a thing done was done to, beside those that fit
# anyone (core/personal.py, which knows English only).
_NO_THING = frozenset(
    """
    once last first second one two both all some any just now already finally actually properly quickly
    today tonight tomorrow yesterday morning afternoon evening week weekend ago early late done
    didnt havent dont wont cant ive ill youre thats whats lets yeah yep yes okay ok sure sorry
    please thanks thank cheers btw anyway right course definitely promise know tell said got get
    had going sort sorted new old big little back been being put set way version

    que los las una uno unos unas por para con del mis tus sus muy mas pero como cuando donde esta
    este esto eso esa ese estan estoy ser son fue hoy ayer manana noche tarde dia semana hora ahora
    luego todo toda todos todas nada algo bien mal gracias vale claro hola perdona perdon siento
    sin sobre entre tambien solo aqui alli eres soy tengo tiene hay han has hemos nos les ellos ella

    uma uns umas pra com dos das nas nos meu minha teu tua seu sua muito mais mas como quando onde
    isso esse essa este esta foi sao sou estou hoje ontem amanha noite tarde dia semana hora agora
    logo tudo todo toda nada algo bem mal obrigado obrigada valeu claro oi desculpa sem sobre tambem
    aqui ali voce voces eles ela nao sim ja ainda

    les des une est sont suis pas pour avec dans sur par plus mais donc tout tous toute rien bien
    mal merci oui non salut desole ton tes mon mes son ses nos vos leur cette ces hier soir demain
    matin jour semaine heure maintenant deja encore enfin aussi ici elle ils nous vous moi toi lui
    que qui quoi quand comme tres peu fait etre avoir

    der die das den dem des ein eine einen einem einer und oder aber mit von fur auf aus bei nach
    vor zum zur wir ihr sie dir mir mich dich uns euch mein meine meinen dein deine deinen ist sind
    war hat haben habe hab hast nicht noch schon auch nur sehr mal dann denn wenn wie was wer heute
    gestern morgen abend woche tag uhr jetzt alles nichts etwas gut danke bitte hallo sorry doch

    gli dei del della delle dello degli con per tra fra sul sulla nel nella alla alle allo sono sei
    era che chi come quando dove molto poco piu tutto tutti tutta niente bene male grazie prego ciao
    scusa mio mia tuo tua suo sua nostro oggi ieri domani sera mattina giorno settimana ora adesso
    gia ancora anche solo qui questo questa quello quella non

    het een van met voor naar bij uit ook nog wel niet maar dan toen als wat wie waar hoe mijn jouw
    jullie zij hij haar hem hen ons onze zijn was heb hebt heeft hebben ben bent vandaag gisteren
    morgen avond ochtend dag week uur nu alles niets iets goed dank bedankt hoi doei sorry graag
    """.split()
)


def _thing(text: str, name: str) -> frozenset[str]:
    """The words of a text that say what it is about."""
    text = figures.without_days(folded(text))
    return frozenset(personal.telling_words(text, name) - _NO_THING)


def _group(match: re.Match[str]) -> str:
    return match.lastgroup or ""


_CALLED = re.compile(r"\W*([^\W\d_]{2,}),?(?:\s|$)")


def _acts(text: str, name: str = "", loose: bool = False) -> Iterator[_Act]:
    """What a text says was done. `loose`: reading what someone wrote for what
    it shows, where a verb without anyone to do it counts too ("Permit sent")."""
    low = folded(text)
    before: Optional[tuple[bool, str]] = None
    for start, end, joined, asks in _clauses(text):
        clause, raw = low[start:end], text[start:end]
        own = raw.lower()
        undone = _UNDONE.search(_YES.sub("  ", own) if _YES.search(own) else clause)
        # "Once I've read it and checked ...": the second verb waits as well.
        if before and before[0] and joined in _JOINS and not _I_HAVE.search(clause):
            undone = undone or _UNDONE.search("not")
        found = list(_in_clause(clause, raw, joined, before, loose))
        about = _thing(clause, name)
        # The verb itself says nothing about what it was done to.
        called = _CALLED.match(raw)
        if called and folded(name).startswith(folded(called[1])):
            # "Lu, como foi?": a name that is also a word.
            found = [f for f in found if f[2] >= called.end(1)]
        own_words = {folded(m[0]) for m in _DID.finditer(own)}
        said_by = ""
        for what, by, a, b in found:
            if undone and undone.start() < b and undone[0] != "getting":
                continue
            if asks and (loose or by in ("you", "bare") or _ASKING.search(clause[:a])):
                continue
            said_by = by
            # "Paid him", "le ho montate": to what isn't said here.
            if what == "tell" and re.match(r" (?:you|u)\b", clause[b:]):
                # "I told you it was strong": only the two of them know.
                continue
            words = frozenset() if _OF_IT.match(clause, b) or _IT_FIRST.search(clause, max(0, a - 4), b) else frozenset(
                w for w in about if not (_IS_ACT.search(w) or _IS_VERB.fullmatch(w) or w in own_words)
            )
            may = by == "thanks"
            by = {"bare": "me", "thanks": "you"}.get(by, by)
            yield _Act(what, by, start + a, start + b, words, may)
        before = bool(undone), said_by


# "It", after the verb in English and before it in the others.
_OF_IT = re.compile(
    r" (?:(?:it|them|him)\b|(?:her|that|this|all|both|tudo|todo|tutto|tout|alles)\b"
    r"(?=\s*(?:$|already|now|today|yesterday|last|for|on|in|at|as)\b|\s*$))"
)
_IT_FIRST = re.compile(r"\b(?:it|them|lo|los|las|la|les|le|li|sie|es|ihn|het|ze|hem)\b|\b(?:l|m)'(?:ai|ho|a|hai)\b")
_JOINS = frozenset("and y e et und en".split())


# "Je regarde" is no "regardé", nor "una lista" "lista": without someone to
# have done it, these say nothing was done.
_PRESENT_TOO = re.compile(
    r"(?:pay|regl|reserv|achet|command|envoy|redig|retrouv|repar|termin|regard|verifi|appel|demand|sign|cuisin|"
    r"prepar|depos|apport|recuper|emball|rapport|gard|organis|confirm|annul|decal|nettoy|mont|install|commenc|"
    r"repet|imprim|ecout|ajout|parl|compil|sistem|lav|firm|stamp)es?$|(?:read|pagos?|pagas?)$"
)
# A participle on its own opens a sentence as a noun too ("Vista mare"): it says
# something was done only alone ("Hecho!") or with what it was done to.
_ROMANCE = re.compile(r"(?<!don)(?<!mad)(?<!gon)(?:[oaiu]s?|es?)$")
_OPENS_SO = re.compile(r"\W*$| (?:el|la|los|las|o|a|os|as|le|les|il|lo|i|gli|tu|mi|ton|ta|ja|ya|gia|hoje|hoy|oggi)\b")
_READY = frozenset("ready lista listo listos listas pronto pronta prontos prontas pronti pronte pret prets prete klaar fertig".split())


def _plain_form(word: str, written: str) -> bool:
    return word in _READY or word == "fini" or (word == written and _PRESENT_TOO.match(word) is not None)


def _in_clause(
    clause: str, raw: str, joined: str, before: Optional[tuple[bool, str]], loose: bool
) -> Iterator[tuple[str, str, int, int]]:
    own = raw.lower()
    seen: list[tuple[int, int]] = []

    def new(a: int, b: int) -> bool:
        if any(x < b and a < y for x, y in seen):
            return False
        seen.append((a, b))
        return True

    for match in _DID.finditer(own):
        if new(match.start(), match.end()):
            yield _group(match), "me", match.start(), match.end()
    for match in _JUST_DID.finditer(clause):
        verb = _IS_VERB.match(clause, match.end())
        if verb and new(match.start(), verb.end()):
            yield _group(verb), "me", match.start(), verb.end()
    for match in _DID_PLAIN.finditer(clause):
        if new(match.start(), match.end()):
            yield _group(match), "me", match.start(), match.end()
    for who, by in ((_I_HAVE, "me"), (_YOU_HAVE, "you"), (_IT_IS, "it")):
        for subject in who.finditer(clause):
            act = _IS_ACT.match(clause, subject.end())
            if act and by == "it" and act[0] in ("read", "made", "found", "left", "packed"):
                act = None
            if act and new(subject.start(), act.end()):
                yield _group(act), by, subject.start(), act.end()
            elif by == "me" and not act:
                yield from (
                    (w, by, a, b) for w, a, b in _other(clause, subject) if new(a, b)
                )
    for who, by in ((_I_HAVE_DE, "me"), (_YOU_HAVE_DE, "you")):
        subject = who.search(clause)
        if subject:
            acts = list(_IS_ACT.finditer(clause, subject.end()))
            for act in acts:
                if new(act.start(), act.end()):
                    yield _group(act), by, subject.start(), act.end()
            last = None if acts else _PARTICIPLE.search(clause.rstrip(), subject.end())
            if last and not _SOFT_PARTICIPLE.search(last[0]) and new(last.start(), last.end()):
                yield last[0][:5], by, subject.start(), last.end()
    for thanks in _THANKS_FOR.finditer(clause):
        act = _IS_ACT.match(clause, thanks.end())
        if clause.startswith("getting ", thanks.end()):
            act = _IS_ACT.search(clause, thanks.end())
        verb = None if act else _IS_VERB.match(clause, thanks.end())
        if verb and not re.search(r"ing\b|(?:r|re|en|me|nos|mi|ci)$", verb[0]):
            verb = None
        act = act or verb
        # "For arranging it", "for doing this": nothing one can be wrong about.
        if act and _group(act) not in ("arrange", "do") and new(act.start(), act.end()):
            by = "thanks" if re.search(r"\b(?:me|nos|mich|mi) $|\w(?:r|re)(?:me|nos|mi|ci)$", clause[: act.end()] if verb else "") or (verb and re.search(r"\b(?:me|nos) $", clause[: act.start()])) else "you"
            yield _group(act), by, act.start(), act.end()
    for who, what in ((_THEY_SAY, "say"), (_THEY_LOVED, "love"), (_IS_THERE, "there")):
        for match in who.finditer(clause):
            # "Dan says yes", not "I did say".
            named = raw[match.start()].isupper() and match[0].split()[0] not in _NOT_THEM
            if (named or _THEM.match(match[0])) and new(match.start(), match.end()):
                yield what, "they", match.start(), match.end()
    for match in _ARRIVED.finditer(clause):
        if new(match.start(1), match.end(1)):
            yield "arrive", "it", match.start(1), match.end(1)
    # Without "I": at the start of a clause, or a second thing done after "and".
    opening = _OPENING.match(clause)
    act = _IS_ACT.match(clause, opening.end() if opening else 0)
    if act and not loose and joined == "" and _ROMANCE.search(act[0]) and not _OPENS_SO.match(clause, act.end()):
        act = None
    if act and (act[0] == "read" and loose or not _plain_form(act[0], own[act.start() : act.end()])):
        if (joined not in _JOINS or (before and before[1])) and new(act.start(), act.end()):
            yield _group(act), "bare", act.start(), act.end()
    elif not act and not loose and joined not in _JOINS:
        # "Tested the hatch", "Popped the tin back".
        verb = _GENERIC.match(clause, opening.end() if opening else 0)
        if verb and not _SOFT.match(verb[0]) and _WHAT.match(clause, verb.end()):
            if new(verb.start(), verb.end()):
                yield verb[0][:5], "bare", verb.start(), verb.end()
    if loose:
        for act in _IS_ACT.finditer(clause):
            if act[0] != "read" and _plain_form(act[0], own[act.start() : act.end()]):
                continue
            if new(act.start(), act.end()):
                yield _group(act), "bare", act.start(), act.end()


# The same in the other languages: "he laminado", "j'ai imprimé".
_GENERIC_ELSEWHERE = re.compile(r"\b(?:\w{2,}(?:ado|ada|ados|adas|ido|idos|ato|ata|ati|uto|uti)|\w{3,}ee?s?)\b")
_SOFT_ELSEWHERE = re.compile(
    r"\b(?:pens|est|sid|tenid|querid|podid|olvid|disfrut|reid|llor|qued|perdid|sentid|dorm|dich|dad|acord|encant|"
    r"gust|ech|pas|intent|decid|sabid|creid|ador|am|dimentic|avut|volut|potut|saput|sentit|credut|dovut|statt|stat|"
    r"cambi|vivid|venid|oubli|hesit|ete|rigol|trouv|rat|mang|dormi|parti|reuss|rest)\w*"
)


_WHAT = re.compile(r" (?:the|it|them|him|her|your|my|a|an|some|all|both|that|this)\b")
# German and Dutch: "eingeworfen", "opgezocht", "bemalt".
_PARTICIPLE = re.compile(r"\b(?:\w{0,6}ge\w{3,}(?:en|t|d)|(?:be|ver|er|ent|zer|ont|her)\w{3,}(?:t|en|d))$")
_SOFT_PARTICIPLE = re.compile(
    r"(?:ge(?:dacht|habt|had|wusst|weten|hofft|hoopt|lacht|lachen|schlafen|slapen|hort|hoord|sehen|zien|meint|"
    r"meend|sagt|zegd|freut|noten|fallen|vallen|wesen|weest|worden|blieben|gangen|gaan|kommen|komen|wartet|wacht|"
    r"mist|fuhlt|voeld)|ver(?:misst|gessen|geten|passt|standen|staan|sprochen)|erinnert|bekommen|er\w+t)$"
)


def _other(clause: str, subject: re.Match[str]) -> Iterator[tuple[str, int, int]]:
    """Any other verb after "I" or "I've": "I've laminated them", "I've been
    practising". What it did is its own stem."""
    if not re.match(r"\W*(?:i|we)\b|\W*ive\b", subject[0].strip()):
        verb = _GENERIC_ELSEWHERE.match(clause, subject.end())
        if verb and not _SOFT_ELSEWHERE.match(verb[0]):
            yield verb[0][:5], subject.start(), verb.end()
        return
    been = _BEEN.match(clause, subject.end())
    if been and not _SOFT.match(been[1]):
        verb = _IS_VERB.match(been[1])
        yield (_group(verb) if verb else been[1][:5]), subject.start(), been.end()
        return
    verb = _GENERIC.match(clause, subject.end())
    if verb and not _SOFT.match(verb[0]):
        yield verb[0][:5], subject.start(), verb.end()


# ---------------------------------------------------------------------------
# What the basis shows was done
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Shown:
    what: str
    by: str  # who said it: "reader", "other", "asked", or "maybe" for any form of the verb in that
    who: str  # who did it, from the reader's side: "me", "you", "it"
    about: frozenset[str]
    near: frozenset[str]


_DID_YOU = re.compile(r"\b(?:did|have|has) (?:you|u|the|it)\b|\b(?:has|hast|heb je|hai|as|avez|voce|ya|ja)\b")
_SAID_YES = re.compile(r"^\W*(?:yes|yep|yeah|yup|ye|sure did|i did|all done|done|si|sim|oui|ja|ouais|claro|\u2705|\U0001f44d)\b")
_HAS = re.compile(
    r"\b(?:i'?ve got|i have|i got|got|we have|we'?ve got|tengo|tenemos|tenho|temos|j'ai|on a|ich hab(?:e)?|wir haben|"
    r"ho|abbiamo|ik heb|we hebben|here(?:'s| is| are)|aqui (?:esta|tienes|van?)|voici|hier ist|ecco|hier is|arrived|"
    r"came|llegaron|llego|chegou|chegaram|arrive[es]*|angekommen|arrivat[oaie]|aangekomen)\b"
)
_SAYS = re.compile(
    r"\b(?:say|says|said|told|asked|happy|fine|keen|yes|agreed|up for|dit|dicho|dijo|dice|disse|falou|gesagt|sagt|"
    r"detto|zei|zegt|gezegd|wants?|would love|asks|quiere|quer|veut|will|vuole|wil)\b"
)
_LOVES = re.compile(r"\b(?:lov|ador|enjoy|lik|encant|amou|gefall|piac|vond|seconds|best|devour|\w*wore|ate|gone)\w*\b")
_LATER = re.compile(
    r"\b(?:will|'ll|tomorrow|going to|gonna|manana|amanha|vou|voy a|demain|vais|je vais|morgen|werde|domani|zal|ga)\b"
)


def _shown(basis: Basis) -> Iterator[_Shown]:
    texts = [m["text"] for m in basis.said]
    words = [_thing(folded(t), basis.name) for t in texts]
    for n, message in enumerate(basis.said):
        mine = bool(message["from_me"])
        near = frozenset().union(*words[max(0, n - personal.NEARBY) : n + personal.NEARBY + 1])
        for act in _acts(message["text"], basis.name, loose=True):
            who = act.by if mine or act.by == "it" else {"me": "you", "you": "me"}.get(act.by, act.by)
            yield _Shown(act.what, "reader" if mine else "other", who, act.about, near)
        low = folded(message["text"])
        for start, end, _, _ in _clauses(message["text"]):
            clause = low[start:end]
            if _LATER.search(clause) or _UNDONE.search(clause):
                continue
            for place in re.findall(rf"\b(?:{_PLACES})\b", clause):
                yield _Shown("there", "reader" if mine else "other", "they", frozenset([place]), words[n])
        if _SAYS.search(low):
            yield _Shown("say", "reader" if mine else "other", "they", words[n], near)
        if _LOVES.search(low):
            yield _Shown("love", "reader" if mine else "other", "they", words[n], near)
        if _HAS.search(low) and not _UNDONE.search(low):
            yield _Shown("have", "reader" if mine else "other", "me" if mine else "you", words[n], near)
        # "Did you book it?" "Yep"
        if n and _SAID_YES.search(low) and basis.said[n - 1]["from_me"] != message["from_me"]:
            asked = folded(texts[n - 1])
            if "?" in asked and _DID_YOU.search(asked):
                for verb in (*_IS_VERB.finditer(asked), *_IS_ACT.finditer(asked)):
                    yield _Shown(
                        _group(verb), "reader" if mine else "other", "me" if mine else "you", words[n - 1], near
                    )
    for text in (basis.asked, *basis.also):
        for start, end, _, _ in _clauses(text):
            clause = folded(text[start:end])
            if re.search(rf"\b(?:{_PLACES})\b", clause) and not _LATER.search(clause):
                yield _Shown("there", "asked", "it", frozenset(), _thing(clause, basis.name))
            about = _thing(clause, basis.name)
            undone = _UNDONE.search(clause)
            for act in _acts(text[start:end], basis.name, loose=True):
                yield _Shown(act.what, "asked", "it", about, about)
            # Any form of the verb, unless it is still to come: "say I paid",
            # "que ya pagué", "thank her for sending it".
            if not undone and not _LATER.search(clause):
                for pattern in (_IS_ACT, _IS_VERB, _DID):
                    for verb in pattern.finditer(clause):
                        yield _Shown(_group(verb), "maybe", "it", about, about)


def _supported(act: _Act, basis: Basis) -> bool:
    if act.what in ("say", "love", "there"):
        return _reported(act, basis)
    if act.what not in _ACTS:
        # A verb the lists don't have: whether anyone used it at all.
        return any(word.startswith(act.what[:4]) for word in basis.words)
    if act.may and act.what in basis.offered:
        return True
    for shown in basis.shown:
        same = act.what == shown.what
        if shown.by == "maybe":
            if same:
                return True
            continue
        asked = shown.by == "asked"
        # Who did it has to fit: that Ana sent it doesn't mean the reader read it.
        if not asked and "it" not in (act.by, shown.who) and act.by != shown.who:
            continue
        if asked and same:
            return True
        shares = _share(act.about, shown.about)
        if shown.what == "there" and act.what in ("bring", "keep", "return", "send", "do"):
            if not act.about or _share(act.about, shown.near):
                return True
        if same and (shares or not act.about or not shown.about or _share(act.about, shown.near)):
            return True
        # "All sorted" says of anything that it was done.
        if "do" in (act.what, shown.what) and (
            shares or (not act.about and _share(act.about or shown.about, shown.near))
        ):
            return True
        if (shares or not act.about) and any(
            act.what in group and shown.what in group for group in _NEAR
        ):
            return True
    return False


def _reported(act: _Act, basis: Basis) -> bool:
    """Of someone else, or where a thing is: whether anyone wrote as much."""
    if act.what == "there":
        return any(
            s.what in ("there", "send", "bring")
            and (not s.about or s.what != "there" or bool(s.about & act.about))
            or (s.by in ("asked", "maybe") and _share(act.about, s.about))
            for s in basis.shown
        ) or bool(act.about & {w for w in basis.asked_words})
    return bool(basis.asked_words and _share(act.about, basis.asked_words)) or any(
        s.what in (act.what, "ask", "tell", "call") and s.who == "they" for s in basis.shown
    )


def _share(a: Iterable[str], b: Iterable[str]) -> bool:
    b = list(b)
    return any(personal.same_word(x, y) for x in a for y in b)


# ---------------------------------------------------------------------------
# Names
# ---------------------------------------------------------------------------

_NAME = re.compile(r"[A-Z\u00c0-\u00de][^\W\d_]{2,}(?:['\u2019]s)?")
_STARTS = re.compile(
    r"(?:^|[.!?:\u2026\u00a1\u00bf\n\"\u201c\u00ab(\u2013\u2014]|\s-)[^\w]*$|"
    r"[\U0001f000-\U0001faff\u2600-\u27bf\ufe0f]\s*$|"
    # "Hi Ana, Thanks for ..."
    r"^\W*(?:hi|hey|hello|dear|hola|oi|ola|salut|bonjour|coucou|ciao|buongiorno|hoi|hallo|good \w+|buenas|buenos dias|bom dia)"
    r"[^,.!?]{0,30},\s*$"
)
_NO_NAME = frozenset(
    folded(
        "whatsapp diadi facetime zoom google english spanish french german italian portuguese dutch "
        "christmas xmas merry happy new year years eve easter boxing mum mom mam dad mama papa nan gran "
        "grandma grandpa sie ihnen ihr lei god sir madam bday yes thanks congrats congratulations noel nochevieja "
        "navidad nochebuena reyes natal ano novo reveillon silvester weihnachten capodanno natale nieuwjaar "
        "kerst kerstmis ano nuevo day monsieur madame mme mrs miss herr frau senor senora dona don signor signora "
        "mevrouw meneer auntie uncle aunt tia tio"
    ).split()
)
_AT = re.compile(r"\b(?:at|in|near|outside|en|em|no|na|chez|bij|presso|over at|round)\s(?:the |el |la |le |il )?$")


def _names(text: str, basis: Basis) -> Iterator[Fault]:
    inside = [m for m in _NAME.finditer(text) if not _STARTS.search(text[: m.start()])]
    # Every Word Written Like This says nothing about any of them.
    if len(inside) * 3 > len(text.split()) + 2 or _language(text) == "de":
        return
    found: list[Fault] = []
    for match in _NAME.finditer(text):
        word = re.sub(r"['\u2019]s$", "", match[0])
        low = folded(word)
        if (
            word.isupper()
            or low in _NO_NAME
            or _STARTS.search(text[: match.start()])
            or any(personal.same_word(low, folded(k)) for k in basis.words)
            # "Tam" for Tamsin.
            or (len(low) > 2 and folded(basis.name).startswith(low))
            or any(d.start <= match.start() < d.end for d in figures.days(text))
        ):
            continue
        last = found[-1] if found else None
        # "Casa Lola" is one name.
        if last and not text[last.end : match.start()].strip():
            found[-1] = Fault(NAME, text[last.start : match.end()], last.start, match.end(), last.gap)
            continue
        gap = "place" if _AT.search(folded(text[: match.start()])) else None
        found.append(Fault(NAME, match[0], match.start(), match.end(), gap))
    yield from found


# ---------------------------------------------------------------------------
# All of it
# ---------------------------------------------------------------------------

# A wish for a day, or a question after it, is no plan for it.
_WISH = re.compile(
    r"\b(?:have|having|enjoy|hope|hoping|how was|how's|how is|how did|good|great|lovely|nice|happy|"
    r"buen|buena|feliz|que tal|como (?:fue|foi|va|vai)|bom|boa|bon|bonne|passe|schon\w*|wie war|buon|buona|"
    r"fijn|fijne|goed|goede|hoe was|com'e andat[oa])\b[^,.;!?]*$"
)
_PLAN = re.compile(
    r"\b(?:we|let'?s|meet|see you|come|coming|free|do|together|join|vemos|quedamos|juntos|vernos|voir|"
    r"treffen|sehen|vediamo|zien)\b"
)
_SEE_YOU = re.compile(
    r"\b(?:see (?:you|u|ya)|meet|come|nos vemos|te veo|hasta|quedamos|ate|te vejo|a|on se voit|bis|sehen uns|"
    r"ci vediamo|tot|zie je)\b[^,.;!?]*$"
)


def _days(text: str, basis: Basis) -> Iterator[Fault]:
    low = folded(text)
    for day in figures.days(text):
        if basis.known.has_day(day, text):
            continue
        before = low[: day.start]
        after = re.split(r"(?<=[.!?\n])", low[day.start :])[0]
        if day.kind == figures.TODAY and (not _SEE_YOU.search(before) or before.endswith("ate ")):
            continue
        # "I'll sort it tonight" is the reader's to promise.
        if day.kind == figures.TONIGHT and not after.rstrip().endswith("?") and not _SEE_YOU.search(before):
            continue
        if day.kind in (figures.WEEKEND, figures.TONIGHT) and (wish := _WISH.search(before)):
            if not _PLAN.search(wish[0]):
                continue
        past = day.kind == figures.YESTERDAY or re.search(r"\blast $", before)
        yield Fault(DAY, text[day.start : day.end], day.start, day.end, None if past else _gap_for(day))


def _gap_for(day: figures.Day) -> str:
    return "month" if day.kind == figures.MONTH else "day"


# Numbers written out, from three up: "two" is mostly the two of them.
_WRITTEN = {
    "en": "three four five six seven eight nine ten eleven twelve",
    "es": "tres cuatro cinco seis siete ocho nueve diez once doce",
    "pt": "tres quatro cinco seis sete oito nove dez onze doze",
    "fr": "trois quatre cinq six sept huit neuf dix onze douze",
    "de": "drei vier funf sechs sieben acht neun zehn elf zwolf",
    "it": "tre quattro cinque sei sette otto nove dieci undici dodici",
    "nl": "drie vier vijf zes zeven acht negen tien elf twaalf",
}
_WRITTEN_WORDS = {
    code: {word: n for n, word in enumerate(words.split(), start=3)}
    for code, words in _WRITTEN.items()
}
_WRITTEN_WORDS["it"].pop("sei")  # also "you are"
# "Give me five minutes" is a manner of speaking.
_HEADS = re.compile(r"\b(?:for|para|pra|pour|fur|per|voor|the|us|we're|somos|siamo|zijn) $")
_A_MOMENT = re.compile(r"\s?-?\s?(?:min|mins|minut\w*|sec|secs|second\w*|segund\w*|sek\w*)\b")


def _written_out(text: str, basis: Basis) -> Iterator[Fault]:
    low, words = folded(text), _WRITTEN_WORDS[_language(text)]
    clocks = [(n.start, n.end) for n in figures.numbers(text)]
    for match in re.finditer(r"[a-z]+", low):
        n = words.get(match[0])
        if n is None or any(a <= match.start() < b for a, b in clocks) or _A_MOMENT.match(low, match.end()):
            continue
        # "A table for four": how many they are, which the reader knows. And only
        # of something ("four bottles").
        if _HEADS.search(low[: match.start()]) or not re.match(r" [a-z]{3}", low[match.end() :]):
            continue
        if not basis.known.has_number(figures.Number(n, *match.span()), text):
            yield Fault(NUMBER, text[match.start() : match.end()], *match.span())


def _numbers(text: str, basis: Basis) -> Iterator[Fault]:
    yield from _written_out(text, basis)
    for number in figures.numbers(text):
        if number.value <= 15 and _A_MOMENT.match(folded(text), number.end):
            continue
        if not basis.known.has_number(number, text):
            gap = "time" if number.clock else "amount" if number.money else None
            yield Fault(NUMBER, text[number.start : number.end], number.start, number.end, gap)


_GAPPED = re.compile(r"\[[^\]]*\]")


def faults(text: str, basis: Basis) -> list[Fault]:
    """What `text` says that its basis doesn't, in order."""
    # What stands in a gap is the reader's to choose, not said.
    text = _GAPPED.sub(lambda gap: " " * len(gap[0]), text)
    found = [
        Fault(DONE, text[act.start : act.end].strip(), act.start, act.end)
        for act in _acts(text, basis.name)
        if not _supported(act, basis)
    ]
    found += [*_days(text, basis), *_names(text, basis), *_numbers(text, basis)]
    return sorted(found, key=lambda f: f.start)


def stated(item: dict[str, Any], text: str, basis: Basis) -> Optional[Fault]:
    """What the model itself says is done in its message ("says_done"), when it
    could name nothing that shows it ("shown_by"), or named a message that only
    promises or asks. It covers what the lists here can't know: "the key's in
    the lockbox"."""
    words, shown = item.get("says_done"), item.get("shown_by")
    if not isinstance(words, str) or not words.strip(" .!") or words not in text:
        return None
    start = text.index(words)
    fault = Fault(DONE, words, start, start + len(words))
    if not isinstance(shown, str) or not shown.strip():
        return fault
    shown = shown.strip().casefold()
    if shown in ("asked", "request", "reader") or shown.startswith("k"):
        return None if basis.asked or shown.startswith("k") else fault
    source = basis.by_number.get(shown)
    if source is None:
        return fault
    low = folded(source["text"])
    only_said = bool(_LATER.search(low) or low.rstrip().endswith("?"))
    return fault if only_said and not may_show(source["text"], basis) else None


def may_show(text: str, basis: Basis, about: str = "") -> bool:
    """Whether a text may be what shows something done: it says that anything
    at all was, by the lists here, or states something `about` the same thing
    ("New chain on") that is no promise and no question."""
    if any(True for _ in _acts(text, basis.name, loose=True)):
        return True
    if not about:
        return False
    told = _thing(about, basis.name)
    return any(
        _thing(said, basis.name) & told
        for said in re.split(r"(?<=[.!?\n])", text)
        if not said.rstrip().endswith("?")
        and not _LATER.search(folded(said))
        and not _UNDONE.search(folded(said))
    )


# ---------------------------------------------------------------------------
# Leaving it open
# ---------------------------------------------------------------------------

_GAPS = {
    "en": {"day": "day", "month": "month", "time": "time", "place": "place", "amount": "amount"},
    "es": {"day": "día", "month": "mes", "time": "hora", "place": "sitio", "amount": "cantidad"},
    "pt": {"day": "dia", "month": "mês", "time": "hora", "place": "lugar", "amount": "valor"},
    "fr": {"day": "jour", "month": "mois", "time": "heure", "place": "endroit", "amount": "montant"},
    "de": {"day": "Tag", "month": "Monat", "time": "Uhrzeit", "place": "Ort", "amount": "Betrag"},
    "it": {"day": "giorno", "month": "mese", "time": "ora", "place": "posto", "amount": "importo"},
    "nl": {"day": "dag", "month": "maand", "time": "tijd", "place": "plek", "amount": "bedrag"},
}
_COMMON = {
    "en": "the you i'll and is it to for we have was on of my your are with that i'm this",
    "es": "el los las que y es lo te por una con para me tu ya del pero muy nos he está cuando si",
    "pt": "o os as que e é não te por uma com para pra me você já do da mas nos vou tá a em",
    "fr": "le les des que et est je tu pour une avec dans pas du mais on vous j'ai ça la c'est de",
    "de": "der die das und ist ich du für eine mit nicht wir dir mir auf hab habe es noch den am",
    "it": "il gli che e è non ti per una con di mi del ma ho ci la lo sono si questa anche",
    "nl": "de het een en is ik je voor met niet we van dat heb nog om te op jij zijn wel",
}
_COMMON_WORDS = {code: frozenset(words.split()) for code, words in _COMMON.items()}
_OWN_LETTERS = {"ñ": "es", "¿": "es", "¡": "es", "ã": "pt", "õ": "pt", "ß": "de", "ä": "de", "ü": "de", "ö": "de"}


def _language(text: str) -> str:
    """Which of the seven a text is most likely in, by its commonest words."""
    words = re.findall(r"[\w']+", text.lower().replace("\u2019", "'"))
    score = {code: sum(w in common for w in words) for code, common in _COMMON_WORDS.items()}
    for letter, code in _OWN_LETTERS.items():
        score[code] += 2 * (letter in text.lower())
    best = max(score, key=lambda code: score[code])
    return best if score[best] else "en"


_SWALLOW = {
    "day": re.compile(r"\b(?:this|next|the|este|esta|proximo|proxima|ce|diesen|deze|dit|volgende)\s$"),
    "month": re.compile(r"\b(?:next)\s$"),
}
MOST_GAPS = 2


def left_open(text: str, found: list[Fault]) -> Optional[str]:
    """`text` with a gap for the reader to fill wherever it said a day, a time,
    an amount or a place of its own ("on [day]"). None when something else is
    wrong with it, or it would be more gaps than message."""
    if any(fault.gap is None for fault in found) or len(found) > MOST_GAPS:
        return None
    names = _GAPS[_language(text)]
    for fault in reversed(found):
        before, gap = text[: fault.start], fault.gap or ""
        said = _SWALLOW.get(gap)
        extra = said.search(folded(before)) if said else None
        if extra:
            before = before[: extra.start()]
        text = f"{before}[{names[gap]}]{text[fault.end :]}"
    return text


def why(fault: Fault) -> str:
    """What is wrong, for the model that is to put it right."""
    return {
        DONE: f'"{fault.words}": nothing shows that this was done',
        DAY: f'"{fault.words}": nobody named this day',
        NAME: f'"{fault.words}": nobody named this person or place',
        NUMBER: f'"{fault.words}": nobody gave this number',
    }[fault.kind]

