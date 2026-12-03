import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from python_tool import OUTPUT_LIMIT, run_command, run_python


class PythonToolTest(unittest.TestCase):
    def test_executes_script_and_keeps_source(self):
        with tempfile.TemporaryDirectory() as directory:
            # Use the test interpreter without building a new venv for each test.
            python = Path(directory) / '.cligpt-python/venv/bin/python'
            python.parent.mkdir(parents=True)
            python.symlink_to(sys.executable)
            code = 'import math\nprint(math.sqrt(81))\n'
            result = json.loads(run_python(json.dumps({'code': code, 'dependencies': []}), directory))
            self.assertEqual(result['exit_code'], 0)
            self.assertEqual(result['output'], '9.0\n')
            self.assertEqual(Path(result['script']).read_text(), code)

    def test_installs_dependencies_before_running_script(self):
        with tempfile.TemporaryDirectory() as directory, patch('python_tool.run_command') as command:
            command.return_value = {'exit_code': 0, 'output': '', 'timed_out': False}
            result = json.loads(run_python(
                json.dumps({'code': 'import pandas', 'dependencies': ['pandas>=2']}), directory))
            self.assertEqual(result['stage'], 'execution')
            self.assertEqual(command.call_count, 3)
            self.assertEqual(command.call_args_list[0].args[0][1:3], ['-m', 'venv'])
            install = command.call_args_list[1].args[0]
            self.assertEqual(install[1:4], ['-m', 'pip', 'install'])
            self.assertEqual(install[-1], 'pandas>=2')

    def test_dependency_failure_returns_diagnostics_without_running_code(self):
        with tempfile.TemporaryDirectory() as directory, patch('python_tool.run_command') as command:
            command.side_effect = [
                {'exit_code': 0, 'output': '', 'timed_out': False},
                {'exit_code': 1, 'output': 'No matching distribution', 'timed_out': False},
            ]
            result = json.loads(run_python(
                json.dumps({'code': 'import missing', 'dependencies': ['missing']}), directory))
            self.assertEqual(result['stage'], 'dependencies')
            self.assertIn('No matching distribution', result['output'])
            self.assertEqual(command.call_count, 2)

    def test_invalid_arguments_do_not_start_process(self):
        with patch('python_tool.run_command') as command:
            for arguments in ('invalid', '[]', '{}', '{"code":1,"dependencies":[]}',
                              '{"code":"pass","dependencies":["--target=/tmp"]}'):
                self.assertIn('error', json.loads(run_python(arguments, '/unused')))
            command.assert_not_called()

    def test_tracebacks_are_returned(self):
        result = run_command([sys.executable, '-c', 'raise ValueError("broken")'], 10)
        self.assertNotEqual(result['exit_code'], 0)
        self.assertIn('ValueError: broken', result['output'])

    def test_timeout_stops_script(self):
        result = run_command([sys.executable, '-c', 'import time; time.sleep(10)'], 0.05)
        self.assertTrue(result['timed_out'])
        self.assertNotEqual(result['exit_code'], 0)

    def test_output_is_bounded(self):
        result = run_command([sys.executable, '-c', f'print("x" * {OUTPUT_LIMIT + 100})'], 10)
        self.assertTrue(result['output'].endswith('[Output truncated]'))
        self.assertLess(len(result['output']), OUTPUT_LIMIT + 100)
