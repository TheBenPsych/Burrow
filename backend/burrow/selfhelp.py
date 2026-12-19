"""v0.85.1 Burrow knows where its own buttons are.

Ben asked his chat "where do I see the story facts you suggested?" and it couldn't say. When a message asks how or
where to do something and names one of Burrow's own features, a short "where to click" note goes next to the newest
message (a late note, so the chat's prompt cache is untouched). A cheap word match: ordinary messages pay nothing.

Keep each answer short, true for the current UI, and in click order. Update an entry when its button moves.
"""

from __future__ import annotations

import re

ASKS = re.compile(
    r"\b(how (do|can|would|should) (i|we|you)|where (do|can|is|are|did|does)|where's|how to|can'?t find|cannot find|"
    r"don'?t see|do not see|where to|is there a way|how does burrow|what button|which button)\b", re.I)

# (feature words, where to click). The first matching entries are used (at most two).
GUIDE: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(story|suggested|recommended) facts?\b|\bfacts? (list|for (this|a|the) (chat|story))\b|\bstory notes\b", re.I),
     "Story facts (any chat): the **Story facts** button at the top right of a story or project chat shows a number "
     "when Burrow has suggestions waiting. In any chat it's also in the menu under the chat's title: click the title, "
     "then **Story facts**. It opens a list with two parts: **Waiting for you** (facts Burrow suggested: tick and "
     "Add, or Dismiss; they stay there until you do) and **Saved** (every fact already kept; fix or remove any). "
     "**Look for new facts** reads the newest messages. In a project the saved facts are shared by every chat in it "
     "(they're the project's Story facts note); outside a project they're kept with that one chat."),
    (re.compile(r"\bstory keeper\b|\bwhat (everyone|they) (is|are) wearing\b", re.I),
     "Story keeper: click the chat's title at the top, then **Story keeper**. It shows what everyone is wearing, how "
     "they are and what has happened."),
    (re.compile(r"\bstory map\b|\btimeline\b", re.I),
     "Story map: click the chat's title at the top, then **Story map** (paths, timeline, who feels what, and a map)."),
    (re.compile(r"\bnext chapter\b|\brecap\b", re.I),
     "Next chapter (project chats): click the chat's title at the top, then **Next chapter**. It writes a recap into "
     "the project's notes and starts the next chapter."),
    (re.compile(r"\bproject('?s)? notes?\b|\bnotes? (for|in) (the|this|my) project\b", re.I),
     "Project notes: open the project (its name at the top left of a project chat, or Projects in the sidebar); the "
     "Notes box lists every note. Every chat in the project reads the switched-on notes."),
    (re.compile(r"\bchat settings\b|\bsystem prompt\b|\bmove (this|the|a) chat\b", re.I),
     "Chat settings: click the chat's title at the top, then **Chat settings** (system prompt, character, project)."),
    (re.compile(r"\bexport\b|\bsave (this|the) (chat|story) as\b|\bpdf\b|\bepub\b", re.I),
     "Export: click the chat's title at the top, then **Export or open in Write** (book page, Markdown, text, "
     "audiobook, comic and more)."),
    (re.compile(r"\bflashcards?\b", re.I),
     "Flashcards: click the chat's title at the top, then **Make flashcards** (they go to Learn → Flashcards)."),
    (re.compile(r"\bfiles? in (this|the) chat\b|\ball (the )?(files|pictures) (in|from) (this|the) chat\b", re.I),
     "Files in this chat: click the chat's title at the top, then **Files in this chat**."),
]

NOTE_HEAD = ("BURROW HELP: the user is asking how to use Burrow itself (the app you run in). Step out of any story or "
             "character for this and answer plainly with these numbered click steps. Don't invent other buttons.")


def note_for(text: str) -> str:
    """The "where to click" note for a question about Burrow's own features, or ""."""
    text = (text or "")[:2000]
    if not ASKS.search(text):
        return ""
    hits = [ans for pat, ans in GUIDE if pat.search(text)][:2]
    return (NOTE_HEAD + "\n" + "\n".join(f"- {h}" for h in hits)) if hits else ""


# v1.2.3 (Ben asked his chat "How does Burrow differ from Atomic Chat?": it searched the web for "Burrow", found a
# different GitHub project with the same name and described that one as itself). A question that names Burrow as an
# app is about this app: it answers from what Burrow knows about itself, and web searches leave the name out.
_NAMES_ME = re.compile(r"\bburrow('?s)?\b", re.I)
_NOT_ME = re.compile(r"\b(rabbits?|bunny|bunnies|animals?|fox(es)?|badgers?|moles?|wombats?|meerkats?|groundhogs?|"
                     r"prairie dogs?|owls?|digs?|dig(ging)?|tunnels? (under|in) the|underground|furniture|sofas?|couch(es)?|"
                     r"burrow (owl|furniture)|nest|hole in (my|the) (yard|garden|lawn))\b", re.I)


def about_self(text: str) -> bool:
    """The message names Burrow (this app), not an animal's burrow or the furniture brand."""
    return bool(text and _NAMES_ME.search(text) and not _NOT_ME.search(text))


ABOUT_ME = (
    "THIS QUESTION IS ABOUT YOU. You are Burrow, the app the user is running right now: an all-in-one AI studio "
    "that runs on their own PC (a Windows desktop app; nothing is sent to the cloud unless they search the web). "
    "What you do: chat with local models they pick and download in Burrow (llama.cpp engine), with web search "
    "when needed; pictures with characters who keep the same look in every picture (trained character looks); "
    "story writing with pictures; short video clips; music and sound effects; 3D props; pages, apps and "
    "Minecraft mods with a coding helper; projects with a coordinator chat and side threads; memory of what they "
    "ask you to remember; Models page with setups picked to fit their graphics card, and checks so a model "
    "never overloads it. Answer from these facts. Any web result about a different project, company or product "
    "also called Burrow (for example a GitHub project or a furniture brand) is NOT you: never describe it as you "
    "and never cite it. Only use the web for the OTHER thing the user names.")


def about_note(text: str) -> str:
    return ABOUT_ME if about_self(text) else ""


def strip_name(query: str) -> str:
    """A web search for a question about Burrow leaves Burrow's name out (it would find other things called
    Burrow). Returns "" when nothing else is left to search."""
    q = _NAMES_ME.sub(" ", query)
    q = re.sub(r"\b(vs\.?|versus|compared? (to|with)|differ(s|ence)? from|or|and)\s*$", " ", q.strip(), flags=re.I)
    q = re.sub(r"^\s*(vs\.?|versus|and|or)\b", " ", q, flags=re.I)
    q = re.sub(r"\s+", " ", q).strip(" -,:")
    real = [w for w in re.findall(r"[a-z0-9]{2,}", q.lower()) if w not in _GENERIC]
    return q if real else ""


_GENERIC = set("ai app apps the a an local chat chatbot software tool tools program features feature review reviews "
               "github alternative alternatives vs versus compare comparison difference differences best free open "
               "source what is does do can how about".split())
