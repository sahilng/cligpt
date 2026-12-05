import os
from getpass import getpass

from openai import OpenAI, OpenAIError
from dotenv import dotenv_values
from yaspin import yaspin
from yaspin.spinners import Spinners
from terminal_input import read_message
from rich.console import Console
from rich.markdown import CodeBlock, Markdown
from rich.syntax import Syntax
from python_tool import PYTHON_TOOL, run_python
from shell_tool import SHELL_TOOL, run_shell

CYAN = "\033[36m"
MAGENTA = "\033[35m"
GRAY = "\033[90m"
RESET = "\033[0m"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
env_path = os.path.join(BASE_DIR, '.env')
env_values = dotenv_values(env_path)

OPENROUTER_BASE_URL = 'https://openrouter.ai/api/v1'
DEFAULT_MODEL = 'openai/gpt-6-luna'
OPENROUTER_API_KEY = (env_values.get('OPENROUTER_API_KEY') or '').strip()
MODEL = (env_values.get('MODEL') or '').strip() or DEFAULT_MODEL
STREAM = env_values.get('STREAM', '').lower().strip() == 'true'
WEBSEARCH = env_values.get('WEBSEARCH', '').lower().strip() == 'true'
PYTHON = (env_values.get('PYTHON') or '').lower().strip() == 'true'
SHELL_ENABLED = (env_values.get('SHELL') or '').lower().strip() == 'true'
MARKDOWN = env_values.get('MARKDOWN', 'true').lower().strip() == 'true'
REASONING_EFFORT = (env_values.get('REASONING_EFFORT') or '').lower().strip() or 'low'

TOOLS = [{"type": "openrouter:web_search"}] if WEBSEARCH else []
if PYTHON:
    TOOLS.append(PYTHON_TOOL)
if SHELL_ENABLED:
    TOOLS.append(SHELL_TOOL)
REASONING_OPTIONS = {"reasoning": {"effort": REASONING_EFFORT}}

INSTRUCTIONS = (
    "You are an assistant in cligpt, an interactive terminal CLI. "
    "Program settings are read from .env in the cligpt installation directory "
    "at startup; restart cligpt after changing them. "
    "When a request needs a disabled capability, explain the relevant setting "
    "so the user can enable it. Recommend settings only when relevant to the "
    "request, and do not claim to use disabled tools. "
    "Keep replies concise and readable at typical terminal widths. "
    "The terminal supports ANSI escape sequences for colors and text styles. "
    "When using ANSI styling, emit actual escape characters, not literal escaped "
    "strings such as \\x1b or \\033, and reset styling afterward. "
    "If the user asks to exit, advise them to use Ctrl-C. "
    + (
        "Markdown rendering is enabled via Rich: use Markdown for headings, lists, "
        "code blocks, and tables. Prefer Markdown for ordinary formatting; "
        "use ANSI colors when requested."
        if MARKDOWN else
        "Markdown rendering is disabled: output is printed directly to the terminal. "
        "Use plain text and optional ANSI styling instead of Markdown formatting."
    )
)
if PYTHON:
    INSTRUCTIONS += (
        ' You can use run_python to write and execute Python locally and install '
        'dependencies as needed. Use its output to check your work and correct '
        'errors. Each call runs a fresh process; save files for persistent data.'
        ' Do not use Python to execute shell commands or bypass shell approvals.'
    )
else:
    INSTRUCTIONS += (
        ' Local Python execution is disabled. To run Python scripts or install '
        'Python dependencies, the user can set PYTHON=true in .env and restart '
        'cligpt. This enables local Python execution without per-call confirmation.'
    )
if SHELL_ENABLED:
    INSTRUCTIONS += (
        ' Use run_shell for shell commands. Every call requires user approval. '
        'Respect declined commands and do not bypass approval with other tools.'
    )
else:
    INSTRUCTIONS += (
        ' Shell execution is disabled. To run shell commands, the user can set '
        'SHELL=true in .env and restart cligpt. Every shell command will require '
        'their approval.'
    )
if WEBSEARCH:
    INSTRUCTIONS += ' Web search is enabled; use it when current information is needed.'
else:
    INSTRUCTIONS += (
        ' Web search is disabled. To search the web, the user can set '
        'WEBSEARCH=true in .env and restart cligpt.'
    )

console = Console()


class ResponseError(Exception):
    """A response failed, ended early, or contained no text to display."""


def completed_text(response, allow_tool_calls=False):
    if response.status != 'completed':
        error = getattr(response, 'error', None)
        incomplete = getattr(response, 'incomplete_details', None)
        detail = getattr(error, 'message', None) or getattr(incomplete, 'reason', None)
        raise ResponseError(f'Response {response.status}' + (f': {detail}' if detail else '.'))
    if not response.output_text and not allow_tool_calls:
        raise ResponseError('The response completed without a text reply.')
    return response.output_text


class CopyableCodeBlock(CodeBlock):
    """Keep code lines intact so terminal selections copy usable source."""

    def __rich_console__(self, console, options):
        code = Syntax(
            str(self.text), self.lexer_name, theme=self.theme,
            background_color='default',
        ).highlight(str(self.text))
        code.justify = 'default'
        code.no_wrap = True
        code.overflow = 'ignore'
        code.end = ''
        yield code


class TerminalMarkdown(Markdown):
    elements = {**Markdown.elements, 'fence': CopyableCodeBlock,
                'code_block': CopyableCodeBlock}


def print_assistant_output(text):
    if MARKDOWN:
        # Let the terminal soft-wrap long code lines without adding newlines.
        console.print(TerminalMarkdown(text), crop=False)
    else:
        print(f"{CYAN}{text}{RESET}")

def request_response(client, model, messages):
    spinner = yaspin(Spinners.dots, color='cyan', text='')
    spinner.start()
    spinning = True
    plain_started = False

    def stop_spinner():
        nonlocal spinning
        if spinning:
            spinner.stop()
            spinning = False

    try:
        working_messages = list(messages)
        for _ in range(20):
            response = client.responses.create(
                model=model, instructions=INSTRUCTIONS, input=working_messages,
                stream=STREAM, tools=TOOLS, **REASONING_OPTIONS,
            )
            if STREAM:
                final_response = None
                with response:
                    for event in response:
                        if event.type == 'response.output_text.delta' and not MARKDOWN:
                            if not plain_started:
                                stop_spinner()
                                print(CYAN, end='')
                                plain_started = True
                            print(event.delta, end='', flush=True)
                        elif event.type == 'response.completed':
                            final_response = event.response
                        elif event.type in ('response.failed', 'response.incomplete'):
                            completed_text(event.response)
                        elif event.type == 'error':
                            raise ResponseError(event.message)
                if final_response is None:
                    raise ResponseError('The response stream ended before completion.')
                response = final_response
            calls = [item for item in getattr(response, 'output', [])
                     if item.type == 'function_call']
            final_output = completed_text(response, allow_tool_calls=bool(calls))
            if final_output:
                stop_spinner()
                if not plain_started:
                    print_assistant_output(final_output)
                elif calls:
                    print()
            if not calls:
                messages[:] = working_messages
                return final_output
            working_messages.extend(item.model_dump(exclude_none=True) for item in response.output)
            for call in calls:
                if PYTHON and call.name == 'run_python':
                    result = run_python(call.arguments, BASE_DIR)
                elif SHELL_ENABLED and call.name == 'run_shell':
                    stop_spinner()
                    if plain_started:
                        print(RESET)
                        plain_started = False
                    result = run_shell(call.arguments)
                else:
                    result = '{"error": "Unknown or disabled tool"}'
                working_messages.append({
                    'type': 'function_call_output', 'call_id': call.call_id,
                    'output': result,
                })
        raise ResponseError('Tool call limit reached (20 rounds).')
    finally:
        stop_spinner()
        if plain_started:
            print(RESET)


def main():
    try:
        api_key = OPENROUTER_API_KEY or getpass('OPENROUTER_API_KEY=')
        model = MODEL
        with OpenAI(api_key=api_key, base_url=OPENROUTER_BASE_URL) as client:
            print(f'{CYAN}{model} {MAGENTA}{REASONING_EFFORT}{RESET}')
            print(f'{GRAY}Enter twice to submit\n'
                  f'Ctrl-C to exit{RESET}')
            messages = []
            while True:
                print()
                user_input = read_message()
                user_message = {'role': 'user', 'content': user_input}
                turn_messages = messages + [user_message]
                try:
                    final_output = request_response(client, model, turn_messages)
                except (OpenAIError, ResponseError) as error:
                    print(f'Request failed: {error}')
                    continue
                messages = turn_messages + [{'role': 'assistant', 'content': final_output}]
    except (KeyboardInterrupt, EOFError):
        print(f'{RESET}\n')


if __name__ == '__main__':
    main()
