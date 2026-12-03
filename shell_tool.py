"""Opt-in shell execution with approval required for every call."""

import json
import os

from python_tool import run_command


SHELL_TOOL = {
    'type': 'function',
    'name': 'run_shell',
    'description': (
        'Run a command using /bin/sh in the CLI working directory. The user must '
        'approve each command before it runs. Respect declines; do not retry a '
        'declined command through another tool. Each call uses a fresh shell.'
    ),
    'strict': True,
    'parameters': {
        'type': 'object',
        'properties': {
            'command': {'type': 'string', 'description': 'The complete shell command to approve and run.'},
        },
        'required': ['command'],
        'additionalProperties': False,
    },
}


def run_shell(arguments):
    try:
        args = json.loads(arguments)
        if (not isinstance(args, dict) or set(args) != {'command'}
                or not isinstance(args['command'], str) or not args['command'].strip()
                or '\0' in args['command']):
            raise ValueError('Expected a nonempty command string without null bytes.')
        command = args['command']
        # Escape terminal controls so a command cannot hide or rewrite its preview.
        print('\nShell: /bin/sh')
        print('Directory: ' + json.dumps(os.getcwd()))
        print('Command: ' + json.dumps(command))
        try:
            approved = input('Run this command? [y/N] ').strip().lower() in ('y', 'yes')
        except EOFError:
            approved = False
        if not approved:
            return json.dumps({'approved': False, 'output': 'User declined shell execution. Do not bypass this decision.'})
        return json.dumps({'approved': True, **run_command(['/bin/sh', '-c', command], 120)})
    except (OSError, ValueError, TypeError) as error:
        return json.dumps({'error': str(error)})
