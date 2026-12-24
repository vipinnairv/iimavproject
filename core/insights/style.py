"""House writing rules for every generated text (CLAUDE.md)."""
import re

SWAP = {"leverage": "use", "leverages": "uses", "leveraged": "used", "leveraging": "using", "delve": "look", "delves": "looks",
        "delved": "looked", "delving": "looking", "robust": "strong", "seamless": "smooth", "seamlessly": "smoothly", "elevate": "raise",
        "elevates": "raises", "elevated": "raised", "elevating": "raising", "crucial": "important", "crucially": "importantly",
        "streamline": "simplify", "streamlines": "simplifies", "streamlined": "simplified", "streamlining": "simplifying",
        "landscape": "field"}
_BANNED = re.compile(rf"\b({'|'.join(SWAP)})\b", re.I)
_RULES = [
    (re.compile(r"[\u2012-\u2015\u2212]|\s--+\s"), "it has a dash"),
    (_BANNED, "it has a stock AI word"),
    (re.compile(r"\b(rather than|instead of)\b", re.I), "it contrasts two things (rather than, instead of)"),
    (re.compile(r"\b(?:is|are|was|were|it's|this is)\s+not\s+(?:just |only |about )?[^.,;]{1,60}[,;.]\s*(?:it|this|that|they|but)\b", re.I),
     "it says what something is not"),
    (re.compile(r"\bnot (?:just|only|merely)\b", re.I), "it says what something is not"),
    (re.compile(r"(?m)^\s*[-*\u2022]?\s*\*\*[^*]+\*\*"), "it has a bold mini header"),
    (re.compile(r"\b[a-z]+, [a-z]+,? and [a-z]+\b(?=[.,;]|$)"), "it has a list of three words"),
    (re.compile(r"(?:^|[.\n]\s*)(?:overall|in summary|in conclusion|to sum up|in short|ultimately)\b", re.I), "it has a summing up line"),
]


def problems(text: str) -> list[str]:
    return list(dict.fromkeys(why for rule, why in _RULES if rule.search(text)))


def clean(text: str) -> str:
    """Takes out dashes and stock words. Wording problems beyond these need a rewrite, so see problems()."""
    text = re.sub(r"(?<=\d)\s*[\u2012-\u2015]\s*(?=\d)", " to ", text)
    text = re.sub(r"\s*[\u2012-\u2015]\s*|\s+--+\s+", ", ", text).replace("\u2212", "minus ")

    def swap(m):
        new = SWAP[m[0].lower()]
        return new.capitalize() if m[0][0].isupper() else new
    return _BANNED.sub(swap, text)
