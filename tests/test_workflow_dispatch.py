import unittest
from unittest.mock import patch

from actions_trigger.script.workflow_dispatch import handle
from actions_trigger import rest_api
import requests


class WorkflowDispatchTestCase(unittest.TestCase):
    def setUp(self):
        self.config = {'repo': 'owner/repo', 'id': 'build.yml', 'branch': 'main'}
        headers = patch('actions_trigger.rest_api.api_headers', return_value={})
        headers.start()
        self.addCleanup(headers.stop)
        post = patch('actions_trigger.rest_api.requests.post')
        self.post = post.start()
        response = requests.Response()
        response.status_code = 204
        self.post.return_value = response
        self.addCleanup(post.stop)

    def payload(self):
        self.post.assert_called_once()
        self.assertEqual(self.post.call_args.args[0],
                         'https://api.github.com/repos/owner/repo/actions/workflows/build.yml/dispatches')
        return self.post.call_args.kwargs['json']

    def test_without_args(self):
        self.assertTrue(handle(self.config, {}).ok)
        self.assertEqual(self.payload(), {'ref': 'main'})

    def test_with_args(self):
        inputs = {'version': 'v1.2.3', 'deploy': True, 'count': 2}
        self.config['args'] = inputs
        self.assertTrue(handle(self.config, {}).ok)
        self.assertEqual(self.payload(), {'ref': 'main', 'inputs': inputs})
        self.assertEqual(self.config['args'], inputs)

    def test_empty_args(self):
        self.config['args'] = {}
        self.assertTrue(handle(self.config, {}).ok)
        self.assertEqual(self.payload(), {'ref': 'main', 'inputs': {}})

    def test_null_args(self):
        self.config['args'] = None
        self.assertTrue(handle(self.config, {}).ok)
        self.assertEqual(self.payload(), {'ref': 'main'})

    def test_invalid_args(self):
        for inputs in ('invalid', [], 1, False):
            with self.subTest(inputs=inputs):
                self.config['args'] = inputs
                state = {'last_hash': 'previous'}
                with self.assertLogs(level='ERROR'):
                    result = handle(self.config, state)
                self.assertFalse(result.ok)
                self.assertIs(result.unit_data, state)
                self.post.assert_not_called()


class WorkflowDispatchErrorTestCase(unittest.TestCase):
    def test_http_error_reports_failure_and_preserves_state(self):
        response = requests.Response()
        response.status_code = 422
        response._content = b'{"message": "Invalid inputs"}'
        state = {'previous': 'value'}
        with patch('actions_trigger.rest_api.api_headers', return_value={}), \
                patch('actions_trigger.rest_api.requests.post', return_value=response), \
                patch.object(rest_api.ActionsCmd, 'error'), self.assertLogs(level='ERROR'):
            result = handle({'repo': 'o/r', 'id': 'build.yml', 'branch': 'main'}, state)
        self.assertFalse(result.ok)
        self.assertIs(result.unit_data, state)


if __name__ == '__main__':
    unittest.main()
