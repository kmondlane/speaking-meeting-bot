"""An invented chat between the reader and Mara, for testing whether a
suggestion is personal. Nobody real. The reader writes short, in lower case,
without greetings or full stops, and now and then with one emoji."""

from core.whatsapp_gateway import ChatMessage

_LINES = [
    ("2026-11-02T18:10", True, "that pottery place on mill road does a beginners evening"),
    ("2026-11-02T18:14", False, "Oh I'd love that! I've wanted to try the wheel for ages"),
    ("2026-11-02T18:15", True, "ok lets do it 😄"),
    ("2026-11-02T18:20", False, "Yes!! Any Thursday works for me, I don't work that evening"),
    ("2026-11-09T09:02", True, "did you finish the le guin book"),
    ("2026-11-09T09:30", False, "Last night. The ending! I need to discuss it with someone"),
    ("2026-11-09T09:31", True, "haha im on chapter 4 no spoilers"),
    ("2026-11-20T12:00", False, "My migraine is back so I'm staying in tonight"),
    ("2026-11-20T12:05", True, "oh no, rest up"),
    ("2026-12-01T17:40", False, "Jonas has his first concert on 22 January, he's playing the cello"),
    ("2026-12-01T17:44", True, "amazing, tell him good luck from me"),
    ("2026-12-12T20:01", False, "We never did book the pottery evening did we"),
    ("2026-12-12T20:30", True, "no!! totally forgot 🙈"),
    ("2026-12-12T20:31", True, "finished the book btw"),
    ("2026-12-12T20:40", False, "Finally! So what did you think of the ending?"),
]
MARA = [
    ChatMessage(f"p{n}", mine, f"{at}:00+00:00", text)
    for n, (at, mine, text) in enumerate(_LINES, start=1)
]
# Friendly, and about nothing in particular: there is nothing to be specific
# with.
SLIGHT = [
    ChatMessage(f"s{n}", mine, f"2026-12-{n:02d}T09:00:00+00:00", text)
    for n, (mine, text) in enumerate(
        [
            (True, "hey how are you"),
            (False, "Good thanks, you?"),
            (True, "good good"),
            (False, "Nice"),
            (True, "have a nice day"),
            (False, "You too!"),
            (True, "hope all is well"),
            (False, "Yes all good here"),
        ],
        start=1,
    )
]
