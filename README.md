# claudestat

Proprioception for Claude Code. See your own token usage, cost, and context consumption in real time from inside a session.

## Why

Claude Code sessions run blind: the model can't see what it just cost, how much of the 1M context window is already used, or which recent tool call was expensive. `claudestat` reads the session `.jsonl` files Claude Code already writes to disk and surfaces the numbers.

## Install

```bash
uv tool install git+https://github.com/DG-Elom/claudestat
```

or

```bash
pipx install git+https://github.com/DG-Elom/claudestat
```

## Usage

From inside a Claude Code session (via Bash):

```bash
$ claudestat
┌ Session c52aa97c — /Users/elda/Documents/Claude-workspace ┐
│  Context   47.0k / 1M tokens  (4.7%)                       │
│  Cost      $2.18 · 2h 14min                                │
│  Tokens    in 113 · out 250 · cache-read 3000 · cache-new 1000
├────────────────────────────────────────────────────────────┤
│  Recent actions (most recent first)                        │
│  10:00:15  Bash                    $0.003   1.5k ctx       │
│  10:00:10  Read                    $0.002   1.3k ctx       │
│  10:00:05  (text)                  $0.023  1.3k ctx        │
└────────────────────────────────────────────────────────────┘
```

Other commands:

```bash
claudestat --json          # machine-readable output
claudestat --top 20        # show top N actions
claudestat --session <uuid>  # explicit session id
claudestat --cwd /path/to/project  # stats for another project
```

## How it works

Claude Code writes one `.jsonl` file per session under `~/.claude/projects/<cwd-slug>/<uuid>.jsonl`. Each assistant turn includes a `usage` object with `input_tokens`, `output_tokens`, `cache_creation_input_tokens`, and `cache_read_input_tokens`. `claudestat` parses the most recently modified file for the current project and aggregates.

Pricing is the public Anthropic rate card (Opus, Sonnet, Haiku families). `claudestat` does not call the Anthropic API and does not need any credentials.

## Scope (v0.1)

- Current-session tokens and cost
- Per-action breakdown with cost per call
- Current context window consumption (% of 1M)

Not yet:

- 5h / weekly quota tracking (requires Claude Code internals)
- Statusline integration
- Historical multi-session trends

## License

MIT
