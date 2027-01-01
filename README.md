# second-brain

A wiki of plain Markdown notes that you and your AI agents keep together.

You drop links, notes and chat logs into a folder. Claude Code, Codex or Hermes turns them into linked notes with sources. You read them in Obsidian or any editor. Everything is text in a Git repository that you own.

## Install

You need macOS or Linux, Git, and Python 3.14 or later. If your Python is older, install [uv](https://docs.astral.sh/uv/) instead, which downloads the right one. Git must know your name and email:

```bash
git config --global user.name "YOUR NAME"
git config --global user.email YOU@example.com
```

Then add the plugin to each agent you use. It contains everything the agent needs:

| Agent | Command |
| --- | --- |
| Claude Code | `claude plugin marketplace add MihaiBojin/second-brain && claude plugin install second-brain@second-brain-marketplace` |
| Codex | `codex plugin marketplace add MihaiBojin/second-brain && codex plugin add second-brain@second-brain-marketplace` |
| Hermes | `hermes plugins install MihaiBojin/second-brain/plugin --enable` |

## Create a wiki

```bash
uvx --from git+https://github.com/MihaiBojin/second-brain second-brain init my-wiki
```

Without uv, run it from a copy of this repository:

```bash
git clone https://github.com/MihaiBojin/second-brain
second-brain/plugin/bin/second-brain init my-wiki
```

This creates a folder with `Inbox/`, `Sources/` and `Wiki/`, the instructions for agents in `AGENTS.md`, and settings for Obsidian. The folder can also be a clone of an empty repository.

Create an empty private repository, then share the wiki through it:

```bash
cd my-wiki
git remote add origin git@github.com:YOU/my-wiki.git
git push -u origin main
```

Give each agent its own clone, so that agents never edit the same files at once:

```bash
git clone git@github.com:YOU/my-wiki.git ~/wikis/claude
```

If you set your name and email per folder instead of globally, set them in each clone too: `init` and `save` stop without them. Then tell each agent where its clone is, in the instructions it reads everywhere, such as `~/.claude/CLAUDE.md` or `~/.codex/AGENTS.md`:

```text
My second brain is the wiki in ~/wikis/claude.
```

## Use it

Put anything in `Inbox/`: one link, a file with twenty links and your comments, an article you pasted, or a chat log. Then ask an agent:

- "Process my inbox."
- "Add https://example.com/post to my second brain."
- "Add this video: https://youtu.be/ID."
- "What does my second brain say about retries?"

To only save links for later, without waiting, use the `inbox` skill with your links and comments: `/second-brain:inbox` in Claude Code and Hermes, `$second-brain:inbox` in Codex. Hermes does not offer plugin skills in Telegram and other chats. For `/inbox` there, save this as `~/.hermes/skill-bundles/inbox.yaml`:

```yaml
name: inbox
description: Save links or a thought in the second brain's inbox
skills: ["second-brain:inbox"]
```

The agent keeps the full text of each source in `Sources/`, with a summary that always has the same parts: what it is, the key points, what to learn from it, and its limits. Each note is in a folder for its category, such as `Sources/Recipes/`, and has a few tags that connect it to notes in other folders. An agent creates a new category when none fits, and tells you.

For a video, the full text is its description and a transcript of the speech. Your own computer makes the transcript with [Whisper](https://github.com/SYSTRAN/faster-whisper), so the audio goes nowhere else.

For slides and pictures, the full text is the text that [RapidOCR](https://github.com/RapidAI/RapidOCR) reads on your own computer, with each picture above it. A tool, a book or another link without a text to save becomes a named line in the note that lists it, or a short note of its own.

The agent adds a page to `Wiki/` only for a comparison, a thesis, or facts that change over time.

Chat logs need a [fixed format](plugin/skills/ingest-chat/SKILL.md#log-format), so that a program can export them and nobody can fake a message.

## Commands

Agents run these commands from the plugin. To use them yourself, install them too:

```bash
uv tool install git+https://github.com/MihaiBojin/second-brain
```

| Command | What it does |
| --- | --- |
| `second-brain init FOLDER` | Creates a blank wiki in a new folder |
| `second-brain read WORDS` | Prints the pages and source passages that match, for an agent to answer from |
| `second-brain outline` | Lists the categories and tags in use |
| `second-brain video LINK` | Prints the description and a transcript of a video from YouTube, Instagram and many other sites |
| `second-brain pictures NOTE LINKS` | Adds pictures, slides, a scanned PDF or the slides of a LinkedIn post to a source, with the text in them |
| `second-brain check` | Lists mistakes that a program can prove, and changes nothing |
| `second-brain save` | Checks, commits, pulls and pushes, at most once a minute |
| `second-brain save --final` | Waits until it can save, for the end of a session |
| `second-brain update` | Brings `AGENTS.md` to the installed version and keeps your edits |

`check` prints one line for each mistake:

```console
$ second-brain check
Wiki/Hypertext.md: broken link to ../Sources/Memex.md
Wiki/Hypertext.md: sources lists existing notes as "[[Sources/Name]]", in quotes: [[Sources/Memex]]
Wiki/Hypertext.md: a thesis page needs at least 2 sources; else keep only the source
3 to fix.
```

It also finds changed source text, links lost from the inbox, the same link added twice, facts without dates, and API keys.

`save` never pushes a wiki that fails `check`. When two clones changed one wiki page, `save` combines their `sources` lists and keeps the newest `updated` date. If they changed the same lines elsewhere, `save` puts your version on a branch named `conflict-...` and tells you.

Codex keeps `.git` read-only, so it asks you before each save, and `read` cannot get new changes. To avoid both, install the command as above and add this line to `~/.codex/rules/default.rules`. It lets these two commands run outside the Codex sandbox:

```python
prefix_rule(pattern=["second-brain", ["save", "read"]], decision="allow")
```

Each save adds an entry to `log.md`: when, who, and which notes were added, changed or removed. It also lists the words of each `read` since the last save. Two clones that save at once both keep their entries.

`video` needs [uv](https://docs.astral.sh/uv/). The first run downloads a model of 1.5 GB. It then uses about 3 GB of memory and, on an Apple M1 Max, takes about a minute for 5 minutes of video.

`pictures` needs uv too. It downloads about 90 MB the first time and takes about 5 seconds for each picture.

`read` finds other forms of a word, so `retry` also finds "retries". It gets new changes from the remote first and still works offline.

## Limits

- `video` transcribes speech. It does not read text on the screen, and it cannot open a video that needs a login.
- `pictures` can misread small or decorated text, and it does not describe charts.
- `read` matches words, not meaning. An agent has to try other words when a note uses different ones.
- `check` recognizes private keys and the key formats of eight common services. It does not recognize ordinary passwords.
- It cannot tell whether a summary is right. Every page links to its sources so that you can look.
- To remove a source, delete it and run `second-brain save --allow-removals`.

## Update

`AGENTS.md` in your wiki lists the command that updates the plugin in each agent. Then ask an agent to run `second-brain update` in the wiki. It brings `AGENTS.md` to the same version.

If you installed the command too, run `uv tool upgrade second-brain`.

## Contributing

Open an issue or a pull request. [AGENTS.md](AGENTS.md) explains the code and the tests.

## License

[Apache-2.0](LICENSE), Mihai Bojin
