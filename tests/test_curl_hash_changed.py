import hashlib
import unittest
from unittest.mock import patch

import requests

from actions_trigger.script.curl_hash_changed import handle


class CurlHashChangedTestCase(unittest.TestCase):
    URL = 'https://example.com/'

    def response(self, status, content=b'content'):
        response = requests.Response()
        response.status_code = status
        response._content = content
        response.url = self.URL
        return response

    @patch('actions_trigger.script.curl_hash_changed.requests.get')
    def test_reports_change_only_once(self, get):
        get.return_value = self.response(200)
        data = {'url': self.URL, 'headers': {'Accept': 'text/plain'}}
        state = {}
        rd = handle(data, state)
        self.assertTrue(rd.ok)
        self.assertEqual(state['last_hash'], hashlib.sha256(b'content').hexdigest())
        self.assertFalse(handle(data, state).ok)
        get.assert_called_with(self.URL, headers=data['headers'], timeout=(10, 30))
        get.return_value = self.response(200, b'changed')
        self.assertTrue(handle(data, state).ok)
        self.assertEqual(state['last_hash'], hashlib.sha256(b'changed').hexdigest())

    @patch('actions_trigger.script.curl_hash_changed.requests.get')
    def test_success_statuses(self, get):
        for status in (200, 201, 204, 206, 299):
            with self.subTest(status=status):
                get.return_value = self.response(status)
                self.assertTrue(handle({'url': self.URL}, {}).ok)

    @patch('actions_trigger.script.curl_hash_changed.requests.get')
    def test_not_modified_preserves_state(self, get):
        get.return_value = self.response(304, b'ignored')
        for state in ({}, {'last_hash': 'previous', 'other': 'value'}):
            with self.subTest(state=state):
                original = state.copy()
                result = handle({'url': self.URL}, state)
                self.assertFalse(result.ok)
                self.assertIs(result.unit_data, state)
                self.assertEqual(state, original)

    @patch('actions_trigger.script.curl_hash_changed.requests.get')
    def test_unsuccessful_statuses_preserve_state(self, get):
        for status in (101, 300, 301, 302, 307, 308, 400, 401, 403, 404, 429, 500, 503):
            for state in ({}, {'last_hash': 'previous'}):
                with self.subTest(status=status, state=state):
                    get.return_value = self.response(status, b'error page')
                    original = state.copy()
                    with self.assertRaises(requests.HTTPError) as error:
                        handle({'url': self.URL}, state)
                    self.assertIs(error.exception.response, get.return_value)
                    self.assertEqual(state, original)

    @patch('actions_trigger.script.curl_hash_changed.requests.get')
    def test_network_errors_preserve_state(self, get):
        for error in (requests.ConnectionError, requests.Timeout):
            with self.subTest(error=error):
                get.side_effect = error('network failed')
                state = {'last_hash': 'previous'}
                with self.assertRaises(error):
                    handle({'url': self.URL}, state)
                self.assertEqual(state, {'last_hash': 'previous'})


if __name__ == '__main__':
    unittest.main()
