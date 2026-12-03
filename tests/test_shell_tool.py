from contextlib import redirect_stdout
from io import StringIO
import json
import unittest
from unittest.mock import patch

from shell_tool import run_shell


class ShellToolTest(unittest.TestCase):
    def test_every_call_requires_approval_even_when_repeated(self):
        with patch('shell_tool.input', side_effect=['yes', 'n']) as prompt, \
                patch('shell_tool.run_command') as command, redirect_stdout(StringIO()):
            command.return_value = {'exit_code': 0, 'output': 'ok', 'timed_out': False}
            arguments = json.dumps({'command': 'printf ok'})
            first = json.loads(run_shell(arguments))
            second = json.loads(run_shell(arguments))
            self.assertTrue(first['approved'])
            self.assertFalse(second['approved'])
            self.assertEqual(prompt.call_count, 2)
            command.assert_called_once_with(['/bin/sh', '-c', 'printf ok'], 120)

    def test_only_explicit_yes_approves(self):
        for answer in ('', 'n', 'no', 'sure', 'yes please', EOFError()):
            with self.subTest(answer=answer), \
                    patch('shell_tool.input', side_effect=answer if isinstance(answer, Exception) else None,
                          return_value=answer), \
                    patch('shell_tool.run_command') as command, redirect_stdout(StringIO()):
                self.assertFalse(json.loads(run_shell('{"command":"touch never"}'))['approved'])
                command.assert_not_called()

    def test_approved_command_really_executes(self):
        with patch('shell_tool.input', return_value=' Y '), redirect_stdout(StringIO()):
            result = json.loads(run_shell(json.dumps({'command': 'printf shell-ok'})))
        self.assertTrue(result['approved'])
        self.assertEqual(result['exit_code'], 0)
        self.assertEqual(result['output'], 'shell-ok')

    def test_preview_escapes_terminal_controls_and_preserves_actual_command(self):
        command_text = 'printf ok\n# \x1b[2J\rhidden'
        output = StringIO()
        with patch('shell_tool.input', return_value='yes'), \
                patch('shell_tool.run_command', return_value={}) as command, redirect_stdout(output):
            run_shell(json.dumps({'command': command_text}))
        self.assertIn(json.dumps(command_text), output.getvalue())
        self.assertNotIn('\x1b', output.getvalue())
        command.assert_called_once_with(['/bin/sh', '-c', command_text], 120)

    def test_invalid_arguments_never_prompt_or_execute(self):
        with patch('shell_tool.input') as prompt, patch('shell_tool.run_command') as command:
            for arguments in ('invalid', '[]', '{}', '{"command":1}',
                              '{"command":" "}', '{"command":"ok","extra":true}',
                              json.dumps({'command': 'bad\0command'})):
                self.assertIn('error', json.loads(run_shell(arguments)))
            prompt.assert_not_called()
            command.assert_not_called()

    def test_interrupt_at_approval_never_executes(self):
        with patch('shell_tool.input', side_effect=KeyboardInterrupt), \
                patch('shell_tool.run_command') as command, redirect_stdout(StringIO()):
            with self.assertRaises(KeyboardInterrupt):
                run_shell('{"command":"printf ok"}')
            command.assert_not_called()
