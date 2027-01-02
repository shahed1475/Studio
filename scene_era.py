"""Which year a scene shows, read from the script's own words (no model, nothing guessed).

2 Jan 2027: the Mothman Short asked for "two couples in 1966" and got two men in old coats with lanterns. The picture model was never told the year, and the
realistic look forbade electric light in every century. A line that names a year is drawn in that year; any other line in the story's main year (the one the script
names most, the first on a tie); a script that names no year says nothing about it."""
import re
from collections import Counter

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_NOT_A_YEAR = r"(?!\s*(?:men|people|soldiers|warriors|children|ships|years|miles|feet|metres|meters|kilometres|kilometers|pounds|dollars|tons|tonnes|pages|words|steps|of\s+(?:them|these|those))\b)(?![,.]?\d)(?!\s*%)"
OLD = re.compile(r"\b(?:(?P<ad>AD|CE)\s*)?(?P<n>\d{1,4})\s*(?P<bc>BCE|BC|AD|CE)\b|\bAD\s*(?P<m>\d{1,4})\b")
PLAIN = re.compile(r"\b(?:in|by|since|from|until|till|before|after|during|early|late|of|year|the|and|to|(?:" + MONTHS + r")(?:\s+\w+,?)?)\s+(?P<n>1[0-9]{3}|20[0-9]{2})(?:s\b|\b)" + _NOT_A_YEAR, re.I)


def years(text: str) -> list[int]:
    """The years a text names, in order; a year before Christ is negative."""
    found = []
    for m in OLD.finditer(text or ""):
        n = int(m.group("n") or m.group("m"))
        found.append((m.start(), -n if (m.group("bc") or "").startswith("BC") else n))
    taken = [p for p, _ in found]
    for m in PLAIN.finditer(text or ""):
        if not any(abs(m.start("n") - p) < 4 for p in taken):
            found.append((m.start("n"), int(m.group("n"))))
    return [y for _, y in sorted(found)]


def main_year(lines: list[dict]) -> int | None:
    every = [y for l in lines for y in years(l.get("text", ""))]
    return Counter(every).most_common(1)[0][0] if every else None  # equal counts keep the order they were met in


def year_for(text: str, lines: list[dict]) -> int | None:
    own = years(text)
    return own[0] if own else main_year(lines)


def sentence(year: int | None) -> str:
    """What the picture prompt says about the time; empty when the script names no year."""
    if year is None:
        return ""
    when = f"{-year} BC" if year < 0 else f"AD {year}" if year < 1000 else str(year)
    return f" The year is {when}: clothes, hair, vehicles, lights, tools and buildings as they were then, nothing newer."
