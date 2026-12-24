import asyncio
import json

import httpx

import checkin
from utils.config import AccountConfig, AppConfig, load_accounts_config


def test_token_and_refresh_cookie_configurations(monkeypatch):
	monkeypatch.setenv(
		'ANYROUTER_ACCOUNTS',
		json.dumps(
			[
				{'name': 'token', 'token': 'pat_test'},
				{'name': 'refresh', 'cookies': {'new_api_refresh': 'refresh_test'}},
			]
		),
	)
	accounts = load_accounts_config()
	assert accounts is not None
	assert accounts[0].has_access_token() and accounts[0].api_user is None
	assert accounts[1].new_api_refresh == 'refresh_test'


def test_token_checkin_uses_waf_cookie_and_new_api(monkeypatch):
	monkeypatch.delenv('PROVIDERS', raising=False)
	account = AccountConfig(cookies=None, token='pat_test', name='token-account')
	seen: list[tuple[str, str, str]] = []

	async def fake_waf(*args, **kwargs):
		return {'acw_sc__v2': 'waf'}

	def respond(request: httpx.Request):
		seen.append((request.method, request.url.path, request.headers.get('cookie', '')))
		assert request.headers['Authorization'] == 'Bearer pat_test'
		assert 'acw_sc__v2=waf' in request.headers.get('cookie', '')
		if request.url.path == '/api/user/self':
			return httpx.Response(200, json={'success': True, 'data': {'quota': 500000, 'used_quota': 0}})
		if request.url.path == '/api/user/checkin' and request.method == 'GET':
			return httpx.Response(200, json={'success': True, 'data': {'enabled': True, 'stats': {'checked_in_today': False}}})
		if request.url.path == '/api/user/checkin' and request.method == 'POST':
			return httpx.Response(
				200,
				json={'success': True, 'data': {'checkin_date': '2026-12-23', 'quota_awarded': 500000}},
			)
		raise AssertionError(f'unexpected request: {request.method} {request.url}')

	client = httpx.Client(transport=httpx.MockTransport(respond))
	monkeypatch.setattr(checkin.httpx, 'Client', lambda **kwargs: client)
	monkeypatch.setattr(checkin, 'prepare_cookies', fake_waf)

	success, before, after = asyncio.run(checkin.check_in_account(account, 0, AppConfig.load_from_env()))

	assert success
	assert before and after and after['new_api_checkin'].state == 'awarded'
	assert [path for _, path, _ in seen] == ['/api/user/self', '/api/user/checkin', '/api/user/checkin', '/api/user/self']


def test_new_api_already_checked_has_explicit_status(monkeypatch):
	monkeypatch.delenv('PROVIDERS', raising=False)
	account = AccountConfig(cookies=None, token='pat_test', name='already')

	def respond(request: httpx.Request):
		assert request.headers['Authorization'] == 'Bearer pat_test'
		if request.url.path == '/api/user/self':
			return httpx.Response(200, json={'success': True, 'data': {'quota': 500000, 'used_quota': 0}})
		return httpx.Response(
			200,
			json={'success': True, 'data': {'enabled': True, 'stats': {'checked_in_today': True}}},
		)

	client = httpx.Client(transport=httpx.MockTransport(respond))
	monkeypatch.setattr(checkin.httpx, 'Client', lambda **kwargs: client)
	async def fake_waf(*args, **kwargs):
		return {}

	monkeypatch.setattr(checkin, 'prepare_cookies', fake_waf)

	success, _, after = asyncio.run(checkin.check_in_account(account, 0, AppConfig.load_from_env()))

	assert success
	assert after['check_in_status'] == '今日已签到'


def test_custom_new_api_provider_accepts_bearer_cookie(monkeypatch):
	provider = AppConfig.load_from_env().providers['anyrouter']
	provider = type(provider)(
		name='custom',
		domain='https://custom.example.com',
		sign_in_path='/api/user/checkin',
		user_info_path='/api/user/self',
		api_user_key='new-api-user',
	)
	account = AccountConfig(cookies={'authorization': 'cookie-token'}, provider='custom', name='custom')
	seen: list[str] = []

	def respond(request: httpx.Request):
		seen.append(request.url.path)
		assert request.headers['Authorization'] == 'Bearer cookie-token'
		if request.url.path == '/api/user/self':
			return httpx.Response(200, json={'success': True, 'data': {'quota': 500000, 'used_quota': 0}})
		if request.method == 'GET':
			return httpx.Response(200, json={'success': True, 'data': {'enabled': True, 'stats': {'checked_in_today': True}}})
		raise AssertionError('already checked account must not submit')

	client = httpx.Client(transport=httpx.MockTransport(respond))
	monkeypatch.setattr(checkin.httpx, 'Client', lambda **kwargs: client)

	success, _, after = asyncio.run(checkin.check_in_account(account, 0, AppConfig(providers={'custom': provider})))

	assert success
	assert after['check_in_status'] == '今日已签到'
	assert seen == ['/api/user/self', '/api/user/checkin']


def test_agentrouter_static_cookie_cannot_claim_success(monkeypatch):
	monkeypatch.delenv('PROVIDERS', raising=False)
	account = AccountConfig(cookies={'session': 'stale'}, provider='agentrouter', name='agent')

	success, _, after = asyncio.run(checkin.check_in_account(account, 0, AppConfig.load_from_env()))

	assert not success
	assert '静态 Cookie' in after['error']


def test_bearer_cookie_alias_is_not_supported():
	assert checkin.get_bearer_cookie({'Bearer': 'legacy-token'}) is None
	assert checkin.get_bearer_cookie({'authorization': 'token'}) == 'token'
