import json
import unittest
from unittest import mock

import requests

from actions_trigger import rest_api


def response(status: int, payload=None, headers=None) -> requests.Response:
    r = requests.Response()
    r.status_code = status
    r._content = json.dumps(payload).encode() if payload is not None else b''
    r.headers.update(headers or {})
    return r


class RepoValuesTestCase(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(rest_api, 'api_headers', return_value={})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_follows_pagination(self):
        first = response(200, {'variables': [{'name': 'A', 'value': '1'}]},
                         {'Link': '<https://api.github.com/x?page=2>; rel="next", <...>; rel="last"'})
        second = response(200, {'variables': [{'name': 'B', 'value': '2'}]})

        with mock.patch.object(rest_api.requests, 'get', side_effect=[first, second]) as get:
            variables = rest_api.repo_values('o/r')

        self.assertEqual([x['name'] for x in variables], ['A', 'B'])
        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args_list[0].kwargs['params'], {'per_page': 100})
        self.assertIsNone(get.call_args_list[1].kwargs['params'])

    def test_missing_variables_key_is_tolerated(self):
        with mock.patch.object(rest_api.requests, 'get', return_value=response(200, {})):
            self.assertEqual(rest_api.repo_values('o/r'), [])

    def test_error_raises_and_annotates(self):
        with mock.patch.object(rest_api.requests, 'get',
                              return_value=response(401, {'message': 'Requires authentication'})), \
                mock.patch.object(rest_api.ActionsCmd, 'error') as error:
            with self.assertRaises(rest_api.ApiError) as ctx:
                rest_api.repo_values('o/r')

        self.assertEqual(ctx.exception.status, 401)
        self.assertIn('Requires authentication', str(ctx.exception))
        error.assert_called_once()


class CreateValueTestCase(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(rest_api, 'api_headers', return_value={})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_created(self):
        with mock.patch.object(rest_api.requests, 'post', return_value=response(201, {})):
            rest_api.create_value('A')  # must not raise

    def test_existing_variable_is_not_an_error(self):
        with mock.patch.object(rest_api.requests, 'post',
                               return_value=response(409, {'message': 'Variable already exists'})):
            rest_api.create_value('A')  # 409 means it is already there

    def test_forbidden_is_reported(self):
        with mock.patch.object(rest_api.requests, 'post',
                               return_value=response(403, {'message': 'Resource not accessible'})), \
                mock.patch.object(rest_api.ActionsCmd, 'error'):
            with self.assertRaises(rest_api.ApiError):
                rest_api.create_value('A')


class UpdateValueTestCase(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(rest_api, 'api_headers', return_value={})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_no_content_is_success(self):
        with mock.patch.object(rest_api.requests, 'patch', return_value=response(204)):
            rest_api.update_values('A', '{}')

    def test_failure_raises(self):
        with mock.patch.object(rest_api.requests, 'patch', return_value=response(404, {'message': 'Not Found'})), \
                mock.patch.object(rest_api.ActionsCmd, 'error'):
            with self.assertRaises(rest_api.ApiError):
                rest_api.update_values('A', '{}')


class DeleteRunTestCase(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(rest_api, 'api_headers', return_value={})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_deleted(self):
        with mock.patch.object(rest_api.requests, 'delete', return_value=response(204)):
            self.assertTrue(rest_api.delete_workflow_run('o/r', 7))

    def test_already_gone(self):
        with mock.patch.object(rest_api.requests, 'delete', return_value=response(404, {'message': 'Not Found'})):
            self.assertFalse(rest_api.delete_workflow_run('o/r', 7))

    def test_forbidden(self):
        with mock.patch.object(rest_api.requests, 'delete',
                               return_value=response(403, {'message': 'Resource not accessible'})), \
                mock.patch.object(rest_api.ActionsCmd, 'error') as error:
            with self.assertRaises(rest_api.ApiError):
                rest_api.delete_workflow_run('o/r', 7)

        error.assert_called_once()


class ApiHeadersTestCase(unittest.TestCase):
    def test_token_uses_the_bearer_scheme(self):
        with mock.patch.object(rest_api, 'token', return_value='tok123'):
            headers = rest_api.api_headers()

        self.assertEqual(headers['Authorization'], 'Bearer tok123')
        self.assertEqual(headers['X-GitHub-Api-Version'], '2022-11-28')

    def test_a_stored_scheme_is_not_duplicated(self):
        for stored in ('Bearer tok123', 'bearer tok123', 'token tok123', '  Bearer tok123  '):
            with mock.patch.object(rest_api, 'token', return_value=stored):
                headers = rest_api.api_headers()
            self.assertEqual(headers['Authorization'].lower().count('bearer'), stored.lower().count('bearer'))
            self.assertTrue(headers['Authorization'].startswith(('Bearer', 'bearer', 'token')))

    def test_surrounding_whitespace_is_removed(self):
        self.assertEqual(rest_api.authorization_header('  tok123\n'), 'Bearer tok123')


class VariableNameTestCase(unittest.TestCase):
    def test_hyphens_become_underscores(self):
        self.assertEqual(rest_api.variable_name('DSH-WORKSPACE-MIGRATE'), 'DSH_WORKSPACE_MIGRATE')

    def test_legal_names_are_untouched(self):
        self.assertEqual(rest_api.variable_name('FORWARD2_SYNC'), 'FORWARD2_SYNC')

    def test_leading_digit_is_prefixed(self):
        self.assertEqual(rest_api.variable_name('2fa_check'), '_2fa_check')

    def test_storage_calls_use_the_sanitized_name(self):
        with mock.patch.object(rest_api, 'api_headers', return_value={}), \
                mock.patch.object(rest_api.requests, 'patch', return_value=response(204)) as patch, \
                mock.patch.object(rest_api, 'repository', return_value='o/r'):
            rest_api.update_values('MY-UNIT', '{}')

        self.assertTrue(patch.call_args.args[0].endswith('/actions/variables/MY_UNIT'))


class ApiContractsTestCase(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(rest_api, 'api_headers', return_value={})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_lists_follow_pagination(self):
        for method in (rest_api.list_releases, rest_api.list_tags):
            with self.subTest(method=method.__name__):
                first = response(200, [{'name': 'first'}],
                                 {'Link': '<https://api.github.com/next>; rel="next"'})
                second = response(200, [{'name': 'second'}])
                with mock.patch.object(rest_api.requests, 'get', side_effect=[first, second]) as get:
                    self.assertEqual(method('o/r'), [{'name': 'first'}, {'name': 'second'}])
                self.assertEqual(get.call_args_list[0].kwargs['timeout'], (10, 30))
                self.assertIsNone(get.call_args_list[1].kwargs['params'])

    def test_errors_are_not_missing_resources(self):
        methods = [(rest_api.list_releases, ('o/r',)), (rest_api.list_tags, ('o/r',)),
                   (rest_api.list_contents, ('o/r',)),
                   (rest_api.get_release_by_tag, ('o/r', 'tag')),
                   (rest_api.get_workflow_run, ('o/r', 1))]
        for method, args in methods:
            for status in (401, 403, 429, 500):
                with self.subTest(method=method.__name__, status=status), \
                        mock.patch.object(rest_api.requests, 'get', return_value=response(status, {})), \
                        mock.patch.object(rest_api.ActionsCmd, 'error'):
                    with self.assertRaises(rest_api.ApiError):
                        method(*args)

    def test_missing_lookups_return_none(self):
        with mock.patch.object(rest_api.requests, 'get', return_value=response(404, {})):
            self.assertIsNone(rest_api.list_contents('o/r'))
            self.assertIsNone(rest_api.get_release_by_tag('o/r', 'tag'))
            self.assertIsNone(rest_api.get_workflow_run('o/r', 1))

    def test_error_body_formats(self):
        for payload in ([], None, 'error', {'message': 'failed'}):
            with self.subTest(payload=payload):
                r = response(500, payload)
                error = rest_api.ApiError('test', r)
                self.assertEqual(error.status, 500)
                self.assertIs(error.response, r)
        r = response(502)
        r._content = b'<html>bad gateway</html>'
        self.assertIn('bad gateway', str(rest_api.ApiError('test', r)))

    def test_dispatch_uses_configured_url_json_and_timeout(self):
        with mock.patch.object(rest_api, 'api_url', return_value='https://enterprise/api/v3'), \
                mock.patch.object(rest_api.requests, 'post', return_value=response(204)) as post:
            rest_api.dispatch_workflow('o/r', 'build.yml', 'main', {'deploy': True})
        self.assertEqual(post.call_args.args[0],
                         'https://enterprise/api/v3/repos/o/r/actions/workflows/build.yml/dispatches')
        self.assertEqual(post.call_args.kwargs['json'], {'ref': 'main', 'inputs': {'deploy': True}})
        self.assertEqual(post.call_args.kwargs['timeout'], (10, 30))

    def test_dispatch_failure_is_not_retried(self):
        with mock.patch.object(rest_api.requests, 'post', return_value=response(422, {})) as post, \
                mock.patch.object(rest_api.ActionsCmd, 'error'):
            with self.assertRaises(rest_api.ApiError):
                rest_api.dispatch_workflow('o/r', 'build.yml', 'main')
        post.assert_called_once()


if __name__ == '__main__':
    unittest.main()
