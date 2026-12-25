import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import Mock


SOURCE = Path(__file__).resolve().parents[1] / 'codex/terminology_gateway.py'
SPEC = importlib.util.spec_from_file_location('terminology_gateway', SOURCE)
gateway = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gateway)


def event(kind, **fields):
    return ('data: '+json.dumps({'type': kind, **fields}, ensure_ascii=False)+'\n\n').encode()


def model_response(*frames):
    class Response(io.BytesIO):
        status = 200
        headers = Mock()

        def getheader(self, _name):
            return None

    response = Response(b''.join(frames))
    response.headers.get_content_type.return_value = 'text/event-stream'
    return response


class TerminologyGatewayTests(unittest.TestCase):
    def test_split_word_and_final_output_only_are_detected(self):
        terms = gateway.read_terms(gateway.GLOSSARY.read_text(encoding='utf-8'))
        split = io.BytesIO(event('response.output_text.delta', item_id='a', delta='テスト環境に配')
                           + event('response.output_text.delta', item_id='a', delta='備しました。')
                           + event('response.completed', response={'output': []}))
        final_only = io.BytesIO(event('response.completed', response={'output': [
            {'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': '環境に配備した'}]},
        ]}))
        self.assertTrue(gateway.read_response(split, terms, '')[1])
        self.assertTrue(gateway.read_response(final_only, terms, '')[1])

    def test_preserves_verbatim_quotes_from_input_and_checks_generated_headings(self):
        sources = gateway.request_sources({'input': [{'role': 'user', 'content': [{'type': 'input_text',
                    'text': 'この作業は「テスト環境に配備しました」と記録されている'}]}]})
        self.assertFalse(gateway.prose_violates('記録には「テスト環境に配備しました」とあります。', ('配備',), sources))
        self.assertTrue(gateway.prose_violates('## 新しいサービスを配備する', ('配備',), sources))
        self.assertTrue(gateway.prose_violates('### 新しいサービスを**配**備する', ('配備',), sources))

    def test_refuses_incomplete_stream(self):
        incomplete = io.BytesIO(event('response.output_text.delta', delta='変更を反映'))
        with self.assertRaisesRegex(gateway.GatewayError, 'before completion'):
            gateway.read_response(incomplete, ('配備',), '')

    def stream(self, *responses):
        handler = object.__new__(gateway.Gateway)
        handler.server = Mock(terms=('配備', '配線'))
        handler.wfile = io.BytesIO()
        handler.upstream = Mock(side_effect=[(Mock(), response) for response in responses])
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()
        handler.stream_responses('/backend-api/codex/responses', {}, {'input': 'テスト', 'stream': True})
        return handler

    def test_rewrites_a_bad_response_before_sending_any_original_frames(self):
        completed = event('response.completed', response={'output': []})
        bad = model_response(event('response.output_text.delta', delta='変更を配備しました'), completed)
        good = model_response(event('response.output_text.delta', delta='変更を反映しました'), completed)
        handler = self.stream(bad, good)
        self.assertEqual(handler.upstream.call_count, 2)
        wire = handler.wfile.getvalue().decode()
        self.assertIn('変更を反映しました', wire)
        self.assertNotIn('変更を配備しました', wire)

    def test_violating_response_with_a_tool_call_is_not_forwarded_or_replayed(self):
        tool = {'type': 'function_call', 'name': 'shell', 'arguments': '{"cmd":"test"}'}
        bad = model_response(event('response.output_text.delta', delta='配備します'),
                             event('response.output_item.done', item=tool),
                             event('response.completed', response={'output': [tool]}))
        handler = self.stream(bad)
        handler.send_response.assert_called_once_with(422)
        self.assertEqual(handler.upstream.call_count, 1)
        self.assertNotIn('配備します', handler.wfile.getvalue().decode())
        self.assertNotIn('function_call', handler.wfile.getvalue().decode())

if __name__ == '__main__':
    unittest.main()
