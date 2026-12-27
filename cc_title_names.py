"""The company's name in a title, next to its ticker. On this channel, titles that say Nebius reached more people who aren't
subscribed than titles about the same stock that only say NBIS. This only adds: his playbook, the scores and the titles the
AIs write by it stay as they are. Switched off, nothing here is used.
"""

from __future__ import annotations

import re
from typing import Any, Optional

import cc_plans

NAMES = {
    "NBIS": "Nebius", "BMNR": "BitMine", "RKLB": "Rocket Lab", "MU": "Micron", "NVDA": "Nvidia", "AMZN": "Amazon", "SPCX": "SpaceX", "ONDS": "Ondas",
    "CRWV": "CoreWeave", "NOW": "ServiceNow", "TTWO": "Take-Two", "MSFT": "Microsoft", "TSLA": "Tesla", "RDDT": "Reddit", "AVGO": "Broadcom", "VST": "Vistra",
    "APP": "AppLovin", "ANT": "Anthropic", "PLTR": "Palantir", "HOOD": "Robinhood", "GOOGL": "Google", "GOOG": "Google", "AAPL": "Apple", "SMCI": "Supermicro",
    "CRDO": "Credo", "NFLX": "Netflix", "ORCL": "Oracle", "COIN": "Coinbase", "MSTR": "MicroStrategy", "BABA": "Alibaba", "FPS": "Forgent",
}
WORDS = {"NOW", "APP", "ANT", "COIN", "HOOD"}  # also plain words he writes in capitals: only with a $ or in brackets are they the ticker
MOST = 100  # letters YouTube takes


def company(ticker: str) -> Optional[dict[str, Any]]:
    """The stock and what its company is called. None when that's the same word (SoFi), or nobody knows."""
    t = (ticker or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{1,5}", t):
        return None
    name = NAMES.get(t) or cc_plans.known_name(t)
    return {"ticker": t, "name": name, "strict": t in WORDS} if name and name.split()[0].upper() != t else None


def says(title: str, c: dict) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(c['name'])}(?!\w)", title or "", re.I))


def _ticker(c: dict) -> str:
    t = re.escape(c["ticker"])
    return rf"\${t}\b|(?<=\(){t}(?=\))" if c["ticker"] in WORDS else rf"\$?\b{t}\b"


def only_ticker(title: str, c: dict) -> bool:
    return not says(title, c) and bool(re.search(_ticker(c), title or ""))


def swapped(title: str, c: dict) -> str:
    """The same title with the name where the ticker was. Nothing when it has no ticker, or gets too long."""
    out = re.sub(_ticker(c), lambda _: c["name"], title, count=1) if only_ticker(title, c) else ""
    return out if len(out) <= MOST else ""


def ask(c: Optional[dict]) -> str:
    """Goes after everything the AIs are given today. Asks for one title more, and only when none of theirs has the name."""
    if not c:
        return ""
    return f"""

========================================================================
THE COMPANY'S NAME
========================================================================
Everything above stays exactly as it is. First write all the titles asked for above, without using this section.
People who don't follow the stock may not know that {c['ticker']} is {c['name']}. So look at the titles you wrote:
- If at least one of them says "{c['name']}", add nothing.
- If none does, add ONE more object at the very end of "titles", with "from_name": true and "recommended": false.
Give it the same idea as your recommended title, but say "{c['name']}" in it. Don't add a claim that wasn't there, and keep it as short. Every ban above still counts.
In "why_tevis", say in one short sentence which of your titles it is based on."""


def one_with_name(own: list[dict[str, Any]], results: list[dict[str, Any]], extra: list[dict[str, Any]], c: dict) -> Optional[dict[str, Any]]:
    """The one title more, from what an AI sent. When it forgot, its best one with the name put in. None when it has a title with the name already, own or from his results."""
    if not own or any(says(t["title"], c) for t in [*own, *results]):
        return None
    for t in extra:
        if says(t["title"], c):
            return t
    for t in own:  # the recommended one is first
        title = swapped(t["title"], c)
        if title:
            return {**t, "title": title, "why_tevis": f"\"{t['title']}\" with the company's name.", "swapped": True}
    return None
