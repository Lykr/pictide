"""Official public-client ChatGPT sign-in and plan-backed Responses transport."""
import asyncio
import base64
import hashlib
import json
import logging
import re
import secrets
import time
import uuid
from urllib.parse import urlencode, urlsplit

import aiohttp
from aiohttp import web
import jwt

from ..domain import ConflictError, ValidationError
from ..network import proxy_for_url, tls_context

ISSUER = 'https://auth.openai.com'
TOKEN_URL = ISSUER + '/api/accounts/oauth/token'
RESOURCE = 'https://api.openai.com/v1'
PERMISSION = 'chatgpt.tokens.use.direct'
SCOPES = 'openid profile email offline_access resource.invoke ' + PERMISSION
TERMINAL_REFRESH = {'invalid_grant', 'invalid_refresh_token', 'token_expired', 'refresh_token_expired',
                    'refresh_token_invalidated', 'refresh_token_reused'}


def public_account(record):
    return {'email': record.get('email', ''), 'connected': bool(record.get('access_token')),
            'plan_enabled': PERMISSION in record.get('scopes', []),
            'welcomed': record.get('welcomed', False)}


def remote_error(status, data, request_id=''):
    error = data.get('error', data) if isinstance(data, dict) else {}
    code = error.get('code', '') if isinstance(error, dict) else error
    param = error.get('param', '') if isinstance(error, dict) else ''
    # Keep bounded machine fields; provider messages/details can echo prompts or credentials.
    def field(value, pattern):
        return value if isinstance(value, str) and re.fullmatch(pattern, value) else ''
    code = field(code, r'[a-z][a-z0-9_]{0,95}')
    param = field(param, r'[a-z][a-zA-Z0-9_.\[\]]{0,127}')
    request_id = field(request_id, r'req_[a-zA-Z0-9_-]{1,120}')
    logging.getLogger(__name__).warning('ChatGPT request rejected: http_status=%s code=%s param=%s request_id=%s',
                                       status, code or '-', param or '-', request_id or '-')
    messages = {
        'subscription_sharing_usage_limit_exceeded': 'ChatGPT usage limit reached. Manage usage in ChatGPT settings.',
        'subscription_sharing_user_not_eligible': 'ChatGPT plan usage is unavailable for this account or workspace.',
        'subscription_sharing_usage_unavailable': 'ChatGPT usage is temporarily unavailable. Retry later.',
        'subscription_sharing_unsupported_capability': 'Check the selected ChatGPT model and request format.',
        'subscription_sharing_route_not_supported': 'The ChatGPT request route is unsupported. Check the integration.',
        'subscription_sharing_invalid_user': 'Check the selected ChatGPT account and granted plan permission.',
        'chatpass_v2_scope_not_authorized': 'Check the ChatGPT client and granted plan permission.',
        'chatpass_v2_invalid_authorization_context': 'Check the ChatGPT client and granted plan permission.',
        'subscription_sharing_user_unavailable': 'ChatGPT account information is temporarily unavailable. Retry later.',
    }
    if code in TERMINAL_REFRESH:
        action = 'ChatGPT sign-in expired. Sign in again in LLM API settings.'
    else:
        action = messages.get(code, {
            400: 'Check the selected ChatGPT model and request format.',
            401: 'Check the selected ChatGPT account and granted plan permission.',
            403: 'Check ChatGPT account eligibility and granted plan permission.',
        }.get(status, 'Check the connection and retry explicitly.'))
    details = ''.join(f' {label}: {value}.' for label, value in (('Code', code), ('Parameter', param)) if value)
    return ValidationError(f'ChatGPT request failed (HTTP {status}). {action}{details}')


class ChatGPTClient:
    def __init__(self, credentials, on_connected):
        self.credentials = credentials
        self.on_connected = on_connected
        self.attempts = {}
        self._attempt_lock = asyncio.Lock()

    async def request(self, method, url, **kwargs):
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session:
                async with session.request(method, url, **kwargs, proxy=proxy_for_url(url),
                                           ssl=tls_context(), allow_redirects=False) as response:
                    raw = bytearray()
                    async for chunk in response.content.iter_chunked(16384):
                        raw.extend(chunk)
                        if len(raw) > 1024 * 1024:
                            raise ValidationError('ChatGPT response is too large.')
                    try:
                        data = json.loads(raw) if raw else {}
                    except ValueError:
                        raise ValidationError(f'Invalid ChatGPT response (HTTP {response.status}).') from None
                    return response.status, data
        except (aiohttp.ClientError, asyncio.TimeoutError):
            raise ValidationError('Unable to connect to ChatGPT. Check the network and retry.') from None

    async def accounts(self):
        async with self.credentials.transaction() as document:
            return {key: public_account(record) for key, record in document['accounts'].items()}

    async def start(self, identifier):
        async with self._attempt_lock:
            await self._cancel_locked(identifier)
            self.attempts = {key: value for key, value in self.attempts.items()
                             if value.get('runner') or time.time() < value['expires']}
            if sum(a['status'] == 'pending' for a in self.attempts.values()) >= 5:
                raise ValidationError('Finish an existing ChatGPT sign-in first.')
            async with self.credentials.transaction() as document:
                host = document.setdefault('host_id', 'urn:uuid:' + str(uuid.uuid4()))
                old = dict(document['accounts'].get(identifier, {}))
                self.credentials.write(document)
            verifier = secrets.token_urlsafe(48)
            attempt = {'status': 'pending', 'state': secrets.token_urlsafe(32), 'nonce': secrets.token_urlsafe(32),
                       'verifier': verifier, 'client_id': old.get('client_id'), 'subject': old.get('subject'),
                       'expires': time.time() + 600, 'runner': None, 'timer': None, 'close_timer': None}
            callback_app = web.Application()
            async def callback(request):
                return await self.callback(identifier, attempt, request)
            callback_app.router.add_get('/auth/callback', callback)
            runner = web.AppRunner(callback_app, access_log=None)
            await runner.setup()
            try:
                site = web.TCPSite(runner, '127.0.0.1', 0)
                await site.start()
                port = runner.addresses[0][1]
            except BaseException:
                await runner.cleanup()
                raise
            attempt['runner'] = runner
            attempt['redirect_uri'] = f'http://127.0.0.1:{port}/auth/callback'
            self.attempts[identifier] = attempt
            params = {'client_id': old.get('client_id') or 'dynamic_agent_client', 'ext_agent_host_id': host,
                      'response_type': 'code', 'redirect_uri': attempt['redirect_uri'], 'scope': SCOPES,
                      'resource': RESOURCE, 'state': attempt['state'], 'nonce': attempt['nonce'],
                      'code_challenge_method': 'S256',
                      'code_challenge': base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')}
            if not old.get('client_id'):
                params['agent_name_hint'] = 'Pictide'
            else:
                if old.get('email'):
                    params['login_hint'] = old['email']
                if PERMISSION not in old.get('scopes', []):
                    params['prompt'] = 'consent'
            attempt['timer'] = asyncio.get_running_loop().call_later(
                600, lambda attempt=attempt: asyncio.create_task(self.cancel(identifier, 'expired', expected=attempt)))
            return {'authorization_url': ISSUER + '/api/accounts/authorize?' + urlencode(params)}

    async def _cancel_locked(self, identifier, status='cancelled', expected=None):
        attempt = self.attempts.get(identifier)
        if attempt and (expected is None or attempt is expected):
            attempt['status'] = status
            for key in ('timer', 'close_timer'):
                if attempt.get(key):
                    attempt[key].cancel()
                    attempt[key] = None
            await self._close_attempt(attempt)

    async def cancel(self, identifier, status='cancelled', expected=None):
        async with self._attempt_lock:
            await self._cancel_locked(identifier, status, expected=expected)

    def status(self, identifier):
        attempt = self.attempts.get(identifier, {})
        return {key: attempt[key] for key in ('status', 'error') if key in attempt} or {'status': 'idle'}

    async def callback(self, identifier, attempt, request):
        # Callback URLs and provider bodies never enter logs or the returned page.
        headers = {'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer',
                   'Content-Security-Policy': "default-src 'none'; frame-ancestors 'none'"}
        if (request.host != urlsplit(attempt['redirect_uri']).netloc or attempt['status'] != 'pending'
                or time.time() > attempt['expires']
                or any(len(request.query.getall(key, [])) > 1 for key in ('state', 'code', 'client_id', 'error'))
                or not secrets.compare_digest(request.query.get('state', ''), attempt['state'])):
            return web.Response(status=400, text='Invalid or expired sign-in. Return to Pictide and try again.', headers=headers)
        attempt['status'] = 'exchanging'  # Consume once before any awaits.
        try:
            if request.query.get('error'):
                raise ValidationError('ChatGPT sign-in was cancelled or declined.')
            client_id = request.query.get('client_id', attempt['client_id'])
            if not client_id or client_id == 'dynamic_agent_client' or len(client_id) > 256:
                raise ValidationError('ChatGPT registration did not complete.')
            if attempt['client_id'] and client_id != attempt['client_id']:
                raise ValidationError('ChatGPT registration changed. Start a new connection.')
            code = request.query.get('code')
            if not code or len(code) > 8192:
                raise ValidationError('ChatGPT authorization code is missing or invalid.')
            status, tokens = await self.request('POST', TOKEN_URL, data={
                'grant_type': 'authorization_code', 'client_id': client_id, 'code': code,
                'code_verifier': attempt['verifier'], 'redirect_uri': attempt['redirect_uri'], 'resource': RESOURCE})
            if status != 200:
                raise remote_error(status, tokens)
            identity = await self.validate_identity(tokens.get('id_token', ''), client_id, attempt['nonce'])
            if attempt['subject'] and identity['sub'] != attempt['subject']:
                raise ValidationError('A different ChatGPT account signed in. Add a separate LLM API instead.')
            record = self.token_record(tokens)
            record.update(client_id=client_id, subject=identity['sub'], email=identity.get('email', ''), issuer=ISSUER)
            async with self.credentials.transaction() as document:
                if attempt['status'] != 'exchanging':
                    raise ConflictError('ChatGPT sign-in was cancelled.')
                record['welcomed'] = document['accounts'].get(identifier, {}).get('welcomed', False)
                # Invalidate preparations before exposing the newly authenticated session.
                await self.on_connected(identifier)
                if attempt['status'] != 'exchanging':
                    raise ConflictError('ChatGPT sign-in was cancelled.')
                document['accounts'][identifier] = record
                self.credentials.write(document)
            attempt['status'] = 'connected'
            message = 'Connected. Return to Pictide to select a model. / 已连接，请返回 Pictide 选择模型。'
        except (ValidationError, ConflictError, ValueError, KeyError, TypeError, AttributeError, OSError, jwt.PyJWTError) as error:
            if attempt['status'] == 'exchanging':
                attempt['status'] = 'cancelled' if request.query.get('error') == 'access_denied' else 'failed'
                attempt['error'] = str(error) if isinstance(error, ValidationError) else 'ChatGPT sign-in could not be verified. Please sign in again.'
            message = 'Sign-in failed. Return to Pictide and try again. / 登录失败，请返回 Pictide 重试。'
        finally:
            if attempt.get('timer'):
                attempt['timer'].cancel()
                attempt['timer'] = None
            attempt['close_timer'] = asyncio.get_running_loop().call_later(
                .2, lambda: asyncio.create_task(self._close_attempt(attempt)))
        return web.Response(text=message, headers=headers)

    async def _close_attempt(self, attempt):
        if attempt.get('runner'):
            runner, attempt['runner'] = attempt['runner'], None
            await runner.cleanup()
        for key in ('state', 'nonce', 'verifier'):
            attempt.pop(key, None)

    async def validate_identity(self, token, client_id, nonce):
        status, jwks = await self.request('GET', ISSUER + '/.well-known/jwks.json')
        if status != 200:
            raise remote_error(status, jwks)
        header = jwt.get_unverified_header(token)
        if header.get('alg') != 'RS256':
            raise ValidationError('Unsupported ChatGPT identity signature.')
        raw_keys = jwks.get('keys') if isinstance(jwks, dict) else None
        if not isinstance(raw_keys, list):
            raise ValidationError('ChatGPT identity signing key is unavailable.')
        keys = [key for key in raw_keys if isinstance(key, dict) and key.get('kid') == header.get('kid') and key.get('kty') == 'RSA']
        if len(keys) != 1:
            raise ValidationError('ChatGPT identity signing key is unavailable.')
        identity = jwt.decode(token, jwt.PyJWK(keys[0]).key, algorithms=['RS256'], audience=client_id,
                              issuer=ISSUER, options={'require': ['iss', 'sub', 'aud', 'exp', 'nonce']})
        if (identity.get('azp', client_id) != client_id or
                isinstance(identity['aud'], list) and len(identity['aud']) > 1 and identity.get('azp') != client_id):
            raise ValidationError('ChatGPT identity has a different authorized client.')
        if not isinstance(identity['sub'], str) or not identity['sub'] or identity.get('nonce') != nonce:
            raise ValidationError('ChatGPT identity did not match the sign-in attempt.')
        if not isinstance(identity.get('email', ''), str):
            identity['email'] = ''
        return identity

    @staticmethod
    def token_record(tokens, previous=None):
        record = dict(previous or {})
        if not isinstance(tokens, dict) or not isinstance(tokens.get('access_token'), str) or not tokens['access_token']:
            raise ValidationError('ChatGPT returned invalid credentials.')
        if not isinstance(tokens.get('token_type'), str) or tokens['token_type'].lower() != 'bearer':
            raise ValidationError('Unsupported ChatGPT token type.')
        if any(not isinstance(tokens[key], str) or len(tokens[key]) > 65536
               for key in ('access_token', 'refresh_token', 'id_token', 'scope') if key in tokens):
            raise ValidationError('ChatGPT returned invalid credentials.')
        expires = tokens.get('expires_in')
        if isinstance(expires, bool) or not isinstance(expires, (float, int)) or not 0 < expires <= 365 * 86400:
            raise ValidationError('ChatGPT returned invalid token expiry.')
        record.update({key: tokens[key] for key in ('access_token', 'refresh_token', 'id_token') if tokens.get(key)})
        record['expires_at'] = time.time() + expires
        record['scopes'] = tokens['scope'].split() if 'scope' in tokens else record.get('scopes', [])
        return record

    async def access_token(self, identifier):
        async with self.credentials.transaction() as document:
            record = document['accounts'].get(identifier, {})
            if not record.get('access_token'):
                raise ValidationError('Sign in to ChatGPT in LLM API settings.')
            if record.get('expires_at', 0) <= time.time() + 60:
                if not record.get('refresh_token'):
                    raise ValidationError('ChatGPT sign-in expired. Sign in again.')
                status, tokens = await self.request('POST', TOKEN_URL, data={'grant_type': 'refresh_token',
                    'client_id': record['client_id'], 'refresh_token': record['refresh_token'], 'resource': RESOURCE})
                if status != 200:
                    error = tokens.get('error') if isinstance(tokens, dict) else ''
                    if isinstance(error, dict):
                        error = error.get('code')
                    if isinstance(error, str) and error in TERMINAL_REFRESH:
                        for key in ('access_token', 'refresh_token', 'id_token'):
                            record.pop(key, None)
                        self.credentials.write(document)
                    raise remote_error(status, tokens)
                record = self.token_record(tokens, record)
                document['accounts'][identifier] = record
                self.credentials.write(document)
            if PERMISSION not in record.get('scopes', []):
                raise ValidationError('ChatGPT plan usage is not enabled. Authorize it in LLM API settings.')
            return record['access_token']

    async def models(self, identifier):
        token = await self.access_token(identifier)
        status, data = await self.request('GET', RESOURCE + '/models', headers={'Authorization': 'Bearer ' + token})
        if status != 200:
            raise remote_error(status, data)
        rows = data.get('models') if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise ValidationError('ChatGPT returned an invalid model list.')
        return [{'value': row['slug'], 'label': row.get('display_name', row['slug'])}
                for row in rows if isinstance(row, dict) and row.get('visibility') == 'list' and isinstance(row.get('slug'), str)]

    async def disconnect(self, identifier):
        await self.cancel(identifier)
        confirmed = True
        async with self.credentials.transaction() as document:
            record = document['accounts'].get(identifier, {})
            if record.get('refresh_token'):
                try:
                    status, metadata = await self.request('GET', ISSUER + '/.well-known/openid-configuration')
                    url = metadata.get('revocation_endpoint', '') if isinstance(metadata, dict) else ''
                    if status != 200 or not isinstance(url, str) or not url.startswith(ISSUER + '/'):
                        raise ValidationError('Revocation endpoint unavailable.')
                    for delay in (0, .5):
                        if delay:
                            await asyncio.sleep(delay)
                        status, _ = await self.request('POST', url, data={'token': record['refresh_token'],
                            'token_type_hint': 'refresh_token', 'client_id': record['client_id']})
                        if status == 200 or status < 500:
                            break
                    confirmed = status == 200
                except ValidationError:
                    confirmed = False
            for key in ('access_token', 'refresh_token', 'id_token'):
                record.pop(key, None)
            self.credentials.write(document)
        return confirmed

    async def welcome(self, identifier):
        async with self.credentials.transaction() as document:
            record = document['accounts'].get(identifier)
            if record:
                record['welcomed'] = True
                self.credentials.write(document)

    async def render(self, config, instructions, data):
        token = await self.access_token(config['id'])
        if not config.get('model'):
            raise ValidationError('Choose a ChatGPT model in LLM API settings.')
        payload = {'model': config['model'], 'instructions': instructions,
                   'input': [{'role': 'user', 'content': json.dumps(data, ensure_ascii=False)}],
                   'store': False, 'stream': True, 'text': {'format': {
                       'type': 'json_schema', 'name': 'image_prompts', 'strict': True,
                       'schema': {'type': 'object', 'properties': {
                           'positive': {'type': 'string'}, 'negative': {'type': 'string'}},
                           'required': ['positive', 'negative'], 'additionalProperties': False}}}}
        url = RESOURCE + '/responses'
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=120)) as session:
                async with session.post(url, json=payload, headers={'Authorization': 'Bearer ' + token},
                                        proxy=proxy_for_url(url), ssl=tls_context(), allow_redirects=False) as response:
                    if response.status != 200:
                        raw = await response.content.read(65536)
                        try:
                            error = json.loads(raw)
                        except ValueError:
                            error = {}
                        raise remote_error(response.status, error, response.headers.get('x-request-id', ''))
                    return await read_response(response.content, response.headers.get('x-request-id', ''))
        except (aiohttp.ClientError, asyncio.TimeoutError):
            raise ValidationError('ChatGPT request was interrupted. Retry explicitly; no image was submitted.') from None

    async def close(self):
        for identifier in list(self.attempts):
            await self.cancel(identifier)


async def read_response(content, request_id=''):
    """Bound SSE input and accept only a terminal completed response."""
    buffer, size, lines = b'', 0, []
    completed_parts = {}

    def retain_text(output_index, content_index, text):
        if (type(output_index) is not int or type(content_index) is not int
                or not 0 <= output_index <= 2048 or not 0 <= content_index <= 2048 or not isinstance(text, str)):
            raise ValidationError('ChatGPT returned invalid prompt data.')
        completed_parts[output_index, content_index] = text

    async for chunk in content.iter_chunked(16384):
        size += len(chunk)
        if size > 2 * 1024 * 1024:
            raise ValidationError('ChatGPT response is too large.')
        buffer += chunk
        while b'\n' in buffer:
            line, buffer = buffer.split(b'\n', 1)
            line = line.rstrip(b'\r')
            if line.startswith(b'data:'):
                lines.append(line[5:].lstrip())
            if line or not lines:
                continue
            raw, lines = b'\n'.join(lines), []
            if raw == b'[DONE]':
                continue
            try:
                event = json.loads(raw)
                kind = event.get('type')
                if kind in ('response.failed', 'response.incomplete', 'error'):
                    raise remote_error(200, event.get('response', event), request_id)
                if kind == 'response.output_text.done':
                    retain_text(event['output_index'], event['content_index'], event['text'])
                elif kind == 'response.content_part.done' and event.get('part', {}).get('type') == 'output_text':
                    retain_text(event['output_index'], event['content_index'], event['part']['text'])
                elif kind == 'response.output_item.done' and event.get('item', {}).get('type') == 'message':
                    for index, part in enumerate(event['item'].get('content', [])):
                        if part.get('type') == 'output_text':
                            retain_text(event['output_index'], index, part['text'])
                elif kind == 'response.completed':
                    response = event['response']
                    if response.get('status') != 'completed':
                        raise ValidationError('ChatGPT did not complete the prompt.')
                    text = ''.join(part['text'] for item in response.get('output', [])
                                   if item.get('type') == 'message' for part in item.get('content', [])
                                   if part.get('type') == 'output_text')
                    # Stateless streams may omit output from the terminal response.
                    if not text:
                        text = ''.join(completed_parts[key] for key in sorted(completed_parts))
                    if not text:
                        raise ValidationError('ChatGPT completed without prompt text.')
                    try:
                        return json.loads(text)
                    except ValueError:
                        raise ValidationError('ChatGPT returned invalid prompt JSON.') from None
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                if isinstance(error, ValidationError):
                    raise
                raise ValidationError('ChatGPT returned invalid prompt data.') from None
    raise ValidationError('ChatGPT stream ended before completion. Retry explicitly.')
