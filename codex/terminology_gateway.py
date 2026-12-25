#!/usr/bin/env python3
"""Check Codex prose before forwarding a response to the desktop app."""

import argparse
from collections import defaultdict
from html import unescape
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit


# OpenAI's public Codex source declares this default host and path as CHATGPT_CODEX_BASE_URL.
# https://github.com/openai/codex/blob/main/codex-rs/model-provider-info/src/lib.rs
UPSTREAM = 'chatgpt.com'
ROOT = '/backend-api/codex'
GLOSSARY = (Path(__file__).resolve().parent / 'skills/claude-writing/references/japanese-technical-prose.md')
HTTP_HEADERS = {'accept', 'authorization', 'chatgpt-account-id', 'content-type', 'openai-beta',
                'originator', 'user-agent', 'session_id', 'conversation_id', 'x-client-request-id',
                'x-codex-beta-features', 'x-codex-turn-metadata', 'x-codex-turn-state',
                'x-codex-window-id', 'x-openai-subagent', 'version'}
MESSAGE_TEXT = {'output_text', 'refusal', 'summary_text'}
DELTAS = {'response.output_text.delta', 'response.refusal.delta', 'response.reasoning_summary_text.delta'}
TEXT_DONE = {'response.output_text.done', 'response.refusal.done', 'response.reasoning_summary_text.done'}
QUOTES = re.compile(r'「[^」\n]+」|『[^』\n]+』|`[^`\n]+`')
FENCES = re.compile(r'(?ms)^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?^ {0,3}\1[ \t]*(?:\n|$)')
BLOCKQUOTES = re.compile(r'(?m)^ {0,3}>[ \t]?(.*)$')
EMPHASIS = re.compile(r'(\*\*|__|~~|[*_])(?=\S)(.+?)(?<=\S)\1')


class GatewayError(Exception):
    pass


def read_terms(glossary):
    directive = re.search(r'^<!-- codex-block-in-prose: (.+) -->$', glossary, re.MULTILINE)
    if not directive:
        raise ValueError('Missing codex-block-in-prose directive in the glossary.')
    terms = tuple(term.strip() for term in directive[1].split('、'))
    if not all(term and re.search(r'^\| '+re.escape(term)+r'(?:[ （])', glossary, re.MULTILINE) for term in terms):
        raise ValueError('Each blocked term must appear in the glossary table.')
    return terms


def request_sources(request):
    """Use the request's actual source text to recognize verbatim quotations."""
    inputs = request.get('input', [])
    if isinstance(inputs, str):
        return inputs
    if not isinstance(inputs, list):
        return ''
    sources = []
    for item in inputs:
        if item.get('type') == 'function_call_output' and isinstance(item.get('output'), str):
            sources.append(item['output'])
        if item.get('role') != 'user':
            continue
        content = item.get('content', [])
        if isinstance(content, str):
            sources.append(content)
        else:
            sources.extend(part['text'] for part in content if part.get('type') == 'input_text')
    return '\n'.join(sources)


def prose_violates(text, terms, sources):
    def literal(match):
        value = match[0]
        inner = value[1:-1]
        if value.startswith('`') and re.fullmatch(r'[\w./:@-]+', inner) and inner.isascii():
            return ''
        return '' if value in sources or (inner.isascii() and inner in sources) else value

    text = FENCES.sub(lambda match: '' if match[0].lstrip().startswith('```')
                     and re.match(r'`+\s*(?:bash|sh|zsh|python|js|ts|json|toml|yaml|rust|sql)\s*\n', match[0].lstrip())
                     else match[0], text)
    text = BLOCKQUOTES.sub(lambda match: '' if match[1] and match[1] in sources else match[0], text)
    prose = unescape(QUOTES.sub(literal, text))
    prose = EMPHASIS.sub(r'\2', prose)
    return any(term in prose for term in terms)


def sse_frames(response):
    lines = []
    while line := response.readline():
        if line.strip(b'\r\n'):
            lines.append(line)
            continue
        if lines:
            raw = b''.join(lines) + line
            payload = b'\n'.join(line[5:].lstrip(b' ').rstrip(b'\r\n') for line in lines if line.startswith(b'data:'))
            lines.clear()
            if payload and payload != b'[DONE]':
                yield raw, json.loads(payload)
    if lines:
        raise GatewayError('The model response ended inside a stream event.')


def text_of_part(part):
    if part.get('type') in MESSAGE_TEXT:
        return part.get('text') or part.get('refusal') or ''
    return ''


def text_of_item(item):
    if item.get('type') == 'message' and item.get('role') == 'assistant':
        return ''.join(text_of_part(part) for part in item.get('content', []))
    if item.get('type') == 'reasoning':
        return ''.join(text_of_part(part) for part in item.get('summary', []))
    return ''


def read_response(response, terms, sources):
    frames = []
    complete = False
    tool_calls = False
    texts = []
    deltas = defaultdict(list)
    for raw, event in sse_frames(response):
        frames.append(raw)
        kind = event['type']
        if kind in DELTAS:
            key = (kind, event.get('item_id'), event.get('output_index'),
                   event.get('content_index', event.get('summary_index')))
            deltas[key].append(event.get('delta', ''))
        elif kind in TEXT_DONE:
            texts.append(event.get('text') or event.get('refusal') or '')
        elif kind in {'response.content_part.added', 'response.content_part.done',
                      'response.reasoning_summary_part.added', 'response.reasoning_summary_part.done'}:
            texts.append(text_of_part(event.get('part', {})))
        elif kind in {'response.output_item.added', 'response.output_item.done'}:
            item = event.get('item', {})
            texts.append(text_of_item(item))
            tool_calls |= item.get('type') not in {'message', 'reasoning', 'compaction'}
        elif kind in {'response.created', 'response.in_progress', 'response.completed'}:
            complete |= kind == 'response.completed'
            for item in event['response'].get('output', []):
                texts.append(text_of_item(item))
                tool_calls |= item.get('type') not in {'message', 'reasoning', 'compaction'}
        elif kind in {'response.failed', 'response.incomplete', 'error'}:
            raise GatewayError('The model did not complete its response.')
    if not complete:
        raise GatewayError('The model stream ended before completion.')
    texts.extend(''.join(parts) for parts in deltas.values())
    return frames, any(prose_violates(text, terms, sources) for text in texts), tool_calls


def revised_request(request, terms):
    inputs = request.get('input', [])
    if isinstance(inputs, str):
        inputs = [{'role': 'user', 'content': [{'type': 'input_text', 'text': inputs}]}]
    instruction = ('書いた日本語の本文を用語集に合わせて書き直してください。'
                   f'「{"」「".join(terms)}」は自分の説明、見出し、進捗報告で使わず、'
                   '反映する、デプロイする、ファイルを置く、処理を呼び出すなど実際の操作を書いてください。'
                   '事実、依頼の範囲、原文引用、コードの識別子は保ってください。')
    return {**request, 'input': [*inputs, {'role': 'developer', 'content': [{'type': 'input_text', 'text': instruction}]}]}


class Gateway(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        self.proxy('GET')

    def do_POST(self):
        self.proxy('POST')

    def error(self, status, code, message):
        data = json.dumps({'error': {'message': message, 'type': 'invalid_request_error', 'code': code}},
                          ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def proxy(self, method):
        url = urlsplit(self.path)
        expected_host = f'127.0.0.1:{self.server.server_port}'
        if self.headers.get('Host') != expected_host or url.netloc or url.scheme:
            return self.error(403, 'local_only', 'Use the configured local gateway address.')
        if not self.headers.get('Authorization', '').startswith('Bearer '):
            return self.error(401, 'authentication_required', 'Sign in to Codex with ChatGPT.')
        # These client routes are published by OpenAI in the Codex source:
        # https://github.com/openai/codex/blob/main/codex-rs/codex-api/src/endpoint/responses.rs
        # https://github.com/openai/codex/blob/main/codex-rs/codex-api/src/endpoint/models.rs
        # https://github.com/openai/codex/blob/rust-v0.126.0/codex-rs/codex-api/src/endpoint/compact.rs
        routes = {('POST', ROOT+'/responses'), ('GET', ROOT+'/models'), ('POST', ROOT+'/responses/compact')}
        if (method, url.path) not in routes or url.fragment:
            return self.error(404, 'unknown_route', 'This route is not supported by the gateway.')
        headers = {name: value for name, value in self.headers.items() if name.lower() in HTTP_HEADERS}
        headers['Accept-Encoding'] = 'identity'
        try:
            body = self.rfile.read(int(self.headers.get('Content-Length', 0))) if method == 'POST' else None
            if url.path != ROOT+'/responses':
                return self.metadata(method, self.path, headers, body)
            request = json.loads(body)
            if not request.get('stream'):
                return self.error(400, 'stream_required', 'Codex must use the Responses HTTP stream.')
            self.stream_responses(self.path, headers, request)
        except (BrokenPipeError, ConnectionResetError):
            return
        except (OSError, ValueError, TypeError, KeyError, AttributeError, http.client.HTTPException, GatewayError) as error:
            print(f'gateway error={type(error).__name__}', file=sys.stderr, flush=True)
            self.error(502, 'model_response_unavailable', 'モデル応答を検査できませんでした。')

    def upstream(self, method, path, headers, body):
        connection = self.server.connect()
        try:
            connection.request(method, path, body=body, headers=headers)
            return connection, connection.getresponse()
        except (OSError, http.client.HTTPException):
            connection.close()
            raise

    def upstream_error(self, status):
        self.error(status, 'upstream_error', f'ChatGPT のモデル接続が HTTP {status} を返しました。')

    def metadata(self, method, path, headers, body):
        connection, response = self.upstream(method, path, headers, body)
        with response:
            try:
                if response.status != 200:
                    return self.upstream_error(response.status)
                result = response.read()
            finally:
                connection.close()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(result)))
        self.end_headers()
        self.wfile.write(result)

    def stream_responses(self, path, headers, request):
        headers = {name: value for name, value in headers.items() if name.lower() != 'accept'}
        headers['Accept'] = 'text/event-stream'
        terms = self.server.terms
        sources = request_sources(request)
        for attempt in range(2):
            connection, response = self.upstream('POST', path, headers, json.dumps(request).encode())
            with response:
                try:
                    if response.status != 200:
                        return self.upstream_error(response.status)
                    content_type = response.headers.get_content_type()
                    if content_type not in {'text/event-stream', 'text/plain'}:
                        print(f'upstream status={response.status} content_type={content_type}', file=sys.stderr, flush=True)
                        raise GatewayError('Unexpected model response format.')
                    turn_state = response.getheader('x-codex-turn-state')
                    frames, blocked, tool_calls = read_response(response, terms, sources)
                finally:
                    connection.close()
            result = 'blocked' if blocked else 'allowed'
            print(f'terminology result={result} attempt={attempt + 1} tools={tool_calls}', file=sys.stderr, flush=True)
            if not blocked:
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                if turn_state:
                    self.send_header('x-codex-turn-state', turn_state)
                self.end_headers()
                self.wfile.writelines(frames)
                return
            if tool_calls or attempt:
                break
            request = revised_request(request, terms)
        self.error(422, 'terminology_violation', '用語集に沿った回答を生成できませんでした。')

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--glossary', type=Path, default=GLOSSARY)
    args = parser.parse_args()
    terms = read_terms(args.glossary.read_text(encoding='utf-8'))
    with ThreadingHTTPServer(('127.0.0.1', args.port), Gateway) as server:
        server.terms = terms
        server.connect = lambda: http.client.HTTPSConnection(UPSTREAM, timeout=300)
        print(f'Codex terminology gateway listening on 127.0.0.1:{server.server_port}', file=sys.stderr, flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
