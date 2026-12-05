# cligpt (aka `?`)

*A minimal yet capable harness for using AI models through OpenRouter in the terminal*

## Usage

1. On macOS or Linux, install Python 3 with `pip` and `venv` support, then open a terminal in this repository.
2. Copy the example configuration with `cp .env.example .env`. Edit `.env` to set your `OPENROUTER_API_KEY` from [OpenRouter](https://openrouter.ai/settings/keys), model, reasoning effort, streaming, and web-search preferences.
3. Run `./run.sh` to launch cligpt. It creates a virtual environment if needed and installs dependencies automatically.
4. To add the optional `?` shortcut, exit cligpt with `Ctrl-C`, then run `source shortcut.sh` from the repository in Bash or Zsh. This adds the alias to your shell configuration and activates it in the current shell.
5. Use `?` in your terminal to launch cligpt from anywhere.

Set `MODEL` in `.env` to an OpenRouter model ID (including its provider prefix).
When missing or blank, it defaults to `openai/gpt-6-luna`, a low-cost default for
chat, coding, and tool use. See [model details and current pricing](https://openrouter.ai/openai/gpt-6-luna).
The CLI uses OpenRouter's Responses API through the OpenAI Python SDK; it requires
an OpenRouter key, and `OPENAI_API_KEY` is no longer used.

Set `WEBSEARCH=true` to enable OpenRouter's `openrouter:web_search` server tool.
Searches may incur additional charges; see [OpenRouter's web-search documentation](https://openrouter.ai/docs/guides/features/server-tools/web-search).

Set `MARKDOWN=false` to disable terminal markdown rendering. When `STREAM=true` and markdown rendering is enabled, responses render after completion so lists, code blocks, and tables format correctly.

Code blocks render without extra padding and preserve their original line breaks and indentation for copying into a shell. Long code lines wrap visually in the terminal without inserting extra newlines.

Set `REASONING_EFFORT` to a value supported by your model, such as `low`, `medium`, or `high`. If it is missing or blank, the app uses `low`.

The assistant receives program context and the enabled tool settings so it can
recommend relevant `.env` changes when a request needs Python, shell execution,
or web search. Restart cligpt after changing these settings.

Set `PYTHON=true` in `.env` to let cligpt write and run Python scripts and install
dependencies as needed. It is disabled by default. Restart cligpt after changing
the setting. Your model must support function calling.

Python runs locally with your user account's file and network access; enabling
this setting allows generated code to execute without further confirmation.
Dependencies are installed in `.cligpt-python/venv`, separate from the CLI's own
environment, and generated scripts are saved in `.cligpt-python/` (gitignored).
Scripts run in the directory where you launched cligpt. Files and dependencies
persist between calls and sessions; Python variables do not. Execution is limited
to 120 seconds per script, installation to 300 seconds, and returned output to
20,000 bytes per command. Errors are returned to the model so it can retry.

Set `SHELL=true` in `.env` and restart cligpt to enable shell commands (disabled
by default). Every command displays its working directory and complete command
before asking `Run this command? [y/N]`. Only `y` or `yes` approves that specific
call; Enter, any other answer, or end-of-input declines it. Approval is never
remembered, including for repeated commands. Command previews escape control
characters and newlines so the exact command remains visible.

Approved commands run with `/bin/sh` in the directory where you launched cligpt,
with your account's permissions. Each call starts a fresh shell, has no interactive
input, and has a 120-second timeout and 20,000-byte output limit. Use commands such
as `cd path && command` when another directory is needed. Shell approval applies
to the shell tool; the Python tool still executes arbitrary Python without a
confirmation, so enable it only if you want that access.

Tool output is sent to the model as conversation context. Declined shell commands
do not run. Files changed by completed tool calls remain changed even if a later
API request in the same turn fails.

If the API key is missing, the CLI asks for it without echoing it or adding it to line-editing history. Request failures return you to the prompt; failed or incomplete turns are excluded from conversation context.

### Key bindings

| Key | Action |
|-----|--------|
| `Enter` | Accept the current line and continue on the next line |
| `Enter` twice | Submit, keeping the newline from the first press |
| `\` then `Enter` | Insert a newline and remove the backslash; the next `Enter` also inserts a newline (use for blank lines) |
| Paste | Insert text, preserving newlines; press `Enter` twice afterward to submit |
| `Ctrl-C` | Exit |

Input uses Python's native line editor (`readline`), with normal terminal scrollback. Edit the current line with the usual shell shortcuts and use up/down for history. Once you press Enter, that line becomes terminal output; an empty continuation line submits the message. Ctrl-C exits and leaves the conversation visible.

On terminals with readline bracketed-paste support, paste normally, review the text, then press Enter twice to send. Esc/Alt+Enter immediate submission is no longer a custom binding; modified keys follow your native line editor's configuration.

GNU readline may turn CRLF line endings in pasted Windows text into extra blank lines. Paste text with LF line endings to preserve its exact spacing. Without bracketed-paste support, pasted blank lines can submit a message early.

### Tests

After installing dependencies, run `venv/bin/python -m unittest discover -s tests -v`.
The suite uses mocked API responses and does not require an API key. Terminal
bracketed-paste tests require GNU readline and are skipped when it is unavailable.

![cligpt screenshot](screenshot.png)
