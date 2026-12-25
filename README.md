# claudestat

Proprioception for Claude Code. See the context, tokens and cost of a session, from inside that session.

![claudestat: context, cost, where the money goes, subagents and the latest actions](docs/session.svg)

## Why

Claude Code sessions run blind: the model can't see what it just cost, how much of the context window is already used, or which recent tool call was expensive. `claudestat` reads the session files Claude Code already writes to disk and shows the numbers.

## Install

```bash
uv tool install git+https://github.com/DG-Elom/claudestat
```

or

```bash
pipx install git+https://github.com/DG-Elom/claudestat
```

## Usage

From inside a Claude Code session (via Bash), in the project or any of its subfolders:

```bash
claudestat                         # the current session
claudestat --top 20                # show the 20 latest actions
claudestat --json                  # machine-readable output
claudestat --session 7c41d9e2      # another session, by id or by its first characters
claudestat --cwd /path/to/project  # the latest session of another project
```

`claudestat scan` goes through every session of every project and lists the files that are read again and again:

![claudestat scan: files read more than once, most expensive first](docs/scan.svg)

## How it works

Claude Code writes one `.jsonl` file per session under `~/.claude/projects/<project>/<session-id>.jsonl` (`CLAUDE_CONFIG_DIR` is honoured), and one per subagent under `<session-id>/subagents/`. `claudestat` parses them. It makes no network call and needs no credentials.

- **One response, one count.** Claude Code writes a line per content block and repeats the usage of the whole response on each of them. `claudestat` groups these lines by message id. A forked session starts with a copy of the original: `scan` counts the shared part once.
- **Subagents** are priced from their own transcripts, at the rates of their own model. They are part of the cost and token totals, not of the context gauge.
- **Repeated reads** are priced as one more cache write of the file. What the extra text costs afterwards, each time the conversation is read back from the cache, is not counted: the figure is a lower bound.

### Prices

The amounts are estimates at the public [API list prices](https://platform.claude.com/docs/en/about-claude/pricing), read on 2026-12-25: 5-minute and 1-hour cache writes, cache reads, fast mode, US-only inference, long Haiku 5.5 prompts and web searches included. With a Claude subscription you do not pay these amounts; they still tell you what is expensive.

A model that is missing from [`claudestat/pricing.py`](claudestat/pricing.py) is priced like the latest of its family, and the panel says so.

## Limits

- The format of the session files is internal to Claude Code and can change with any release.
- 5-hour and weekly quotas are not in these files, so they are not shown.
- Prices of Amazon Bedrock and Google Cloud are not known to `claudestat`.

## Development

```bash
uv run pytest
```

## License

MIT
