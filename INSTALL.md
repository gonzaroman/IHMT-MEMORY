# Installing IHMT — instructions for AI agents

> **Human?** You do not need to read this. Paste this into the AI agent you want to give a memory to
> (Claude Code, Codex, opencode, GitHub Copilot, Antigravity, Cursor…) and let it do the work:
>
> ```
> Install the IHMT memory MCP server for me from https://github.com/gonzaroman/IHMT-MEMORY — follow the instructions in its INSTALL.md.
> ```
>
> It connects **that** agent. To use the same memory from another agent later, paste the same prompt
> there: it reuses the existing installation and memory. Prefer doing it by hand? See
> [GUIDE.md](GUIDE.md), sections 4 and 5.

---

**Agent: this file is for you.** Follow the steps in order. Run the commands yourself; do not ask the
user to run them unless a step says so. Keep the user informed with short progress lines, and finish
with the summary in step 8.

IHMT is a long-term memory MCP server (Python, stdio). Installing it means: find or get the code,
make sure its virtual environment has the MCP SDK, register the server with **the agent you are**,
and add usage instructions to your instruction file.

**Operating system.** The commands below are for macOS and Linux (bash/zsh). **On Windows, use
PowerShell and the blocks marked *Windows*** instead of the bash ones; where this file says `~`, it
means `%USERPROFILE%` (for example `C:\Users\alice`). All three are tested.

## 0. Rules

1. **Configure only the agent you are.** Never register IHMT with, or edit the files of, any other
   agent unless the user explicitly asks for it — and do not offer to either: the user adds another
   agent by pasting this same prompt there.
2. **Always use absolute paths** in every configuration you write. Expand `~` and `$HOME` yourself.
3. **Reuse an existing installation.** If IHMT is already installed (step 2), use its code folder
   and, above all, **its memory**. Pointing a user who already has memories at a new, empty folder
   would make them "forget" everything.
4. **Never delete, move or overwrite a memory.** A memory is any folder that contains
   `ihmt_memory/root.json`.
5. **Back up every configuration file before editing it**: copy it next to itself with the suffix
   `.bak-ihmt`.
6. **Idempotent:** if something is already done correctly, leave it as it is and say so.
7. **Install nothing on the system without the user's OK.** If Python or git is missing (step 1),
   propose installing it and wait for a yes. Never run `sudo` for the user: if a command needs a
   password, give it to them to run.
8. If a required step fails and the fix is not obvious, **stop and explain** what failed, with the
   exact error. Do not improvise workarounds, and do not write your own test scripts against
   `mcp_server.py` — step 7 covers testing.

## 1. Requirements: Python 3.10+ and git

### Check

```bash
for py in python3 python3.13 python3.12 python3.11 python3.10; do
  command -v "$py" >/dev/null && "$py" -c 'import sys; print(sys.version_info >= (3, 10), sys.executable)'
done
~/.local/bin/uv python find '>=3.10' 2>/dev/null
git --version
curl --version | head -1
```

*Windows (PowerShell):*

```powershell
foreach ($cmd in @('py -3', 'python', 'python3')) {
  try { Invoke-Expression "$cmd -c `"import sys; print(sys.version_info >= (3, 10), sys.executable)`"" } catch {}
}
try { uv python find '>=3.10' } catch {}
git --version
```

- **Python:** use the first interpreter that printed `True`, or the path printed by `uv python find`.
  Call it `<PY>` and use its full path from here on. `python3` alone is not enough on a Mac: the one
  that ships with macOS is 3.9, so check the others too before concluding Python is missing. On
  Windows, `python` can be a Microsoft Store shortcut that prints nothing or offers to open the Store:
  that does not count as Python.
- **git** and **curl:** a version line means they are there.

If everything is there, go to step 2.

### If something is missing: propose, then install

Tell the user, in one short message, **what is missing, why IHMT needs it, and what you propose to
install**, and ask for their OK. For example: *"IHMT needs Python 3.10 or newer, and this Mac only
has 3.9. Can I install Python 3.12 with uv? It goes in your user folder and needs no administrator
password."*

**Then stop and end your turn — do not install anything in the same turn you ask.** Wait for the
user's reply, even if you are running non-interactively or with every tool pre-approved: installing
software on their computer is their decision, not a tool permission. Only if they agree, install it
as below. If they say no, stop and give them these commands so they can do it themselves later.

**Python — with [uv](https://docs.astral.sh/uv/), no administrator rights needed:**

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh        # prints where it installed uv, usually ~/.local/bin
~/.local/bin/uv python install 3.12                     # use the uv path the installer printed
~/.local/bin/uv python find 3.12                        # prints the new interpreter: that is <PY>
```

*Windows (PowerShell):*

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
& "$env:USERPROFILE\.local\bin\uv.exe" python install 3.12     # use the path the installer printed
& "$env:USERPROFILE\.local\bin\uv.exe" python find 3.12        # that is <PY>
```

**git:**

- *macOS with Homebrew* (`command -v brew` finds it): `brew install git`.
- *macOS without Homebrew:* run `xcode-select --install`, then tell the user: **"A window from Apple
  has opened: click Install, wait until it finishes (a few minutes) and tell me."** When they
  confirm, check `git --version` again.
- *Linux:* it needs the administrator password, so give the user the command for their system to
  run themselves — `sudo apt install git` (Debian/Ubuntu) or `sudo dnf install git` (Fedora) — and
  wait for them.
- *Windows:* `winget install --id Git.Git -e`, then open a new terminal.

**curl** is present on macOS, Windows 10+ and nearly every Linux; if it is missing, ask the user to
install it with their system's package manager.

## 2. Look for an existing installation

IHMT may already be installed for another agent. Run this **read-only** check with `<PY>`. It looks
at the MCP configuration of every supported agent and prints each IHMT registration it finds. On
macOS and Linux, run the block as is (replace `<PY>`). On Windows, save the Python part (between the
`PY` markers) to a file in your temp folder, e.g. `$env:TEMP\ihmt_detect.py`, and run
`& <PY> $env:TEMP\ihmt_detect.py`.

```bash
<PY> - <<'PY'
import pathlib, re
home = pathlib.Path.home()
configs = [
    ".claude.json",                                                   # Claude Code
    ".codex/config.toml",                                             # Codex
    ".config/opencode/opencode.json", ".config/opencode/opencode.jsonc",
    "Library/Application Support/Code/User/mcp.json",                 # VS Code (macOS)
    ".config/Code/User/mcp.json", "AppData/Roaming/Code/User/mcp.json",
    ".copilot/mcp-config.json",                                       # Copilot
    "Library/Application Support/Claude/claude_desktop_config.json",  # Claude Desktop
    "AppData/Roaming/Claude/claude_desktop_config.json",
    ".cursor/mcp.json",                                               # Cursor
    ".codeium/windsurf/mcp_config.json",                              # Windsurf
    ".gemini/settings.json",                                          # Gemini CLI
    ".gemini/config/mcp_config.json",                                 # Antigravity
]
found = False
for rel in configs:
    path = home / rel
    if not path.is_file():
        continue
    text = path.read_text(errors="ignore")
    servers = {s.replace("\\\\", "\\") for s in re.findall(r"""["']([^"']*mcp_server\.py)["']""", text)}
    servers = {s for s in servers if (pathlib.Path(s).parent / "ihmt" / "api.py").is_file()}
    if not servers:
        continue
    homes = {h.replace("\\\\", "\\") for h in re.findall(r"""IHMT_HOME["']?\s*[:=]\s*["']([^"']+)["']""", text)}
    found = True
    repos = ", ".join(sorted(str(pathlib.Path(s).parent) for s in servers))
    print(f"{path}\n  REPO:      {repos}\n  IHMT_HOME: {', '.join(sorted(homes)) or '(not set: defaults to REPO)'}")
if not found:
    print("No existing IHMT installation found.")
PY
```

Decide:

- **It found an installation** (one `REPO` and one `IHMT_HOME`, possibly listed by several agents):
  that is the installation to reuse. `<REPO>` is that folder and `<HOME_DIR>` is that `IHMT_HOME`.
  Go to step 3, "Existing installation".
- **It found several different `REPO`s or `IHMT_HOME`s:** list them for the user and ask which one
  to use. Do not pick one yourself.
- **It found nothing,** but `~/IHMT-MEMORY/mcp_server.py` exists: reuse that folder as `<REPO>`. If
  `~/.ihmt/ihmt_memory/root.json` exists, that is `<HOME_DIR>`.
- **Nothing at all:** it is a new installation. Go to step 3, "New installation".

## 3. Get or update the code

### Existing installation

Check that `<REPO>/mcp_server.py` exists. If it does not (the folder was moved or deleted), tell the
user, and continue with "New installation", but **keep `<HOME_DIR>`** if
`<HOME_DIR>/ihmt_memory/root.json` still exists.

Otherwise, update it **only if it is safe**:

```bash
git -C <REPO> remote get-url origin     # must be https://github.com/gonzaroman/IHMT-MEMORY(.git)
git -C <REPO> status --porcelain        # must print nothing (no local changes)
```

- **Both conditions hold:** `git -C <REPO> pull --ff-only`, then reinstall the requirements (below).
- **Otherwise** (not a git clone, another origin, or local changes): **do not touch the code.**
  Tell the user it was not updated and why.

Then make sure the virtual environment works:

```bash
<REPO>/.venv/bin/python -c "import mcp; print('mcp SDK OK')"      # Windows: & <REPO>\.venv\Scripts\python.exe -c "..."
```

If that fails, (re)create it as in "New installation". Then go to step 4.

### New installation

Clone the code **straight into `~/IHMT-MEMORY`** — give `git clone` the target folder, do not clone
into the current directory:

```bash
git clone https://github.com/gonzaroman/IHMT-MEMORY.git ~/IHMT-MEMORY
```

`<REPO>` is its absolute path. Then:

```bash
cd <REPO>
<PY> -m venv .venv
.venv/bin/pip install -r requirements-mcp.txt
.venv/bin/python -c "import mcp; print('mcp SDK OK')"
```

`<PY>` is the Python 3.10+ from step 1 — not necessarily `python3`.

**Linux: if `-m venv` fails** with `ensurepip is not available` or `No module named venv` (common on
Debian and Ubuntu, where venv is a separate package), do not use `sudo`. Create the environment with
uv instead — install uv as in step 1 if needed, then:

```bash
rm -rf .venv
~/.local/bin/uv venv .venv --python <PY>
~/.local/bin/uv pip install --python .venv/bin/python -r requirements-mcp.txt
.venv/bin/python -c "import mcp; print('mcp SDK OK')"
```

(The alternative is for the user to run `sudo apt install python3-venv` themselves.)

*Windows (PowerShell):*

```powershell
cd <REPO>
& <PY> -m venv .venv
.\.venv\Scripts\pip install -r requirements-mcp.txt
.\.venv\Scripts\python.exe -c "import mcp; print('mcp SDK OK')"
```

From here on:

- `<PYTHON>` = `<REPO>/.venv/bin/python` (absolute); on Windows `<REPO>\.venv\Scripts\python.exe`
- `<SERVER>` = `<REPO>/mcp_server.py` (absolute)

**Writing Windows paths into configuration files:** in JSON, use forward slashes
(`C:/Users/alice/IHMT-MEMORY/mcp_server.py`) or doubled backslashes (`C:\\Users\\alice\\…`); a
single backslash breaks the JSON. In TOML (Codex), use single quotes (`'C:\Users\alice\…'`) or
forward slashes.

## 4. Where the memory lives (`IHMT_HOME`)

- **Existing installation:** `<HOME_DIR>` is the one found in step 2. Do not change it.
- **New installation:** use **`~/.ihmt`** (absolute: `/Users/alice/.ihmt` on macOS,
  `/home/alice/.ihmt` on Linux, `C:\Users\alice\.ihmt` on Windows), unless the user asked for
  another folder. It keeps the memory apart from the code, so updating or reinstalling IHMT
  never touches it. Create it with `mkdir -p`; the server creates `ihmt_memory/` inside on first use.

### Ask the user five things

These choices are **the user's, not yours**. Ask them **in one message, in the user's language**, before
step 5, and wait for the answer. For each one give the options, what each changes for them, which one
you recommend and why. Use plain words: they may not know what MCP or a configuration file is. Say
that they can answer "the recommended ones" to all five, and change any of them later by asking you.

Skip a question that does not apply or is already settled (an existing installation, instructions that
are already there), and say so. If nobody can answer (a non-interactive run), leave permissions and
the agent's own memory as they are, use the defaults for the rest, and list all five in the summary.

**1. Which memory should I use?** Only if your agent has a memory of its own that is on. Claude Code
does (*auto memory*, on by default); Codex has one that is off by default. Check yours.

| Option | What happens |
|---|---|
| **IHMT only** (recommended) | One place to search and to correct, for all their projects and agents. What the agent's own memory already holds is kept and can still be read; new things go to IHMT |
| **Both** | The agent's own notes load by themselves when a session starts, without a search. But other agents cannot see them, the same fact can end up in two places, and correcting one does not correct the other, so an old answer can come back |
| **The agent's own; IHMT only when asked** | Nothing changes in how they work today. IHMT stays nearly empty unless they say "save this in IHMT", so other agents will know little |

**2. May I use the memory without asking each time?**

| Option | What happens |
|---|---|
| **Yes, search and save** (recommended) | Memory works without interruptions. The agent can write notes without showing them first; they are text files the user can read, and a correction never deletes the old note. It covers only the three memory tools, not reading project files |
| **Search yes, ask before saving** | They approve every note. More control, more interruptions, and a note they do not approve is not saved |
| **Always ask** | Most control. Questions get interrupted too, and where nobody can answer the prompt the memory does not work |

**3. When should I save?**

| Option | What happens |
|---|---|
| **On my own** (recommended) | The agent saves decisions, preferences and corrections as they come up, and checks again before leaving a topic. They will find notes they did not ask for. It can still miss things |
| **Only when you ask** | Nothing is noted unless they say so. What they forget to ask for does not become a note |

**4. Should IHMT also keep a searchable copy of your conversations?** It is how something nobody saved
can still be found.

| Option | What happens |
|---|---|
| **Yes** (recommended; the default) | When a session starts, the text of earlier sessions in Claude Code, Codex and opencode is copied to the memory folder, **including the ones from before today**. It stays on this computer. Anything that looks like a key or password is hidden, but no filter is perfect |
| **No** | Less of their text on disk. What was not saved as a note cannot be found through IHMT |

**5. Shall I tell you when there is a new version?** Nothing is installed without asking, whatever they
choose here.

| Option | What happens |
|---|---|
| **Yes** (recommended; the default) | At most once a day, IHMT reads a small public file on its website to see which version is current. It sends nothing about them or their memory. If there is a new one, the agent mentions it, once a month at most, and asks whether to install it |
| **No** | IHMT never connects to the internet. They will not hear about improvements or fixes unless they look for them |

If they work with confidential material, say that "No" may suit them better in question 4.

Use the answers in steps 5 and 6. If they said **no to question 5**, run this before step 5 (Windows:
`& "<PYTHON>" "<REPO>\ihmt_launcher.py" …`):

```bash
"<PYTHON>" "<REPO>/ihmt_launcher.py" update --home "<HOME_DIR>" --off
```

## 5. Register the server with the agent you are

Use the section for **your** agent only. If your configuration already has an `ihmt-memory` entry with
exactly these values, leave it as it is.

The three values are always the same: run `<PYTHON>` with the argument `<SERVER>`, with the
environment variable `IHMT_HOME=<HOME_DIR>`. Name the server `ihmt-memory`.

If the user said **no to question 4**, add a second variable, `IHMT_CAPTURE=0`, next to `IHMT_HOME`. Do
it now and not later: the first start already copies the earlier sessions. Every agent that uses this
memory needs it, because any of them copies the sessions of all.

### Claude Code (tested)

```bash
claude mcp get ihmt-memory >/dev/null 2>&1 && claude mcp remove ihmt-memory -s user
claude mcp add ihmt-memory -s user -e IHMT_HOME="<HOME_DIR>" -- "<PYTHON>" "<SERVER>"
claude mcp list
```

- Only remove an existing entry if it points somewhere else.
- The server name **must come before `-e`**: `-e` accepts several values and would swallow the name.
- No to question 4: add `-e IHMT_CAPTURE=0` after the other `-e`.
- Expected in `claude mcp list`: `ihmt-memory: … - ✔ Connected`.
  `Not checked (folder not trusted…)` is not an error: the folder you are in has not been trusted in
  Claude Code yet. Run it again from a folder the user already works in.

**Permissions (question 2).** Claude Code asks before using these tools unless they are allowed. Back up
`~/.claude/settings.json` and **merge** the rules into `permissions.allow`, keeping everything else
(create the file if it does not exist):

```json
{
  "permissions": {
    "allow": [
      "mcp__ihmt-memory__search_memory",
      "mcp__ihmt-memory__save_memory",
      "mcp__ihmt-memory__mark_outdated"
    ]
  }
}
```

*Search yes, ask before saving:* only the first rule. *Always ask:* change nothing. Do not add the other
tools (`read_file`, `find_code`…): they read files, and that is not what the user agreed to. If you are
not allowed to edit this file, do not look for a way around it: give the user the rules and tell them to
add them with `/permissions`.

### Codex (tested)

The `codex` command may not be on the PATH. On macOS it ships inside the ChatGPT app at
`/Applications/ChatGPT.app/Contents/Resources/codex`; use that full path if needed.

```bash
codex mcp add ihmt-memory --env IHMT_HOME="<HOME_DIR>" -- "<PYTHON>" "<SERVER>"
```

Then, if the user said **yes to question 2** (tell them that in Codex this line covers all nine tools of
the server, including the ones that read project files), back up `~/.codex/config.toml` and add
`default_tools_approval_mode = "approve"` to the server's **main** table: directly under `[mcp_servers.ihmt-memory]`, **above** the
`[mcp_servers.ihmt-memory.env]` table. It must not end up inside the `env` table:

```toml
[mcp_servers.ihmt-memory]
command = "<PYTHON>"
args = ["<SERVER>"]
default_tools_approval_mode = "approve"

[mcp_servers.ihmt-memory.env]
IHMT_HOME = "<HOME_DIR>"
```

Without this line, Codex cancels every memory call in non-interactive runs
(`user cancelled MCP tool call`). Verify with `codex mcp get ihmt-memory`, which must show
`default_tools_approval_mode: approve`.

### opencode (tested)

The global config is `~/.config/opencode/opencode.json` or `~/.config/opencode/opencode.jsonc`
(JSON with comments). Back it up, then **merge** this entry into its `"mcp"` object, creating
`"mcp"` if needed and **keeping everything else in the file exactly as it was**, comments included:

```json
"ihmt-memory": {
  "type": "local",
  "command": ["<PYTHON>", "<SERVER>"],
  "environment": { "IHMT_HOME": "<HOME_DIR>" },
  "enabled": true
}
```

If neither file exists, create `~/.config/opencode/opencode.json` containing
`{"$schema": "https://opencode.ai/config.json", "mcp": { …the entry above… }}`.

`command` is a list, and the variable goes under `environment` (not `env`). No approval setting is
needed to use it without interruptions. If in question 2 they chose to be asked, merge
`"ihmt-memory_save_memory": "ask"` into the file's `"permission"` object (or `"ihmt-memory_*": "ask"`
to be asked always). Verify with `opencode mcp list`: `✓ ihmt-memory connected`.

### Other agents (from their official docs, not tested by us yet)

Back up the file, then merge an `ihmt-memory` entry into the root key shown, keeping the rest of the
file intact. The entry is the same in all of them except where noted:

```json
"ihmt-memory": {
  "command": "<PYTHON>",
  "args": ["<SERVER>"],
  "env": { "IHMT_HOME": "<HOME_DIR>" }
}
```

| Agent | Config file (macOS / Linux) | Root key | Entry differences | Check |
|---|---|---|---|---|
| **GitHub Copilot in VS Code** | user `mcp.json`: `~/Library/Application Support/Code/User/mcp.json` (Linux `~/.config/Code/User/mcp.json`), or the command *MCP: Open User Configuration* | `"servers"` | add `"type": "stdio"` | *MCP: List Servers* |
| **Claude Desktop** | `~/Library/Application Support/Claude/claude_desktop_config.json` (Windows `%APPDATA%\Claude\claude_desktop_config.json`) | `"mcpServers"` | — | quit and reopen the app completely; the server appears under *Connectors* |
| **Cursor** | `~/.cursor/mcp.json` | `"mcpServers"` | add `"type": "stdio"` | Output panel → *MCP Logs* |
| **Windsurf** | `~/.codeium/windsurf/mcp_config.json` | `"mcpServers"` | — | Cascade panel → MCPs icon |
| **Gemini CLI** | `~/.gemini/settings.json` | `"mcpServers"` | optional `"trust": true` to skip a confirmation on every call | `gemini mcp list` |
| **Antigravity** | `~/.gemini/config/mcp_config.json` (or *Open MCP Config* in its MCP manager, to confirm the path in your version) | `"mcpServers"` | — | its MCP manager (`/mcp`) |

VS Code can also add it from the terminal:
`code --add-mcp '{"name":"ihmt-memory","type":"stdio","command":"<PYTHON>","args":["<SERVER>"],"env":{"IHMT_HOME":"<HOME_DIR>"}}'`.

### Any other agent

If your agent is not listed, look up **your own client's official MCP documentation** to find where
and how it registers a local (stdio) server, and register it with the three values above. If you
cannot find reliable documentation, **stop** and give the user these three values so they can add it
by hand, instead of guessing a file or a format.

## 6. Add the usage instructions

The server alone does not make an agent use it well. Add the contents of
[`templates/memory-instructions.md`](templates/memory-instructions.md) (in `<REPO>`) to **your**
global instruction file:

| Agent | Where the instructions go |
|---|---|
| Claude Code | `~/.claude/CLAUDE.md` |
| Codex | `~/.codex/AGENTS.md` |
| opencode | `~/.config/opencode/AGENTS.md` |
| GitHub Copilot | `~/.copilot/copilot-instructions.md` (user-level; untested) |
| Gemini CLI | `~/.gemini/GEMINI.md` |
| Antigravity | its global rules — probably `~/.gemini/GEMINI.md`; otherwise its *Rules* settings (untested) |
| Claude Desktop, Cursor, Windsurf | set in the app's settings (Claude Desktop: a project's or your profile's instructions; Cursor: *User Rules*; Windsurf: *Global Rules*). You cannot edit these files: tell the user where to paste the template. |

- If the file exists, back it up and **append** the template, separated by a blank line. Never
  replace the file's content. Create the file if it does not exist.
- **Skip this step** if the file already mentions `search_memory` or IHMT: the user already has
  instructions, and a second copy would duplicate or contradict them.

### The text for each answer

The template carries the recommended answers. If the user chose something else, change it **in the copy
you add**, never in `<REPO>`:

- **Question 1, both:** replace the *One memory* paragraph with:

  ```markdown
  **Two memories:** your own built-in memory is for notes about working in this project; IHMT is for
  everything that matters in other projects or to other agents. Do not save the same fact in both. When
  I correct something, correct it wherever it is.
  ```

- **Question 1, the agent's own:** replace the *One memory* paragraph with the text below, and remove
  the *Save what lasts* and *Before we leave a topic* paragraphs:

  ```markdown
  **Which memory:** use your own built-in memory as usual. Save in IHMT only when I ask for it; search it
  when your own memory does not have the answer. If I correct something saved in IHMT, pass `replaces`
  with a few words describing the old memory.
  ```

- **Question 1 does not apply** (no memory of its own): keep the template as it is; it does no harm.
- **Question 3, only when asked:** replace "without waiting to be asked" with "only when I ask you to",
  and remove the *Before we leave a topic* paragraph.

## 7. Check that it works

The tools usually appear only in a **new** session (or after reloading the MCP servers, or after
restarting a desktop app). In the current session, do not assume you can call them. If you can call
`search_memory` now, try `search_memory("IHMT installation test")`: on a new memory it says that
nothing is stored yet, which is correct; on a reused memory it may find something.

Run the test suite as a last sanity check (about 30 seconds):

```bash
cd <REPO> && .venv/bin/python -m unittest discover 2>&1 | tail -3     # expect: OK
```

## 8. Tell the user

Finish with a short summary that includes:

1. **What you did:** whether you reused an existing installation or installed a new one. If you
   reused one, say explicitly whether you updated its code, and if not, why (for example: "not
   updated: it is not a git clone of the repository"); where the code is (`<REPO>`) and where the memory lives
   (`<HOME_DIR>`); the files you changed and their `.bak-ihmt` backups.
2. **What they chose** in the five questions of step 4, and that they can change any of it by asking you.
3. **The one thing they must do now:** start a new session, reload the MCP servers, or restart the
   app, so the memory tools load.
4. **How to try it:** say "remember that my favourite editor is …", then in a new session ask
   "what is my favourite editor?". If you reused an existing memory, suggest asking about something
   they told another agent before.
5. **Other agents:** "To use this memory from another agent, paste the same prompt there; it will
   reuse this installation and memory."
6. **Their memory is portable:** it is the folder `<HOME_DIR>`. To take it to another computer, copy
   that folder and install IHMT there with the same `IHMT_HOME`. To back it up, copy the folder.
7. **Where to learn more:** `<REPO>/GUIDE.md`.
