"""GitHub REST API requests with explicit status and pagination contracts."""

from __future__ import annotations

import logging
import re
from typing import Any

import requests

from .settings import api_url, repository, token
from .models import AttrDict, ResultData  # compatibility exports
from .actions_cmd import ActionsCmd, StdCmd  # compatibility exports


AUTH_SCHEMES = ('bearer ', 'token ', 'basic ')


def authorization_header(raw: str) -> str:
    """Build the ``Authorization`` value from a stored token.

    The scheme is mandatory - a bare value is answered with
    ``401 Requires authentication`` - but secrets are often stored with the
    scheme already in them (``Bearer ghp_...``), so it is not added twice.
    """
    value = raw.strip()
    if value.lower().startswith(AUTH_SCHEMES):
        logging.debug('the configured token already carries an auth scheme')
        return value
    return f'Bearer {value}'


def api_headers() -> dict[str, str]:
    """Request headers for an authenticated GitHub API call."""
    return {
        'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
        'Authorization': authorization_header(token()),
    }


def _url(path: str) -> str:
    return f'{api_url()}/{path.lstrip("/")}'


_VARIABLE_NAME_INVALID = re.compile(r'[^0-9A-Za-z_]')


def variable_name(name: str) -> str:
    """Turn ``name`` into a legal Actions variable name.

    GitHub only allows alphanumerics and underscores, and the name must not start
    with a digit: ``dsh-workspace-migrate`` becomes ``DSH_WORKSPACE_MIGRATE``.
    """
    cleaned = _VARIABLE_NAME_INVALID.sub('_', name)
    if not cleaned or cleaned[0].isdigit():
        cleaned = f'_{cleaned}'
    return cleaned


def get_actions_value() -> list[dict[str, Any]]:
    return repo_values(repository())


def update_values(name: str, value: str) -> None:
    update_repo_value(repository(), variable_name(name), value)


def create_value(name: str) -> None:
    create_repo_value(repository(), variable_name(name))


class ApiError(RuntimeError):
    """Raised when the REST API answers with an unexpected status."""

    def __init__(self, what: str, response: requests.Response):
        message = ''
        try:
            payload = response.json()
            message = payload.get('message', '') if isinstance(payload, dict) else response.text[:200]
        except ValueError:
            message = response.text[:200]
        super().__init__(f'{what} failed with {response.status_code}: {message or response.text[:200]!r}')
        self.status = response.status_code
        self.response = response
        self.url = response.url


def _expect(response: requests.Response, what: str, *codes: int) -> None:
    """Raise :class:`ApiError` and annotate the failure unless the status is expected."""
    if response.status_code in codes:
        return
    error = ApiError(what, response)
    logging.error(error)
    ActionsCmd.error(str(error))
    raise error


REQUEST_TIMEOUT = (10, 30)


def request(method: str, path: str, **kwargs: Any) -> requests.Response:
    """Send an authenticated request with bounded connection and read waits.

    Writes are never automatically retried: dispatch is not idempotent.
    """
    url = path if path.startswith(('https://', 'http://')) else _url(path)
    kwargs.setdefault('headers', api_headers())
    kwargs.setdefault('timeout', REQUEST_TIMEOUT)
    return getattr(requests, method.lower())(url, **kwargs)


def _next_page(response: requests.Response) -> str | None:
    return response.links.get('next', {}).get('url')


def _list(path: str, what: str) -> list[dict[str, Any]]:
    url: str | None = _url(path)
    params = {'per_page': 100}
    result = []
    while url:
        response = request('get', url, params=params)
        _expect(response, what, 200)
        result.extend(response.json())
        url = _next_page(response)
        params = None
    return result


# https://docs.github.com/rest/actions/variables?apiVersion=2022-11-28#list-repository-variables
def repo_value(repo: str, name: str) -> str:
    r = request('get', _url(f'repos/{repo}/actions/variables/{name}'))
    _expect(r, f'get variable {name} of {repo}', 200)
    return r.json()['value']


def repo_values(repo: str) -> list[dict[str, Any]]:
    """Every variable of ``repo``, following pagination."""
    url: str | None = _url(f'repos/{repo}/actions/variables')
    params: dict[str, int] | None = {'per_page': 100}
    variables: list[dict[str, Any]] = []
    while url:
        r = request('get', url, params=params)
        _expect(r, f'list variables of {repo}', 200)
        variables.extend(r.json().get('variables') or [])
        url = _next_page(r)
        params = None  # the next page url already carries the query
    logging.info(f'variables of {repo}:\n{[x["name"] for x in variables]}')
    return variables


def create_repo_value(repo: str, name: str) -> None:
    r = request('post', _url(f'repos/{repo}/actions/variables'),
                      json={'name': name, 'value': 'null'})
    if r.status_code == 409:  # the variable already exists, nothing to create
        logging.debug(f'variable {name} of {repo} already exists')
        return
    _expect(r, f'create variable {name} of {repo}', 200, 201, 204)
    logging.info(f'create value for {repo}: {name}#{r.status_code}')


def update_repo_value(repo: str, name: str, value: str) -> None:
    r = request('patch', _url(f'repos/{repo}/actions/variables/{name}'),
                       json={'name': name, 'value': value})
    _expect(r, f'update variable {name} of {repo}', 200, 204)
    logging.info(f'update value for {repo}: {name}#{r.status_code}')


# https://docs.github.com/rest/releases/releases?apiVersion=2022-11-28#list-releases
def list_releases(repo: str) -> list[dict[str, Any]]:
    return _list(f'repos/{repo}/releases', f'list releases of {repo}')


def get_release_by_tag(repo: str, tag: str) -> dict[str, Any] | None:
    r = request('get', _url(f'repos/{repo}/releases/tags/{tag}'))
    if r.status_code == 404:
        return None
    _expect(r, f'get release {tag} of {repo}', 200)
    return r.json()


def list_tags(repo: str) -> list[dict[str, Any]]:
    return _list(f'repos/{repo}/tags', f'list tags of {repo}')


# https://docs.github.com/rest/repos/contents?apiVersion=2022-11-28#get-repository-content
def list_contents(repo: str, path: str = '', ref: str | None = None) -> list[dict[str, Any]] | None:
    """List the entries of a directory at ``ref`` (a file yields a single entry).

    Returns ``None`` when the path does not exist in that ref.
    """
    sub_path = path.strip('/')
    r = request('get', _url(f'repos/{repo}/contents{f"/{sub_path}" if sub_path else ""}'),
                     params={'ref': ref} if ref else None)
    if r.status_code == 404:
        logging.warning(f'{repo}#{ref or "default"}:{sub_path or "/"} not found')
        return None
    _expect(r, f'get resource of {repo}', 200)
    json_data = r.json()
    return json_data if isinstance(json_data, list) else [json_data]


# https://docs.github.com/rest/actions/workflow-runs?apiVersion=2022-11-28#delete-a-workflow-run
def delete_workflow_run(repo: str, run_id: int) -> bool:
    """Delete one workflow run; ``True`` when it was deleted by this call."""
    r = request('delete', _url(f'repos/{repo}/actions/runs/{run_id}'))
    if r.status_code == 204:
        logging.info(f'deleted run {run_id} of {repo}')
        return True
    if r.status_code == 404:
        logging.warning(f'run {run_id} of {repo} not found, keep going')
        return False
    _expect(r, f'delete run {run_id} of {repo}', 204)
    return False


# https://docs.github.com/rest/actions/workflow-runs?apiVersion=2022-11-28#get-a-workflow-run
def get_workflow_run(repo: str, run_id: int) -> dict[str, Any] | None:
    r = request('get', _url(f'repos/{repo}/actions/runs/{run_id}'))
    if r.status_code == 404:
        return None
    _expect(r, f'get resource of {repo}', 200)
    return r.json()


def dispatch_workflow(repo: str, workflow: str, branch: str,
                      inputs: dict[str, Any] | None = None) -> None:
    payload = {'ref': branch}
    if inputs is not None:
        if not isinstance(inputs, dict):
            raise ValueError('workflow_dispatch args must be a dictionary')
        payload['inputs'] = inputs
    r = request('post', f'repos/{repo}/actions/workflows/{workflow}/dispatches', json=payload)
    _expect(r, f'dispatch workflow {workflow} of {repo}', 204)


def get_branch(repo: str, branch: str) -> dict[str, Any]:
    r = request('get', f'repos/{repo}/branches/{branch}')
    _expect(r, f'get branch {branch} of {repo}', 200)
    return r.json()
