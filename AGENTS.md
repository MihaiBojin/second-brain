# Working on second-brain

This repository builds the `second-brain` command and the agent plugin. It is not a wiki and never holds anyone's notes.

| Path | What it is |
| --- | --- |
| `src/second_brain/check.py` | Rules that a program can prove. It only reads. |
| `src/second_brain/read.py` | Search and excerpts for `read`. It only reads, after a `git pull`. |
| `src/second_brain/cli.py` | The commands `init`, `read`, `check`, `save` and `update` |
| `src/second_brain/template/` | Files that `init` puts in a new wiki. `AGENTS.md` there is for agents inside a wiki. |
| `plugin/` | The skills, with one manifest each for Claude Code, Codex and Hermes |
| `tests/` | Run the commands on real Git repositories in temporary folders |

```bash
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

- Put a rule in `check.py` when a program can prove it. Put it in a skill when it needs judgment. Keep the wording of both the same.
- Keep the command free of Python packages. Agents on servers run it with only Git and Python.
- Keep `template/AGENTS.md` under 6,000 characters, because every agent session loads it.
- The version appears in `pyproject.toml`, three plugin manifests and the first line of each skill. A test compares them.
- A change to a skill needs a run with a cheap model on a test wiki, and `second-brain check` must pass on the result.
- Land changes through a pull request with a squash merge.
