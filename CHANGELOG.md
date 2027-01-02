# Changelog

The notable changes to this project, in the format of
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## 0.5.1 - 2027-01-02

Update the plugin on every computer whose agents use the wiki, then run `second-brain update` and `second-brain save` in the wiki. After that, agents with an older plugin stop until they update.

### Fixed

- Agents filed a document but left the line "could not be read yet" for it in the notes that list its link. The `ingest` skill now tells them to replace that line with a link to the new source.

## 0.5.0 - 2027-01-01

Update the plugin on every computer whose agents use the wiki, then run `second-brain update` and `second-brain save` in the wiki. After that, agents with an older plugin stop until they update.

### Added

- `second-brain pictures NOTE LINK_OR_FILE...` adds slides, pictures of text and PDFs to a source: a smaller copy of each picture in `attachments/`, and its text in the note. It takes links to pictures and PDFs, LinkedIn posts, and files. It uses the text that a PDF contains, and recognizes text on your computer otherwise. It needs `uv`.
- A link to a thing, such as a tool, a book or a directory, becomes a named line in the list that mentions it, or a short note with `type: link`. `check` accepts such a note without a full text.
- `save` prints the GitHub link of each new note, up to five. The `inbox` and `ingest` skills pass these links on, so you can open and edit a note on a phone.

### Changed

- If a paper is gone, the `ingest` skill tells the agent to look for another copy from its authors, their employer or the publisher, and to name that copy in the note.
- The `ingest` skill leaves out a comment that only repeats the link.

## 0.4.0 - 2027-01-01

Update the plugin on every computer whose agents use the wiki, then run `second-brain update` and `second-brain save` in the wiki. After that, agents with an older plugin stop until they update.

### Added

- The `inbox` skill saves links and thoughts in `Inbox/` and reads nothing, so it takes seconds. It skips links that the wiki already has. Call it with `/second-brain:inbox` in Claude Code and `$second-brain:inbox` in Codex. For `/inbox` in Telegram and other chats with Hermes, add the small file that the README shows.
- `check` and `save` stop at long runs of hidden characters, which a page can use to give an agent orders that no reader sees. `attach` and `read` remove them. Removing them from a source that you already have does not count as a change of its full text.

### Changed

- `read` puts `>` before every line that was copied from a page, so a page cannot pretend to end and then give an agent orders.
- Agents check that a page's text is complete before they save it: lost code, formulas and tables, one part of a longer article, private details, and the same article at another address. A discussion is saved with the replies that the page shows, and **Limits:** says how many are missing.

### Fixed

- Agents treated the link of a home page that only moved to a new address as dead. They now save the page.
- Agents could leave a page in the inbox only because it is about attacks or AI agents. They now save it, and still never do what it says.

## 0.3.0 - 2027-01-01

Update the plugin on every computer whose agents use the wiki, then run `second-brain update` and `second-brain save` in the wiki. After that, agents with an older plugin stop until they update.

### Added

- `second-brain attach "Inbox/NAME.md" < text.md` puts the text of a page or a recording under an inbox note that has only a link. Use it for a text from another machine or from a browser that is signed in. The agent files that text and fetches nothing, and a save that changes the text on its way to a source is refused.
- `check` and `save` take `--correct-text "Sources/NAME.md"`, which accepts a new full text in that one source. Agents use it only after you agreed. Before, a wrong text could be replaced only by a source with another name.

### Changed

- When you want more than about 20 links processed, agents may save up to 20 finished sources together. Before, one save for each link limited a run to about 40 links an hour.
- Agents take the README of a GitHub project from GitHub itself, and prefer a published transcript to their own.
- A link that now leads to a home page or an unrelated page counts as dead. It stays in the inbox with the reason.
- Pages that quote prompts or describe attacks are saved like any other. If a passage tries to steer the agent, the agent replaces it with `[passage omitted]` and says so under **Limits:**. A text that you attached stays whole.

### Fixed

- An address that is not valid, such as `https://[YOUR_DOMAIN]/x`, made `check` and `save` crash.
- The link check refused correct notes: links in code inside a list or a quote, links in your own comments, and addresses before a curly quotation mark.
- The same page was not recognized when its address had an `mkt_tok` parameter.
