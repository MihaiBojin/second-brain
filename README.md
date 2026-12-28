# second-brain

A wiki of plain Markdown notes that you and your AI agents keep together.

You drop links, notes and chat logs into a folder. Claude Code, Codex or Hermes turns them into linked notes with sources. You read them in Obsidian or any editor. Everything is text in a Git repository that you own.

## Install

You need Git, [uv](https://docs.astral.sh/uv/) and macOS or Linux. uv downloads Python 3.14 or later if you don't have it. Git must know your name and email:

```bash
git config --global user.name "YOUR NAME"
git config --global user.email YOU@example.com
```

Then install the command:

```bash
uv tool install git+https://github.com/MihaiBojin/second-brain
```

Then add the plugin to each agent you use:

| Agent | Command |
| --- | --- |
| Claude Code | `claude plugin marketplace add MihaiBojin/second-brain && claude plugin install second-brain@second-brain-marketplace` |
| Codex | `codex plugin marketplace add MihaiBojin/second-brain && codex plugin add second-brain@second-brain-marketplace` |
| Hermes | `hermes plugins install MihaiBojin/second-brain/plugin --enable` |

Codex keeps `.git` read-only, so it asks you before each save, and `read` cannot get new changes. To avoid both, add this line to `~/.codex/rules/default.rules`. It lets these two commands run outside the Codex sandbox:

```python
prefix_rule(pattern=["second-brain", ["save", "read"]], decision="allow")
```

## Create a wiki

```bash
second-brain init my-wiki
```

This creates a folder with `Inbox/`, `Sources/` and `Wiki/`, the instructions for agents in `AGENTS.md`, and settings for Obsidian. The folder can also be a clone of an empty repository.

Create an empty private repository, then share the wiki through it:

```bash
cd my-wiki
git remote add origin git@github.com:YOU/my-wiki.git
second-brain save
```

Give each agent its own clone, so that agents never edit the same files at once. If you set your name and email per folder instead of globally, set them in each clone too: `init` and `save` stop without them. Then tell each agent where its clone is, in the instructions it reads everywhere, such as `~/.claude/CLAUDE.md` or `~/.codex/AGENTS.md`:

```text
My second brain is the wiki in ~/wikis/claude.
```

## Use it

Put anything in `Inbox/`: one link, a file with twenty links and your comments, an article you pasted, or a chat log. Then ask an agent:

- "Process my inbox."
- "Add https://example.com/post to my second brain."
- "What does my second brain say about retries?"

The agent keeps the full text of each source and a short summary in `Sources/`. It adds a page to `Wiki/` only for a comparison, a thesis, or facts that change over time.

Chat logs need a [fixed format](plugin/skills/ingest-chat/SKILL.md#log-format), so that a program can export them and nobody can fake a message.

## Commands

| Command | What it does |
| --- | --- |
| `second-brain init FOLDER` | Creates a blank wiki in a new folder |
| `second-brain read WORDS` | Prints the pages and source passages that match, for an agent to answer from |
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

`read` finds other forms of a word, so `retry` also finds "retries". It gets new changes from the remote first and still works offline.

## Limits

- `read` matches words, not meaning. An agent has to try other words when a note uses different ones.
- `check` recognizes private keys and the key formats of eight common services. It does not recognize ordinary passwords.
- It cannot tell whether a summary is right. Every page links to its sources so that you can look.
- To remove a source, delete it and run `second-brain save --allow-removals`.

## Update

```bash
uv tool upgrade second-brain
second-brain -C my-wiki update
```

`AGENTS.md` in your wiki lists the command that updates the plugin in each agent.

## Contributing

Open an issue or a pull request. [AGENTS.md](AGENTS.md) explains the code and the tests.

## License

[Apache-2.0](LICENSE), Mihai Bojin
