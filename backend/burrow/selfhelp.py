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
