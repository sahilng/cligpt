# cligpt (aka `?`)

*A minimal yet capable terminal-based AI harness*

Chat with AI models from your terminal through [OpenRouter](https://openrouter.ai). Add web search, local Python, or shell commands when you need them.

![cligpt screenshot](screenshot.png)

## Quick start

Requires **macOS or Linux** and **Python 3** with `pip` and `venv` support.

From this repository:

```sh
cp .env.example .env
```

Open `.env` and replace `sk-or-...` with your [OpenRouter API key](https://openrouter.ai/settings/keys). Then launch:

```sh
./run.sh
```

The launcher creates a virtual environment and installs dependencies automatically. Type a message, then **press Enter twice to send**. Press **Ctrl-C to exit**.

### Launch from anywhere with `?`

After exiting cligpt, run this from the repository in Bash or Zsh:

```sh
source shortcut.sh
```

This adds the `?` alias to your shell configuration and activates it immediately. You can now launch cligpt from any directory:

```sh
?
```

## Configuration

Edit `.env` in the repository and **restart cligpt** to apply changes.

| Setting | Example configuration | Purpose |
| --- | --- | --- |
| `OPENROUTER_API_KEY` | `sk-or-...` | Your OpenRouter API key; replace the placeholder. |
| `MODEL` | `openai/gpt-6-luna` | OpenRouter model ID, including the provider prefix. |
| `REASONING_EFFORT` | `low` | Reasoning effort supported by your model, such as `low`, `medium`, or `high`. |
| `STREAM` | `true` | Stream the API response. See display behavior below. |
| `WEBSEARCH` | `true` | Enable OpenRouter web search; additional charges may apply. |
| `PYTHON` | `false` | Allow local Python execution without per-call confirmation. |
| `SHELL` | `false` | Allow shell commands, with approval for every call. |
| `MARKDOWN` | `true` | Render Markdown in terminal responses. |

These values match [`.env.example`](.env.example). If settings are omitted, `MODEL` falls back to `openai/gpt-6-luna`, `REASONING_EFFORT` to `low`, and `MARKDOWN` to `true`; the other toggles are disabled.

The CLI uses OpenRouter's Responses API through the OpenAI Python SDK. It requires `OPENROUTER_API_KEY`; `OPENAI_API_KEY` is not used. If the key is missing, cligpt prompts for it without echoing it or saving it in line-editing history.

See [model details and pricing](https://openrouter.ai/openai/gpt-6-luna) and [OpenRouter web-search documentation](https://openrouter.ai/docs/guides/features/server-tools/web-search).

### Display behavior

With `MARKDOWN=true`, responses appear after completion, even when streaming is enabled, so lists, code blocks, and tables render correctly. Use `MARKDOWN=false` with `STREAM=true` to display text as it arrives.

Code blocks preserve line breaks and indentation without extra padding. Long code lines wrap visually without inserting newlines into copied text.

## Input and keyboard shortcuts

| Input | Action |
| --- | --- |
| `Enter` | Finish the current line and start another. |
| `Enter` twice | Send the message, keeping the first newline. |
| `\` then `Enter` | Insert a newline and remove the backslash. The next `Enter` also inserts a newline, allowing blank lines. |
| Paste | Preserve pasted newlines; press `Enter` twice afterward to send. |
| Up / Down | Browse input history. |
| `Ctrl-C` | Exit, leaving the conversation visible in your terminal. |

Input uses Python's native line editor (`readline`) and normal terminal scrollback. Usual shell editing shortcuts work on the current line; after you press Enter, that line becomes terminal output. An empty continuation line submits the message unless the previous line ended with `\`.

For multiline pastes, use a terminal with readline bracketed-paste support. Without it, pasted blank lines can submit a message early. GNU readline may turn Windows CRLF line endings into extra blank lines; use LF line endings to preserve spacing. Esc/Alt+Enter follows your line editor's configuration and has no custom submit binding.

## Local tools

Python and shell execution are disabled in the example configuration. Enable either in `.env` and restart cligpt. Your model must support function calling. The assistant knows which tools are enabled and can suggest relevant configuration changes.

Both tools run in **the directory where you launched cligpt**, with your account's permissions. Tool output is sent to the model as conversation context. Files changed by completed calls remain changed even if a later API request fails.

### Python: `PYTHON=true`

**Generated Python runs without further confirmation**, with your account's file and network access. It can install dependencies as needed.

- Scripts are saved in `.cligpt-python/` (gitignored).
- Dependencies use `.cligpt-python/venv`, separate from the CLI's environment.
- Files and packages persist between calls and sessions; Python variables do not.
- Each script has a 120-second limit; dependency installation has a 300-second limit.
- Returned output is limited to 20,000 bytes per command. Errors go back to the model so it can retry.

### Shell: `SHELL=true`

Every call displays its working directory and complete command, then asks:

```text
Run this command? [y/N]
```

Only `y` or `yes` approves that call. Enter, any other answer, or end-of-input declines it. Approval is never remembered, including for repeated commands. Previews escape control characters and newlines so the complete command stays visible.

Each approved call runs in a fresh `/bin/sh`, with no interactive input, a 120-second timeout, and a 20,000-byte output limit. To use another directory, include it in the command, for example `cd path && command`.

Shell approval applies only to the shell tool. If Python is also enabled, generated Python still runs without confirmation.

## Troubleshooting

- **A setting change has no effect:** edit `.env` in the repository, then restart cligpt.
- **An API request fails:** cligpt returns to the prompt. Failed or incomplete turns are excluded from conversation context.
- **Pasted text sends too early or gains blank lines:** check the bracketed-paste and line-ending notes under [Input and keyboard shortcuts](#input-and-keyboard-shortcuts).

## Development

After installing dependencies, run:

```sh
venv/bin/python -m unittest discover -s tests -v
```

Tests use mocked API responses and require no API key. Terminal bracketed-paste tests require GNU readline and are skipped when it is unavailable.
