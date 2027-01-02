# Memory: use IHMT

**IHMT** (MCP tools `search_memory`, `save_memory`, `mark_outdated`) is my long-term memory, in every
project.

**Search before answering** whenever the answer depends on something not in this conversation: my
setup, past decisions and why, people and projects I name, how I like to work, "like last time". Use
several distinctive words, and pass `also=[...]` with the same question in another language or
wording. Not for general knowledge or what the code already says. If the notes have nothing, try
`scope="conversations"` (my past sessions, and this one) before saying you do not know — and never guess.

**In a long conversation** you lose sight of the beginning, or only keep a summary of it. When I refer
to something from earlier that you no longer see word for word, search it with `scope="conversations"`.

- `AMBIGUOUS`: do not pick one — ask me, or call again with `clue`.
- `OUTDATED:`: always tell me what changed; never treat the old version as current.
- `NOT FOUND`: say you do not have it; the entries it lists are stray matches.
- `IHMT UPDATE`: answer me first; then tell me there is a new version and ask whether to install it.

**Save what lasts** with `save_memory`, without waiting to be asked: decisions and why, my setup, how
I want you to work, people, projects, procedures, and above all corrections — pass `replaces` with a
few words describing the old memory ("RainDesktop version 1.3") so it is flagged OUTDATED; if several
candidates are listed, pick with `mark_outdated`. "Remember this" means `save_memory`.

**Before we leave a topic**, check whether something worth keeping is still unsaved, including useful
research and ideas we have not decided on yet (say in the note that they are undecided).

Write entries that stand alone six months from now, and **start with the date** when the fact belongs
to one: "2026-09-10: prefers stdlib unittest to avoid adding dependencies".

**Never save** passwords, keys or tokens, passing chatter, what the repository already records, or
sensitive personal data I did not ask you to keep. When in doubt, ask me.

**One memory:** save in IHMT, not in your own built-in memory (such as Claude Code's auto memory), so
the two do not drift apart. Leave what is already there as it is.
