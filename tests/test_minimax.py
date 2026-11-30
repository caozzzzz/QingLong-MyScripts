import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
import urllib.error
import urllib.parse
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('minimax_entry_test', ROOT / 'MiniMax/minimax_daily.py')
entry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(entry)


def status(state=2):
    return {'base_resp': {'status_code': 0}, 'data': {'days': [
        {'is_today': True, 'day_no': 4, 'status': state, 'points': 800, 'bonus_points': 400}]}}


class MiniMaxTests(unittest.TestCase):
    def client(self, responses):
        client = Mock()
        client.SingleFlightFileLock.return_value = contextlib.nullcontext()
        auth = {'records': {'test': {'accessToken': 'mmoat_dummy', 'refreshToken': 'mmort_dummy'}}}
        client.load_json.return_value = auth
        client.get_record_from_auth.return_value = ('test', auth['records']['test'])
        client.refresh_token_if_needed.return_value = ('mmoat_dummy', False)
        client.extract_account_meta.return_value = {'userId': '123'}
        client.call_minimax_gateway.side_effect = responses
        return client

    def test_already_claimed_never_posts(self):
        client = self.client([status(3)])
        ok, report = entry.run_account(client, 'main')
        self.assertTrue(ok)
        self.assertIn('未重复领取', report)
        client.call_minimax_gateway.assert_called_once()

    def test_check_does_not_claim(self):
        client = self.client([status(2)])
        ok, report = entry.run_account(client, 'main', check=True)
        self.assertTrue(ok)
        client.call_minimax_gateway.assert_called_once()

    def test_claim_requires_readback_and_does_not_double_bonus(self):
        client = self.client([status(), {'base_resp': {'status_code': 0},
            'data': {'claim_result': 1, 'points': 800, 'bonus_points': 400}}, status(3)])
        ok, report = entry.run_account(client, 'main')
        self.assertTrue(ok)
        self.assertIn('+800', report)
        self.assertNotIn('1200', report)
        self.assertEqual(client.call_minimax_gateway.call_count, 3)
        self.assertEqual(client.call_minimax_gateway.call_args_list[1].kwargs['method'], 'POST')

    def test_accepted_but_not_confirmed_is_not_success(self):
        client = self.client([status(), {'base_resp': {'status_code': 0},
            'data': {'claim_result': 1, 'points': 800}}, status(2)])
        ok, report = entry.run_account(client, 'main')
        self.assertFalse(ok)
        self.assertIn('回读未确认', report)

    def test_unknown_or_business_failure_never_claims(self):
        for response in ({'base_resp': {'status_code': 401}}, {'base_resp': {'status_code': 0}, 'data': {'days': []}}):
            with self.subTest(response=response):
                client = self.client([response])
                with self.assertRaises(RuntimeError):
                    entry.run_account(client, 'main')
                client.call_minimax_gateway.assert_called_once()

    def load_real_client(self, directory):
        with patch.dict(os.environ, {'MINIMAX_STATE_DIR': str(directory)}):
            return entry.load_toolkit()

    def test_upstream_post_not_retried_and_timezone_sent(self):
        with tempfile.TemporaryDirectory() as temp:
            client = self.load_real_client(temp)
            error = urllib.error.HTTPError('https://test.invalid', 429, 'rate limit', {}, io.BytesIO(b'{}'))
            with patch.object(client.urllib.request, 'urlopen', side_effect=error) as request:
                with self.assertRaises(RuntimeError):
                    client.call_minimax_gateway('/minimax-cloud/api/v1/signin/claim', method='POST', body={}, token='dummy')
            request.assert_called_once()
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(request.call_args.args[0].full_url).query)
            self.assertEqual(query['timezone_id'], ['Asia/Shanghai'])

    def test_rotated_refresh_token_persisted_outside_source(self):
        with tempfile.TemporaryDirectory() as temp:
            client = self.load_real_client(temp)
            auth = {'records': {'test': {'accessToken': 'mmoat_old', 'refreshToken': 'mmort_old',
                                       'expiresAtMs': 0, 'generation': 1}}}
            client.atomic_save_json(client.get_profile_path('main'), auth)
            response = Mock()
            response.__enter__ = Mock(return_value=response)
            response.__exit__ = Mock(return_value=False)
            response.read.return_value = json.dumps({'access_token': 'mmoat_new', 'refresh_token': 'mmort_new', 'expires_in': 3600}).encode()
            with patch.object(client.urllib.request, 'urlopen', return_value=response) as request:
                token, changed = client.refresh_token_if_needed(auth, alias='main')
            self.assertTrue(changed)
            self.assertEqual(token, 'mmoat_new')
            request.assert_called_once()
            saved = client.load_json(client.get_profile_path('main'))
            self.assertEqual(saved['records']['test']['refreshToken'], 'mmort_new')
            self.assertTrue(Path(client.get_profile_path('main')).is_relative_to(Path(temp)))

    def test_login_uses_no_browser_and_does_not_claim_or_notify(self):
        client = Mock()
        client.cmd_login.return_value = 0
        with patch.object(entry, 'load_toolkit', return_value=client), patch.object(entry, 'run_account') as run:
            self.assertEqual(entry.main(['--login', 'main']), 0)
        client.cmd_login.assert_called_once_with(['main', '--no-browser'])
        run.assert_not_called()


if __name__ == '__main__':
    unittest.main()
