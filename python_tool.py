"""Opt-in local Python execution for model function calls."""

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile


PYTHON_TOOL = {
    'type': 'function',
    'name': 'run_python',
    'description': (
        'Write and run a local Python script. Supply pip package requirements in '
        'dependencies when needed; they are installed before execution. Scripts '
        'run in the CLI working directory. Files and installed packages persist '
        'between calls, but Python variables do not.'
    ),
    'strict': True,
    'parameters': {
        'type': 'object',
        'properties': {
            'code': {'type': 'string', 'description': 'Complete Python source to execute.'},
            'dependencies': {
                'type': 'array', 'items': {'type': 'string'},
                'description': 'Pip requirements, e.g. ["pandas", "numpy>=2"], or [].',
            },
        },
        'required': ['code', 'dependencies'],
        'additionalProperties': False,
    },
}

OUTPUT_LIMIT = 20000


def run_command(command, timeout):
    # A file keeps verbose scripts/installers from filling memory. A process group
    # lets timeouts and Ctrl-C also stop children launched by the script.
    with tempfile.TemporaryFile() as output:
        process = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=output,
            stderr=subprocess.STDOUT, start_new_session=True,
        )
        timed_out = False
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
        output.seek(0)
        data = output.read(OUTPUT_LIMIT + 1)
    text = data[:OUTPUT_LIMIT].decode('utf-8', errors='replace')
    if len(data) > OUTPUT_LIMIT:
        text += '\n[Output truncated]'
    return {'exit_code': process.returncode, 'output': text, 'timed_out': timed_out}


def run_python(arguments, base_dir):
    """Return errors as tool results so the model can fix code or dependencies."""
    try:
        args = json.loads(arguments)
        if not isinstance(args, dict) or set(args) != {'code', 'dependencies'}:
            raise ValueError('Expected code and dependencies.')
        if not isinstance(args['code'], str):
            raise ValueError('code must be a string.')
        dependencies = args['dependencies']
        if not isinstance(dependencies, list) or any(
            not isinstance(item, str) or not item.strip() or item.startswith('-')
            for item in dependencies
        ):
            raise ValueError('dependencies must be a list of pip requirements, without flags.')

        work_dir = Path(base_dir) / '.cligpt-python'
        work_dir.mkdir(exist_ok=True)
        python = work_dir / 'venv' / 'bin' / 'python'
        if not python.exists():
            setup = run_command([sys.executable, '-m', 'venv', str(work_dir / 'venv')], 120)
            if setup['exit_code'] != 0 or setup['timed_out']:
                return json.dumps({'stage': 'environment', **setup})
        if dependencies:
            install = run_command(
                [str(python), '-m', 'pip', 'install', '--disable-pip-version-check',
                 '--no-input', *dependencies], 300,
            )
            if install['exit_code'] != 0 or install['timed_out']:
                return json.dumps({'stage': 'dependencies', **install})

        with tempfile.NamedTemporaryFile(
            mode='w', encoding='utf-8', suffix='.py', prefix='script-',
            dir=work_dir, delete=False,
        ) as script:
            script.write(args['code'])
        return json.dumps({
            'stage': 'execution', 'script': script.name,
            **run_command([str(python), '-u', script.name], 120),
        })
    except (OSError, ValueError, TypeError) as error:
        return json.dumps({'error': str(error)})
