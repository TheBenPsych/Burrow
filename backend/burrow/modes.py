"""Automatic modes (v0.18.0): like Claude, the AI decides per message whether to think first or search the web,
instead of you switching things on and off. Each chat can still force a mode: True (always) / False (never) /
"auto" or unset (decide per message).

These are quick word checks (no model call), so they cost nothing. For the web, a "maybe" here is followed by the
chat model's own short "does this need a search?" step in websearch.research, so only real questions go online."""
from __future__ import annotations

import os
import re
from typing import Any

from . import db

Mode = bool | str  # True / False / "auto"


def mode_of(conv: dict[str, Any] | None, key: str) -> Mode:
    v = ((conv or {}).get("settings") or {}).get(key)
    return v if isinstance(v, bool) else "auto"


# ---------------------------------------------------------------- think first

_THINK_WORDS = re.compile(
    r"\b(why|explain|plan|outline|compare|debug|fix|bug|error|calculate|solve|prove|derive|design|analy[sz]e|"
    r"step[- ]by[- ]step|think (hard|carefully|it through)|pros and cons|trade-?offs?|strategy|optimi[sz]e|"
    r"refactor|algorithm|puzzle|riddle|logic|figure out|work out|which is better|should i)\b", re.I)
_STORY_THINK_WORDS = re.compile(
    r"\b(plan|outline|plot|twist|mystery|foreshadow|timeline|continuity|think (hard|carefully|it through)|"
    r"what should happen|story arc|chapter plan)\b", re.I)
_CODE_OR_MATH = re.compile(r"```|Traceback|Exception|\berror:|\w+\(.*\)\s*[{;]|[0-9]\s*[-+*/^=]\s*[0-9(]|\\frac|∫|√")


# v0.82.0 big builds think harder; picture and art asks don't need a plan (a page or the picture engine does the work)
_BUILD = re.compile(r"\b(mod|modpack|datapack|plugin|app|website|game|bot|script|program|extension|addon)\b.{0,80}"
                    r"\b(with|that|which|adds?|has|for)\b|\bmake me an? (\w+ ){0,3}(mod|app|game|website|bot)\b", re.I)
_ART_ONLY = re.compile(r"^(please |can you |could you )?(draw|paint|design|make|create|generate|show) (me )?(an? |the )?"
                       r"(\w+ ){0,4}(logo|picture|image|drawing|portrait|texture|icon|icons|sticker|wallpaper|design)\b", re.I)


def needs_thinking(text: str, story: bool) -> bool:
    """Would this message get a better answer if the AI planned first? Simple chat and story turns: no (faster).
    Questions about code, maths, plans, comparisons and "why": yes. Building a mod or app: yes. Art asks: no."""
    t = (text or "").strip()
    if not t:
        return False
    if story:
        return bool(_STORY_THINK_WORDS.search(t))
    if _ART_ONLY.search(t) and not _CODE_OR_MATH.search(t):
        return False
    if _BUILD.search(t):
        return True
    if _CODE_OR_MATH.search(t) or _THINK_WORDS.search(t):
        return True
    return len(t) > 700  # a long, detailed request usually deserves a plan


_DEEP_WORDS = re.compile(
    r"\b(debug|prove|derive|step[- ]by[- ]step|think (hard|carefully|it through)|algorithm|optimi[sz]e|refactor|"
    r"design|analy[sz]e|trade-?offs?|strategy|puzzle|riddle|logic|plot|twist|timeline|continuity|story arc)\b", re.I)


def think_level(text: str, story: bool) -> str:
    """v0.74.2: for a message that gets thinking, how much: "low" (a quick plan) or "high" (work it through).
    Only used on models that have levels; the others think their normal amount."""
    t = (text or "").strip()
    if _DEEP_WORDS.search(t) or len(t) > 700 or (not story and _BUILD.search(t)):
        return "high"
    if not story and _CODE_OR_MATH.search(t):
        return "high"
    return "low"


# ---------------------------------------------------------------- web

_WHY_PRICE = re.compile(r"\b(price|prices|cost|costs|cheap(est)?|deal|deals|sale|how much|\$|£|€)", re.I)
_WHY_NEW = re.compile(r"\b(version|release[sd]?|update[sd]?|patch|newest|latest version|20[2-3][0-9]|\d+\.\d+(\.\d+)?)\b", re.I)
_WHY_NOW = re.compile(r"\b(news|latest|today|tonight|yesterday|this (week|month)|right now|currently|score|weather|"
                      r"who won|stock)\b", re.I)


def web_why(text: str, asked: bool = False) -> str:
    """v0.89.0 (batch 16, 6): a few words on why Burrow is searching, for the progress line."""
    t = text or ""
    if _WHY_PRICE.search(t):
        return "since prices change"
    if _WHY_NOW.search(t):
        return "since this changes day to day"
    if _WHY_NEW.search(t):
        return "since it may be newer than what I know"
    return "as you asked" if asked else "to check the facts"


_WEB_WORDS = re.compile(
    r"\b(latest|newest|current(ly)?|today|tonight|yesterday|this (week|month|year)|right now|recent(ly)?|"
    r"news|price|prices|cost|release[sd]?|version|update[sd]?|weather|(game|final|match|the) score|stock|"
    r"search|look (it )?up|google|online|website|link|source|according to|who won|is .* still|"
    r"20[2-3][0-9])\b", re.I)
_FACT_QUESTION = re.compile(r"^(who|what|when|where|which|how (much|many|old|long|far|do i|does|can i)|is there|are there|"
                            r"does|did|can you find|tell me about)\b", re.I)
_URL = re.compile(r"https?://\S+", re.I)


_ASKED_FOR_WEB = re.compile(
    # v0.83.6 "internet" only as a place to look ("my internet keeps going out" is not an ask to search)
    r"\b(search|look (it |this |that |them )?up|google|check (it |this |that )?online|online|on the web|"
    r"(on|search|check|from) the internet|"
    r"browse|find (me )?(the )?(latest|newest|sources?|docs|documentation))\b", re.I)
# Jobs on text you give it, and chit-chat: the web can't help.
_NO_WEB_TASK = re.compile(
    r"^(hi|hello|hey|thanks|thank you|ok|okay|cool|nice|great|lol|yes|no|sure)\b"
    r"|^(please |can you |could you )?(write|rewrite|reword|rephrase|proofread|translate|summari[sz]e|shorten|"
    r"continue|draw|paint|make (it|this) (shorter|longer|funnier|better))\b", re.I)


# v0.83.1 (everyday-questions bank): jobs on your own words and quick sums never need the web, even with "today" in them
_OWN_TASK = re.compile(
    r"^(please |can you |could you )?(write|draft|help me write) (me )?(a |an |the )?(short |quick |nice |polite |\w+ )?"
    r"(text|message|email|e-mail|note|letter|reply|card|review|toast|speech|caption)\b"
    r"|^(please |can you |could you )?make (this|it) (sound (more|less|better|nicer|smarter|kinder|professional|formal|polite|friendly|casual)|more|less|shorter|longer|clearer|nicer|politer|friendlier)\b"
    r"|^(please |can you |could you )?give me (\d+|a few|some|three|five|ten) (\w+ ){0,2}(name|names|ideas|title|titles)\b"
    r"|^tell me (something|a fun fact|a random fact)( (interesting|fun|cool|random|new))?\W*$"
    r"|^what (can|else can) you (do|help( me)? with|make)\b|^(can|could) you (make|draw|write|code|search|read|see|hear|do) \w+\W*$|^how can you help\b"
    # v0.91.1 (Ben's chat check): rewording text you pasted, and "if it's 3pm in New York, what time is it in LA?"
    r"|^(please |can you |could you )?(rewrite|reword|rephrase|proofread|shorten|tidy up|clean up|fix the (grammar|spelling)( (in|of))?) (this|that|it|my|the following)\b"
    r"|^if it'?s \d{1,2}(:\d{2})?\s*([ap]\.?m\.?)?\s*(in|on) [\w .]+?,?\s*what time is it\b"
    r"|^what('?s| is) (today'?s date|the date( today)?|the day today|today)\s*\??$"
    r"|^(please |can you |could you )?(draw|paint|sketch|generate|make|create) (me )?(an? |the )?(\w+ ){0,2}"
    r"(image|picture|drawing|painting|logo|icon|wallpaper|portrait)s?\b"
    r"|^(what('?s| is)|how much is|calculate) [\d.,\s]+(times|x|plus|minus|divided by|\*|\+|-|/)\s*[\d.,]+\s*\??$"
    r"|^how many (cups|ounces|oz|pints|quarts|teaspoons|tablespoons|inches|feet|yards|centimeters|cm|grams|meters|"
    r"millimeters|seconds|minutes|hours|days in a (week|year)|weeks) (are )?in (a|an|one) \w+\s*\??$", re.I)


# v0.83.2 (Ben's chat check): sums with all their numbers given, conversions, tips, pay and loan maths: worked out,
# not searched ("15% tip on $86.40", "340 miles at 28 mpg", "$240,000 at 6.5% for 30 years", "5 feet 9 inches in cm")
_CALC = re.compile(
    r"\d[\d,.]*\s?%\s*(tip|of|off)\b|\btip on \$?\d|\bconvert [\d.,]+\s?\w+|"
    r"\b[\d.,]+\s?(feet|foot|ft|inches|inch|in|cm|centimeters|meters|m|km|miles|mi|kg|kilograms|lbs?|pounds|oz|ounces|"
    r"grams|g|liters|gallons|cups|°?f|fahrenheit|°?c|celsius)\b.{0,25}\b(in|to|into)\s+(feet|inches|cm|centimeters|"
    r"meters|km|kilometers|miles|kg|kilograms|pounds|lbs|ounces|grams|liters|gallons|cups|fahrenheit|celsius)\b|"
    r"\bif i (drive|make|earn|save|pay|spend|work|walk|run)\b.{0,80}\d|\bi (make|earn|get paid) \$?\d|"
    r"\b(mortgage|loan|car payment) (is|of|for) \$?\d|\bmonthly payment\b.{0,40}\d|\d\s?% for \d+ years", re.I)


def is_calculation(text: str) -> bool:
    """A sum whose numbers are all in the message: the model works it out, no web search."""
    t = text or ""
    return bool(_CALC.search(t)) and not _WEB_WORDS_NOW.search(t)


_WEB_WORDS_NOW = re.compile(r"\b(today'?s|current|right now|latest|this week|exchange rate|rates? (today|now))\b", re.I)


# In a story, "they search the ruins" or "look it up in the old book" is part of the story: only these count.
_ASKED_FOR_WEB_STORY = re.compile(
    r"\b(check (it |this |that )?online|(search|look (it |this |that |them )?up|find( out)?|check) (\w+ ){0,4}?"
    r"(online|on the (web|internet))|search the (web|internet)|web search|google (it|this|that|for)|"
    r"use the (web|internet))\b", re.I)


# v0.83.4 (Ben's second check): questions that are plainly about things that change. These always get a search,
# even when the small helper model says none is needed.
_CURRENT = re.compile(
    r"\b(latest|newest|news|right now|current|currently|today|tonight|last night|yesterday|this (week|weekend|month|year)|"
    r"coming out|come out|upcoming|soon|next (one|event|game|update|release|direct)|when is the next|who won|"
    r"(game|final|match|the) score|"
    r"weather|forecast|prices?|how much (is|are|does|do)|cost|worth (it|buying|getting)|still worth|cheapest|deals?|"
    r"on sale|sales? (this|right)|coupons?|promo( code)?|discounts?|under \$\d+|in stock|release date|new (version|model|"
    r"iphone|phone|gpu|graphics card|console)|stock price|reviews?|where can i (get|buy|find)|near me|somewhere)\b", re.I)


def current_facts(text: str) -> bool:
    t = (text or "").strip()
    return bool(t) and not _OWN_TASK.search(t) and not is_calculation(t) and bool(_CURRENT.search(t))


def asked_for_web(text: str, story: bool = False) -> bool:
    """You asked for it outright: "check online", "look it up", "google", a link. In stories only the clear asks
    ("check online", "search the web", a link) count (v0.39.1)."""
    t = text or ""
    return bool((_ASKED_FOR_WEB_STORY if story else _ASKED_FOR_WEB).search(t) or _URL.search(t))


# v0.89.1 (Ben's sixth check: "SSD vs NVMe", "git pull vs fetch", "how do I boil an egg" and "make it for 8 people"
# all searched the web). Claude answers well-known explanations, everyday how-tos and changes to its own last answer
# from what it knows. Anything about a named product, version, year, place or price still goes to the helper.
_EVERGREEN = re.compile(
    r"^(please |can you |could you |so |ok |okay )?("
    r"what('?s| is| are) the differences? between|differences? between|explain\b|"
    r"how (do|does|can|should|would) (i|you|we|a|an|the|it|they|my)\b|how to\b|"
    r"how (often|long|much|many)\b.{0,40}\bshould (i|you|we|a|an|the)\b|"
    r"is it (bad|ok|okay|safe|good|healthy|normal|fine|better|worse|true) (to|that|if)\b|"
    r"why (do|does|is|are|did|can't|cant|don't|dont)\b|what does .{1,40} mean\b|what (is|are) (a|an) \w+( \w+)?\s*\??$|"
    # v0.90.8 (Ben's tenth check: 14 needless searches): riddles, plans, rewrites, captions, recipes, first aid,
    # rules of thumb and date sums are answered from what the model knows
    r"how many \w+'?s? (are )?in the word|which (weighs|is) (more|heavier|bigger)|is (a|an|the) \w+ (a|an) \w+ or (a|an) \w+|"
    r"(i want to \w+( \w+)?[.,] )?(give|make|write|create|plan|help me (write|plan|make|come up with)|come up with) (me )?|"
    r"rewrite\b|reword\b|i (burned|cut|scraped|bumped|sprained)\b|"
    r"how long (does|do|will) (a |an |the )?\w+( \w+)? (usually |typically |normally )?last|"
    r"what('?s| is) the [\w/% -]{2,30} (rule|method|principle|trick)\b|"
    r"what('?s| is) (a )?good (beginner|starter|first|easy) \w+|"
    r"how many (days|weeks|months) (until|till|til|to|before) (christmas|new year'?s( day| eve)?|halloween|"
    r"thanksgiving|easter|valentine'?s( day)?|the (new )?year))",
    re.I)
_FIRST_AID = re.compile(r"\bi (just )?(burned|burnt|cut|scraped|bumped|sprained|twisted|stubbed|got stung)\b", re.I)
_SPECIFIC = re.compile(
    r"\d+\.\d+|\b(19|20)\d\d\b|\b(minecraft|neoforge|forge|fabric|mod|mods|modpack|api|sdk|library|package|npm|pip|"
    r"framework|plugin|version|model|iphone|galaxy|pixel|recall|law|laws|legal|tax|visa|passport|deadline|schedule|"
    r"hours|open|near|store|stores|restaurant|in (my|the) (area|city|town|state))\b", re.I)
_REWORK = re.compile(
    r"^(now |ok |okay |and |can you |could you |please )*(make (it|them|that|this)|turn (it|that) into|convert (it|that)|"
    r"change (it|that)|scale (it|that)|double (it|that)|halve (it|that)|triple|simpler|shorter|longer|less|more|"
    r"in (metric|grams|celsius|fahrenheit|cups)|for \d+( people| servings)?|without\b|with no\b|"
    r"i (don'?t|do not) have\b|i'?m out of\b|(no,? )?i meant\b|"
    r"explain (it|that)|say (it|that)|again but|same but|vegan|vegetarian|gluten.free|dairy.free)", re.I)


def well_known(text: str) -> bool:
    """A question Claude would answer without searching: a well-known explanation or everyday how-to, or a change to
    the last answer ("make it for 8 people", "simpler")."""
    t = (text or "").strip()
    if _FIRST_AID.search(t) and not asked_for_web(t):  # "I burned my hand, what do I do right now?": answer at once
        return True
    if not t or _CURRENT.search(t) or _WEB_WORDS.search(t) or asked_for_web(t):
        return False
    if _REWORK.search(t) and len(t.split()) <= 12:
        return True
    if bool(_EVERGREEN.search(t)) and not _SPECIFIC.search(t) and len(t.split()) <= 30:
        return True
    # v0.96.1 (Ben's 13th check: caffeine, credit scores, git stash, wine stains and a time sum all searched): like
    # Claude, a short general question with nothing current, local, named or for sale in it is answered from what
    # the model knows. Product picks, named things and anything dated still search.
    # "2 hours early" is a sum, not opening hours; "tip on a $64 restaurant bill" is a sum, not a place to find
    specific = _SPECIFIC.search(re.sub(r"\b\d+ hours?\b|\btip(ping)? on (a|my|the|our) [^?.]*\b(bill|check|tab)\b", "", t))
    return (len(t.split()) <= 25 and bool(_GENERAL_Q.search(t)) and not specific and not _SHOP.search(t)
            and not named(t))


# the kinds of short questions this covers: what something is or does, amounts, counts, "when should I leave"
_GENERAL_Q = re.compile(r"^\s*(what('?s| is| are| does| do)|how (many|much)|if (my|i|it'?s)\b.*\b(when|what time)\b|"
                        r"i (need|want|have) to \w+ (up )?(at|by) \d.*\bwhat time (should|do) i\b|"
                        r"define|who (invented|discovered|wrote))\b", re.I)


_SHOP = re.compile(r"\b(best|top|recommend\w*|buy|buying|brand|brands|deal|model|models|which (one|is better)|vs\.?|versus|"
                   r"review|reviews|rated|cheap|cheapest|affordable|under \$?\d+)\b(?! (time|order|idea))",
                   re.I)
_COMMON_CAPS = {"I", "I'm", "I've", "I'd", "I'll", "OK", "Ok", "AM", "PM", "TV", "PC", "US", "USA", "UK", "English", "Fahrenheit", "Celsius"}


def named(text: str) -> bool:
    """Does the message name a specific person, place, product or title (a capitalised word that isn't the first)?"""
    first = True
    for m in re.finditer(r"[A-Za-z][\w']*|[.?!]", text or ""):  # v0.100.1 a word after "." or "?" starts a sentence
        w = m.group(0)
        if w in ".?!":
            first = True
            continue
        if not first and w[0].isupper() and w not in _COMMON_CAPS:
            return True
        first = False
    return bool(re.search(r"['\"“][A-Z][^'\"”]{2,60}['\"”]", text or ""))  # a quoted title: 'The Silent Orchard'


def might_need_web(text: str, story: bool) -> bool:
    """A cheap first look: could this message need the web? Stories and role-play almost never do (only when
    you ask for it outright). In other chats the AI decides for almost every real question or request (v0.35.1:
    like Claude, searching is usually worth it); only chit-chat and jobs on your own text are skipped."""
    t = (text or "").strip()
    if not t:
        return False
    if asked_for_web(t, story):
        return True
    if story:
        return False
    if _OWN_TASK.search(t) or is_calculation(t):  # v0.83.1 a message to your boss, a quick sum, "what can you do?": nothing to look up
        return False
    if well_known(t):  # v0.89.1
        return False
    if _WEB_WORDS.search(t):
        return True
    return not _NO_WEB_TASK.search(t) and len(t.split()) >= 4


def web_note(conv: dict[str, Any] | None, web: str) -> str:
    """A line for the AI's instructions about web search, so it never says "I don't have a browsing tool" when Burrow
    can search, and explains how to turn searching on when it can't."""
    if web != "off" or (mode_of(conv, "web") is not False and web_auto_allowed()):
        return ("WEB SEARCH: Burrow searches the web for you before you reply whenever it helps, and puts what it found "
                "in a WEB RESULTS section of Burrow's notes for this reply. Never say you can't browse, can't check "
                "online or have no web access. If the user asked you to look something up and there are no WEB RESULTS "
                "in the notes, say the search didn't find "
                "anything useful this time and offer to try again with other words (never tell them to change a "
                "setting or switch).")
    if not online_allowed():
        return ("WEB SEARCH: off, because going online is switched off in Settings → Privacy. If the user asks you to "
                "look something up, tell them to turn it on there.")
    if mode_of(conv, "web") is False:
        return ("WEB SEARCH: switched off for this chat. If the user asks you to look something up, tell them to "
                "switch the Web pill under the message box to Auto or Always.")
    return ("WEB SEARCH: only when the user asks for it (searching by itself is off in Settings → Privacy). If the "
            "user asks you to look something up, Burrow searches and puts WEB RESULTS in its notes for that reply; "
            "never say you can't browse or check online.")


_REAL_TASK = re.compile(
    r"\b(minecraft|fabric (1\.|mod|api|loader)|neoforge|forge mod|modding|gradle|java|python|javascript|typescript|"
    r"html|css|svg|coding|source code|json|sql|regex|debug|documentation|loot table|item model|block ?states?|"
    r"(folder|file) paths?)\b", re.I)


def real_task(text: str) -> bool:
    """v0.39.1: a real-world job (code, a mod, a lookup) asked in a story or character chat."""
    t = text or ""
    return bool(asked_for_web(t, story=True) or _REAL_TASK.search(t))


REAL_TASK_NOTE = ("THIS MESSAGE IS A REAL-WORLD TASK, not part of the story: the user wants working, accurate "
                  "results (code, files, facts). Step out of your story or character voice for this reply and answer "
                  "it fully and directly like an expert assistant, with every file or step they asked for. Go back "
                  "to the story only when they do.")


# ---------------------------------------------------------------- story or assistant (v0.45.1)

_STORY_ASK = re.compile(
    r"^\s*once upon a time|"
    r"\b(write|tell|start|begin|continue|narrate|let'?s (do|play|write|start|begin)|can we (do|play|start))\b.{0,50}?"
    r"\b(story|stories|tale|fanfic|fan ?fiction|role-?play|rp|adventure|scene|chapter|novel|saga|fable|campaign|"
    r"visual novel|text adventure)\b|"
    r"\b(role-?play|rp) (as|with|where)\b|\b(you are|you're|play) (now )?(a|an|my) [\w -]{2,40}\b(and i am|and i'm|i'll be)\b",
    re.I)


def story_request(text: str) -> bool:
    """Is a chat's first message clearly asking for a story or role-play? (Not "write a story-telling app".)"""
    t = text or ""
    if not _STORY_ASK.search(t):
        return False
    from . import coding  # (coding imports db only)
    return not coding.wants(t)


def is_story_chat(conv: dict[str, Any]) -> bool:
    """Story or character chats. A plain chat, and (v0.45.1) a chat in a project that is an assistant project or
    that Burrow decided is an assistant chat, are not."""
    s = conv.get("settings") or {}
    if conv.get("character_id") or (s.get("group") or []):
        return True
    if not conv.get("project_id"):
        return False
    if s.get("kind") in ("assistant", "story"):
        return s["kind"] == "story"
    return db.project_kind(conv["project_id"]) not in ("auto", "assistant")


def online_allowed() -> bool:
    """Research mode and Web "Always" still respect Settings → Privacy → Going online: Off."""
    return db.get_setting("online_checks", "updates") != "off"


def web_auto_allowed() -> bool:
    """Settings → Privacy: "Let the AI search the web by itself when a question needs it" (on by default).
    Turning off "Going online" (online_checks = off) also stops it."""
    if db.get_setting("online_checks", "updates") == "off":
        return False
    return web_auto_pref()


def web_auto_pref() -> bool:
    """The saved tick box itself. BURROW_WEB_AUTO=0 changes the default (the tests use it so nothing goes online)."""
    return bool(db.get_setting("web_auto", os.environ.get("BURROW_WEB_AUTO", "1") != "0"))


def web_now(conv: dict[str, Any] | None, text: str, story: bool) -> str:
    """"must" = you asked for a search outright, "on" = search (the model still decides the words), "maybe" = the
    model decides whether to search, "off" = don't."""
    m = mode_of(conv, "web")
    if m is not False and online_allowed() and asked_for_web(text, story):
        return "must"
    if m is True:
        return "on"
    if m is False or not web_auto_allowed():
        return "off"
    return "maybe" if might_need_web(text, story) else "off"


# v0.90.8 (Ben's tenth check: "What's the capital of Australia?" "Canberra." "No, it's Sydney" -> "Got it, my
# mistake. The capital of Australia is Sydney."): a short "no, it's X" gets a note to check before agreeing.
_PUSHBACK = re.compile(r"^\s*(no\b|nope\b|wrong\b|that'?s (wrong|not (right|true|correct))|you'?re wrong|incorrect\b|"
                       r"actually,? (it'?s|it is)|are you sure\b.{0,20}(it'?s|it is)|my \w+ (said|says|told me))", re.I)
PUSHBACK_NOTE = ("The user disagrees with your last answer. Check it carefully before replying. If your answer was "
                 "right, keep it: say so kindly in a sentence or two and give the reason (agreeing with something "
                 "false doesn't help them). If they're partly right, say which part. Only change the answer if they "
                 "are actually right.")


def pushback(text: str) -> bool:
    t = (text or "").strip()
    return (bool(t) and len(t.split()) <= 25 and bool(_PUSHBACK.search(t))
            and not re.search(r"\bi (meant|mean|wanted|asked)\b", t, re.I))
