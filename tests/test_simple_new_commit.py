import unittest
from unittest.mock import patch

import requests

from actions_trigger.script.simple_new_commit import handle


class SimpleNewCommitTestCase(unittest.TestCase):
    def test_gets_branch_directly_from_configured_api(self):
        response = requests.Response()
        response.status_code = 200
        response._content = b'{"commit": {"sha": "new"}}'
        state = {'last_commit_sha': 'old'}
        with patch('actions_trigger.rest_api.api_url', return_value='https://enterprise/api/v3'), \
                patch('actions_trigger.rest_api.api_headers', return_value={}), \
                patch('actions_trigger.rest_api.requests.get', return_value=response) as get:
            self.assertTrue(handle({'repo': 'o/r', 'branch': 'main'}, state).ok)
            self.assertFalse(handle({'repo': 'o/r', 'branch': 'main'}, state).ok)
        self.assertEqual(get.call_args.args[0], 'https://enterprise/api/v3/repos/o/r/branches/main')
        self.assertEqual(state, {'last_commit_sha': 'new'})

    def test_http_failure_preserves_hash(self):
        response = requests.Response()
        response.status_code = 403
        response._content = b'{"message": "Forbidden"}'
        state = {'last_commit_sha': 'old'}
        with patch('actions_trigger.rest_api.api_headers', return_value={}), \
                patch('actions_trigger.rest_api.requests.get', return_value=response), \
                self.assertLogs(level='ERROR'), self.assertRaises(RuntimeError):
            handle({'repo': 'o/r', 'branch': 'main'}, state)
        self.assertEqual(state, {'last_commit_sha': 'old'})


if __name__ == '__main__':
    unittest.main()
