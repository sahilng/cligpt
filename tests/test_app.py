from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
import json
import runpy
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from openai import APIConnectionError


def response(text='answer', status='completed', output=None):
    return SimpleNamespace(output_text=text, status=status, error=None,
                           output=output or [],
                           incomplete_details=SimpleNamespace(reason='max_output_tokens'))


class Stream:
    def __init__(self, events, error=None):
        self.events = events
        self.error = error
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True

    def __iter__(self):
        yield from self.events
        if self.error is not None:
            raise self.error


def stream(text='answer', status='completed'):
    return Stream([
        SimpleNamespace(type='response.output_text.delta', delta=text),
        SimpleNamespace(type='response.output_text.done', text=text),
        SimpleNamespace(type='response.' + status, response=response(text, status)),
    ])


class Client:
    def __init__(self, results):
        self.calls = []
        self.results = iter(results)
        self.responses = SimpleNamespace(create=self.create)
        self.close = Mock()

    def create(self, **kwargs):
        self.calls.append(deepcopy(kwargs))
        result = next(self.results)
        if isinstance(result, BaseException):
            raise result
        return result

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class AppTest(unittest.TestCase):
    def run_app(self, results, *, streaming=True, markdown=True, websearch=True,
                inputs=None, config=None, key_error=None, python_runner=None):
        values = {'OPENROUTER_API_KEY': 'test', 'MODEL': 'test',
                  'STREAM': str(streaming), 'MARKDOWN': str(markdown),
                  'WEBSEARCH': str(websearch), 'REASONING_EFFORT': 'high'}
        values.update(config or {})
        with patch('dotenv.dotenv_values', return_value=values):
            app = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'app.py'))
        state = app['main'].__globals__
        client = Client(results)
        factory = Mock(return_value=client)
        spinners = []

        def spinner(*args, **kwargs):
            item = Mock()
            spinners.append(item)
            return item

        getpass = Mock(return_value='fake-key', side_effect=key_error)
        ordinary_input = Mock(side_effect=AssertionError('Unexpected ordinary input() call'))
        output = StringIO()
        with patch.dict(state, {
            'OpenAI': factory, 'yaspin': spinner, 'getpass': getpass,
            'input': ordinary_input,
            'read_message': Mock(side_effect=inputs or ['first\n', 'second\n', KeyboardInterrupt]),
            **({'run_python': python_runner} if python_runner is not None else {}),
        }), redirect_stdout(output):
            app['main']()
        return SimpleNamespace(client=client, factory=factory, spinners=spinners,
                               output=output.getvalue(), getpass=getpass,
                               ordinary_input=ordinary_input)

    def assert_clean(self, run):
        run.client.close.assert_called_once_with()
        for spinner in run.spinners:
            spinner.start.assert_called_once_with()
            spinner.stop.assert_called_once_with()

    def test_requests_and_conversation_in_all_output_modes(self):
        for streaming in (False, True):
            for markdown in (False, True):
                for websearch in (False, True):
                    with self.subTest(streaming=streaming, markdown=markdown, websearch=websearch):
                        replies = [stream(), stream('followup')] if streaming else [response(), response('followup')]
                        run = self.run_app(replies, streaming=streaming, markdown=markdown, websearch=websearch)
                        run.factory.assert_called_once_with(
                            api_key='test', base_url='https://openrouter.ai/api/v1')
                        first, second = run.client.calls
                        self.assertEqual(first['model'], 'test')
                        self.assertEqual(first['input'], [{'role': 'user', 'content': 'first\n'}])
                        self.assertEqual(second['input'], [
                            {'role': 'user', 'content': 'first\n'},
                            {'role': 'assistant', 'content': 'answer'},
                            {'role': 'user', 'content': 'second\n'},
                        ])
                        self.assertEqual(first['stream'], streaming)
                        self.assertEqual(first['reasoning'], {'effort': 'high'})
                        self.assertEqual(first['tools'], [{'type': 'openrouter:web_search'}] if websearch else [])
                        self.assertIn('Markdown rendering is ' + ('enabled' if markdown else 'disabled'), first['instructions'])
                        self.assertIn('answer', run.output)
                        self.assert_clean(run)

    def test_missing_or_blank_model_uses_default_without_prompt(self):
        for model in (None, '', '   '):
            with self.subTest(model=model):
                run = self.run_app([response()], streaming=False,
                                   config={'MODEL': model}, inputs=['first\n', KeyboardInterrupt])
                self.assertEqual(run.client.calls[0]['model'], 'openai/gpt-6-luna')
                run.ordinary_input.assert_not_called()
                self.assert_clean(run)

    def test_openai_key_is_not_used_as_an_openrouter_credential(self):
        run = self.run_app([], config={'OPENROUTER_API_KEY': '', 'OPENAI_API_KEY': 'old-key'},
                           inputs=[KeyboardInterrupt])
        run.getpass.assert_called_once_with('OPENROUTER_API_KEY=')
        run.factory.assert_called_once_with(api_key='fake-key', base_url='https://openrouter.ai/api/v1')

    def test_completed_response_retains_all_streamed_text_parts(self):
        for markdown in (False, True):
            with self.subTest(markdown=markdown):
                parts = Stream([
                    SimpleNamespace(type='response.output_text.delta', delta='First part. '),
                    SimpleNamespace(type='response.output_text.done', text='First part. '),
                    SimpleNamespace(type='response.output_text.delta', delta='Second part.'),
                    SimpleNamespace(type='response.output_text.done', text='Second part.'),
                    SimpleNamespace(type='response.completed', response=response('First part. Second part.')),
                ])
                run = self.run_app([parts, stream('next')], markdown=markdown)
                self.assertEqual(run.client.calls[1]['input'][1]['content'], 'First part. Second part.')
                self.assertEqual(run.output.count('First part.'), 1)
                self.assertEqual(run.output.count('Second part.'), 1)
                self.assertTrue(parts.closed)
                self.assert_clean(run)

    def test_failed_or_incomplete_reply_is_reported_and_excluded_from_history(self):
        for streaming in (False, True):
            for status in ('failed', 'incomplete'):
                with self.subTest(streaming=streaming, status=status):
                    results = ([stream('earlier'), stream('partial', status), stream('next')]
                               if streaming else [response('earlier'), response('partial', status), response('next')])
                    run = self.run_app(results, streaming=streaming,
                                       inputs=['first\n', 'failed question\n', 'third\n', KeyboardInterrupt])
                    self.assertIn('Request failed:', run.output)
                    self.assertNotIn('partial', run.output)
                    self.assertEqual(run.client.calls[2]['input'], [
                        {'role': 'user', 'content': 'first\n'},
                        {'role': 'assistant', 'content': 'earlier'},
                        {'role': 'user', 'content': 'third\n'},
                    ])
                    if streaming:
                        self.assertTrue(all(item.closed for item in results))
                    self.assert_clean(run)

    def test_network_error_returns_to_prompt_without_failed_turn_in_history(self):
        error = APIConnectionError(request=SimpleNamespace(method='POST', url='https://example.invalid'))
        run = self.run_app([error, stream('recovered')])
        self.assertIn('Request failed:', run.output)
        self.assertIn('recovered', run.output)
        self.assertEqual(run.client.calls[1]['input'], [{'role': 'user', 'content': 'second\n'}])
        self.assert_clean(run)

    def test_truncated_stream_without_completion_is_not_saved(self):
        truncated = Stream([SimpleNamespace(type='response.output_text.done', text='partial')])
        run = self.run_app([truncated, stream('recovered')])
        self.assertIn('stream ended before completion', run.output)
        self.assertEqual(run.client.calls[1]['input'], [{'role': 'user', 'content': 'second\n'}])
        self.assertTrue(truncated.closed)
        self.assert_clean(run)

    def test_stream_error_event_is_reported_and_stream_is_closed(self):
        failed = Stream([SimpleNamespace(type='error', message='simulated server error')])
        run = self.run_app([failed, stream('recovered')])
        self.assertIn('Request failed: simulated server error', run.output)
        self.assertTrue(failed.closed)
        self.assertEqual(run.client.calls[1]['input'], [{'role': 'user', 'content': 'second\n'}])
        self.assert_clean(run)

    def test_plain_stream_network_failure_resets_color_before_error(self):
        failed = Stream([SimpleNamespace(type='response.output_text.delta', delta='partial')],
                        error=APIConnectionError(request=SimpleNamespace(method='POST', url='https://example.invalid')))
        run = self.run_app([failed, stream('recovered')], markdown=False)
        self.assertIn('partial\033[0m\nRequest failed:', run.output)
        self.assertTrue(failed.closed)
        self.assertEqual(run.client.calls[1]['input'], [{'role': 'user', 'content': 'second\n'}])
        self.assert_clean(run)

    def test_interrupted_plain_stream_closes_resources_and_resets_color(self):
        partial = Stream([SimpleNamespace(type='response.output_text.delta', delta='partial')],
                         error=KeyboardInterrupt())
        run = self.run_app([partial], markdown=False)
        self.assertIn('partial\033[0m', run.output)
        self.assertTrue(partial.closed)
        self.assertEqual(len(run.client.calls), 1)
        self.assert_clean(run)

    def test_missing_api_key_uses_hidden_prompt_instead_of_readline(self):
        run = self.run_app([], config={'OPENROUTER_API_KEY': None}, inputs=[KeyboardInterrupt])
        run.getpass.assert_called_once_with('OPENROUTER_API_KEY=')
        run.ordinary_input.assert_not_called()
        run.factory.assert_called_once_with(api_key='fake-key', base_url='https://openrouter.ai/api/v1')
        self.assertNotIn('fake-key', run.output)
        self.assert_clean(run)

    def test_interrupt_during_credential_prompt_exits_cleanly(self):
        run = self.run_app([], config={'OPENROUTER_API_KEY': None}, key_error=KeyboardInterrupt())
        run.factory.assert_not_called()

    def test_response_without_text_is_reported(self):
        run = self.run_app([response(''), response('recovered')], streaming=False)
        self.assertIn('completed without a text reply', run.output)
        self.assertEqual(run.client.calls[1]['input'], [{'role': 'user', 'content': 'second\n'}])
        self.assert_clean(run)

    def test_python_calls_continue_and_preserve_tool_history(self):
        for streaming in (False, True):
            for markdown in (False, True):
                with self.subTest(streaming=streaming, markdown=markdown):
                    payload = {'type': 'function_call', 'name': 'run_python',
                               'call_id': 'call_1', 'arguments': '{"code":"print(42)","dependencies":[]}'}
                    call = SimpleNamespace(**payload, model_dump=Mock(return_value=payload))
                    tool_response = response('', output=[call])
                    results = ([Stream([SimpleNamespace(type='response.completed', response=tool_response)]),
                                stream('42'), stream('followup')]
                               if streaming else [tool_response, response('42'), response('followup')])
                    runner = Mock(return_value='{"exit_code": 0, "output": "42"}')
                    run = self.run_app(results, streaming=streaming, markdown=markdown,
                                       config={'PYTHON': 'true'}, python_runner=runner)
                    runner.assert_called_once()
                    self.assertEqual(runner.call_args.args[0], payload['arguments'])
                    first, continuation, followup = run.client.calls
                    self.assertEqual(first['tools'][-1]['name'], 'run_python')
                    self.assertEqual(continuation['input'][1], payload)
                    self.assertEqual(continuation['input'][2], {
                        'type': 'function_call_output', 'call_id': 'call_1',
                        'output': runner.return_value,
                    })
                    self.assertEqual(followup['input'][:3], continuation['input'])
                    self.assertEqual(followup['input'][3], {'role': 'assistant', 'content': '42'})
                    self.assertIn('42', run.output)
                    self.assert_clean(run)

    def test_disabled_python_never_executes_unexpected_call(self):
        payload = {'type': 'function_call', 'name': 'run_python',
                   'call_id': 'call_1', 'arguments': '{}'}
        call = SimpleNamespace(**payload, model_dump=Mock(return_value=payload))
        runner = Mock()
        run = self.run_app([response('', output=[call]), response('disabled')],
                           streaming=False, inputs=['first\n', KeyboardInterrupt],
                           python_runner=runner)
        runner.assert_not_called()
        self.assertIn('disabled tool', run.client.calls[1]['input'][2]['output'])

    def test_failed_python_turn_is_excluded_from_history(self):
        payload = {'type': 'function_call', 'name': 'run_python',
                   'call_id': 'call_1', 'arguments': '{}'}
        call = SimpleNamespace(**payload, model_dump=Mock(return_value=payload))
        run = self.run_app([response('', output=[call]), response('partial', 'failed'),
                            response('recovered')], streaming=False,
                           config={'PYTHON': 'true'}, python_runner=Mock(return_value='{}'))
        self.assertEqual(run.client.calls[2]['input'], [{'role': 'user', 'content': 'second\n'}])

    def test_shell_approval_and_decline_in_all_output_modes(self):
        for streaming in (False, True):
            for markdown in (False, True):
                for approved in (False, True):
                    with self.subTest(streaming=streaming, markdown=markdown, approved=approved):
                        payload = {'type': 'function_call', 'name': 'run_shell',
                                   'call_id': 'shell_1', 'arguments': '{"command":"printf ok"}'}
                        call = SimpleNamespace(**payload, model_dump=Mock(return_value=payload))
                        tool_response = response('', output=[call])
                        results = ([Stream([SimpleNamespace(type='response.completed', response=tool_response)]),
                                    stream('done')] if streaming else [tool_response, response('done')])
                        with patch('shell_tool.input', return_value='y' if approved else ''), \
                                patch('shell_tool.run_command', return_value={'exit_code': 0}) as command:
                            run = self.run_app(results, streaming=streaming, markdown=markdown,
                                               config={'SHELL': 'true'}, inputs=['first\n', KeyboardInterrupt])
                        self.assertEqual(command.call_count, int(approved))
                        self.assertEqual(run.client.calls[0]['tools'][-1]['name'], 'run_shell')
                        tool_result = json.loads(run.client.calls[1]['input'][2]['output'])
                        self.assertEqual(tool_result['approved'], approved)
                        self.assertIn('Command:', run.output)
                        self.assert_clean(run)

    def test_disabled_shell_never_prompts_or_executes(self):
        payload = {'type': 'function_call', 'name': 'run_shell',
                   'call_id': 'shell_1', 'arguments': '{"command":"printf ok"}'}
        call = SimpleNamespace(**payload, model_dump=Mock(return_value=payload))
        with patch('shell_tool.input') as prompt, patch('shell_tool.run_command') as command:
            run = self.run_app([response('', output=[call]), response('disabled')],
                               streaming=False, inputs=['first\n', KeyboardInterrupt])
        prompt.assert_not_called()
        command.assert_not_called()
        self.assertIn('disabled tool', run.client.calls[1]['input'][2]['output'])

    def test_multiple_tools_preserve_reasoning_and_approve_each_shell_call(self):
        reasoning_payload = {'type': 'reasoning', 'id': 'rs_test', 'summary': []}
        reasoning = SimpleNamespace(type='reasoning', model_dump=Mock(return_value=reasoning_payload))
        payloads = [
            {'type': 'function_call', 'name': 'run_python', 'call_id': 'python_1', 'arguments': '{}'},
            {'type': 'function_call', 'name': 'run_shell', 'call_id': 'shell_1',
             'arguments': '{"command":"printf first"}'},
            {'type': 'function_call', 'name': 'run_shell', 'call_id': 'shell_2',
             'arguments': '{"command":"printf second"}'},
        ]
        calls = [SimpleNamespace(**payload, model_dump=Mock(return_value=payload)) for payload in payloads]
        with patch('shell_tool.input', side_effect=['yes', 'no']) as prompt, \
                patch('shell_tool.run_command', return_value={'exit_code': 0}) as command:
            run = self.run_app([response('', output=[reasoning, *calls]), response('done')],
                               streaming=False, config={'PYTHON': 'true', 'SHELL': 'true'},
                               inputs=['first\n', KeyboardInterrupt], python_runner=Mock(return_value='{}'))
        self.assertEqual(prompt.call_count, 2)
        command.assert_called_once_with(['/bin/sh', '-c', 'printf first'], 120)
        history = run.client.calls[1]['input']
        self.assertEqual(history[1:5], [reasoning_payload, *payloads])
        self.assertEqual([item['call_id'] for item in history[5:]], ['python_1', 'shell_1', 'shell_2'])
        self.assertFalse(json.loads(history[-1]['output'])['approved'])
