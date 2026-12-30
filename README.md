# ActionsTrigger

Personal GitHub Actions trigger & upstream event subscriber.

Poll upstream repositories on a schedule and dispatch GitHub Actions workflows when
something changed upstream. A **unit** couples a *condition* ("did the upstream
change?") with one or more *actions* ("dispatch these workflows"), and keeps its
state in the repository's Actions variables, so no database is needed.

* runs from a GitHub Actions schedule (every 30 minutes by default)
* unit definitions live in plain yaml and can be pulled from a release or a branch
* conditions/actions are small modules that can be added without touching the core
* per-unit state is a single Actions variable named after the unit id
* annotations (`::notice::`, `::warning::`, `::error::`) show up in the Actions UI

## How it works

```
config/*.yaml ──► for every unit ──► condition.handle(condition_args, state)
                        │                       │ ok?
                        │                       ├─ no  ──► ::notice::#UNIT skipped
                        │                       └─ yes ──► actions[].handle(action_args, state)
                        └──► state changed? ──► update the UNIT Actions variable
```

The state is read from the Actions variable `UNIT_ID` before the condition runs and
is written back only when it actually changed, so one run costs at most one write
per changed unit.

## Requirements

* Python >= 3.14
* [uv](https://docs.astral.sh/uv/)

## Install & develop

```pwsh
uv sync                                  # create .venv and install the package (editable)
uv run python -m unittest discover -s tests -v
```

## Quick start

```pwsh
Copy-Item .env.example .env              # fill in ACTIONS_TRIGGER_REPO / ACTIONS_TRIGGER_TOKEN
Copy-Item config.example.yaml config/units.yaml
uv run actions_trigger-ext-config        # optional: pull the configs from GitHub
uv run actions_trigger                   # or: uv run python -m actions_trigger
```

## Structure

```
|--- src/actions_trigger            <- the package (installed via `uv sync`)
|   |--- __init__.py                <- __version__
|   |--- __main__.py                <- `python -m actions_trigger`
|   |--- main.py                    <- unit loop, console script `actions_trigger`
|   |--- rest_api.py                <- GitHub REST helpers, ResultData, ActionsCmd, AttrDict
|   |--- settings.py                <- env var / .env settings
|   |--- external_config.py         <- config downloader, console script `actions_trigger-ext-config`
|   |--- duplicate_runs.py          <- duplicate run pruning, console script `actions_trigger-prune`
|   |--- script/                    <- handlers referenced by name from the configs
|--- config                         <- unit definitions (yaml), scanned at runtime, git-ignored
|--- config.example.yaml            <- example unit file
|--- .env.example                   <- example settings
|--- tests
```

`config/` is deliberately not tracked by this repository: it is usually a checkout
of the `config` branch, or the result of `actions_trigger-ext-config`.

## Settings

Nothing is validated at import time; a missing setting raises
`MissingSettingError` when the value is first used (`actions_trigger` exits with
code 2). Values are read from the environment first, then from `.env`
(`ACTIONS_TRIGGER_ENV_FILE`, existing variables always win).

| Variable                        | Fallback                   | Default                  | Meaning                                                        |
|---------------------------------|----------------------------|--------------------------|----------------------------------------------------------------|
| `ACTIONS_TRIGGER_REPO`          | `GITHUB_REPOSITORY`        | – (required)             | Repository whose Actions variables hold the unit state         |
| `ACTIONS_TRIGGER_TOKEN`         | `GITHUB_TOKEN`, `GH_TOKEN` | – (required)             | Token for the REST API                                         |
| `ACTIONS_TRIGGER_API_URL`       | `GITHUB_API_URL`           | `https://api.github.com` | REST base URL, used by `rest_api`                              |
| `ACTIONS_TRIGGER_CONFIG_DIR`    | –                          | `config`                 | Directory scanned for unit definitions                         |
| `ACTIONS_TRIGGER_DEBUG`         | `_DEBUG` file              | off                      | Verbose logging (`1`/`true`/`yes`/`on`)                        |
| `ACTIONS_TRIGGER_ENV_FILE`      | –                          | `.env`                   | Alternative dotenv file                                        |
| `ACTIONS_TRIGGER_CONFIG_SOURCE` | –                          | `release`                | `release` or `branch`, see [External config](#external-config) |
| `ACTIONS_TRIGGER_CONFIG_TAG`    | –                          | `store-config`           | Release tag for `source=release`                               |
| `ACTIONS_TRIGGER_CONFIG_BRANCH` | –                          | `config`                 | Branch for `source=branch`                                     |
| `ACTIONS_TRIGGER_CONFIG_PATH`   | –                          | branch root              | Directory inside the branch                                    |
| `ACTIONS_TRIGGER_PRUNE_EVENT`   | `GITHUB_EVENT_NAME`        | –                        | Event used for duplicate pruning; only `schedule` prunes       |

The token needs *Variables: read/write* on `ACTIONS_TRIGGER_REPO`, read access to
the watched releases/contents, and *Actions: write* to dispatch workflows. Store
it either bare or with its scheme (`Bearer ghp_...`); the scheme is mandatory on
the wire and is added when missing, never duplicated.

## Unit definitions

Every file in the config directory is parsed as YAML and must be a mapping of
unit id to unit definition:

```yaml
unique_id:
  type: simple
  condition:
    name: simple_new_commit
    repo: owner/upstream
    branch: main
  actions:
    - name: workflow_dispatch
      repo: owner/fork
      branch: sync
      id: sync.yml
    - name: workflow_dispatch
      repo: owner/mirror
      branch: main
      id: mirror.yaml
```

| Key         | Meaning                                                                |
|-------------|------------------------------------------------------------------------|
| `<unit id>` | mapping key; upper-cased in logs and used as the Actions variable name |
| `type`      | unit handler, currently only `simple`                                  |
| `condition` | mapping whose `name` is a module in `script/`                          |
| `actions`   | list of action mappings, each with a `name` of a module in `script/`   |
| `action`    | legacy single action mapping; ignored when `actions` is present        |

Remaining keys of `condition` / `actions[i]` are passed to that handler verbatim.

Behavior worth knowing:

* conditions get a *copy* of the stored state and may mutate it; all state
  changes (from the condition and all actions) are persisted together once
* actions run **in order**, each receiving the same state; a failing action (`ok=False`) is reported as
  `::warning::#UNIT action <name> failed` and does
  not stop the remaining ones
* the summary annotation is `::notice::#UNIT executed 2/3 action(s)` or
  `::notice::#UNIT skipped`
* a unit that is not known yet gets its Actions variable created with the value
  `null`, which means "empty state"
* files are processed in sorted order; an empty file only warns, a unit without
  `type` or with an unknown `type` is reported and skipped
* a unit that raises is reported as `::error::#UNIT failed: <error>` and the
  remaining units still run; it does not fail the job, but nothing is pruned,
  because an incomplete unit set would produce a meaningless key-information hash
* exit codes: `0` success or one or more units failed, `1` the config directory
  is missing or the API rejected a call, `2` missing settings

## Handlers

A handler is a module in `src/actions_trigger/script/` exposing
`handle(args, unit_data) -> ResultData`. Conditions and actions are
interchangeable - any handler can be used in either position.

### Conditions

| `name`               | Args                                        | True when                                      | State written     |
|----------------------|---------------------------------------------|------------------------------------------------|-------------------|
| `simple_new_commit`  | `repo`, `branch`                            | head commit sha differs from the stored one    | `last_commit_sha` |
| `simple_new_tag`     | `repo`                                      | newest tag differs from the stored one         | `last_tag`        |
| `simple_new_release` | `repo`, `allow_prerelease` (must be `true`) | newest release tag differs from the stored one | `last_tag`        |
| `curl_hash_changed`  | `url`, optional `headers`                   | sha256 of a 2xx response body differs from the stored one | `last_hash`       |
| `basic_condition`    | –                                           | always                                         | –                 |

### Actions

| `name`              | Args                                   | Effect                                                |
|---------------------|----------------------------------------|-------------------------------------------------------|
| `workflow_dispatch` | `repo`, `id` (workflow file), `branch`, optional `args` dictionary | creates a `workflow_dispatch` event with `args` as workflow inputs |
| `echo`              | `content`                              | prints the content (useful to test a new unit)        |
| `basic_action`      | –                                      | does nothing                                          |

For example, pass workflow inputs using an optional `args` dictionary:

```yaml
- name: workflow_dispatch
  repo: owner/repo
  id: build.yml
  branch: main
  args:
    version: v1.2.3
    deploy: true
```

The input names must match the target workflow's `workflow_dispatch.inputs`.
When running the script directly, use `--args '{"version": "v1.2.3", "deploy": true}'`.

GitHub API requests use the configured API base URL and a 10-second connection
and 30-second read timeout. Unexpected HTTP statuses raise `ApiError`; lookup
functions return `None` only for an allowed 404. Release and tag lists follow
pagination. Dispatch requires HTTP 204 and writes are not automatically retried.
Configuration units whose names map to the same Actions variable (case-insensitive)
are rejected before execution. Shared types live in `models.py` and workflow
commands in `actions_cmd.py`; existing imports from `rest_api` remain supported.

### Writing your own

```python
from ..rest_api import ResultData


def handle(args: dict, unit_data: dict) -> ResultData:
    if args['something'] == unit_data.get('last_something'):
        return ResultData(False)  # nothing changed
    unit_data['last_something'] = args['something']
    return ResultData(True, unit_data)  # changed; state is persisted
```

Drop the file into `script/` and reference it by module name. Helpers available
in `rest_api`: `api_headers()`, `list_releases()`, `list_tags()`,
`get_release_by_tag()`, `repo_values()`, `create_value()`, `update_values()`,
`list_contents()`, plus `ActionsCmd` for workflow annotations.

## External config

`actions_trigger-ext-config` copies yaml configs into the config directory:

```pwsh
uv run actions_trigger-ext-config                                   # repo + source from settings
uv run actions_trigger-ext-config owner/repo -s branch --branch config --path units
uv run actions_trigger-ext-config owner/repo -s release --tag store-config --allow-override
```

| Option              | Default                | Meaning                                          |
|---------------------|------------------------|--------------------------------------------------|
| `repo` (positional) | `ACTIONS_TRIGGER_REPO` | Repository holding the configs                   |
| `-s`, `--source`    | `release`              | `release` or `branch`                            |
| `--tag`             | `store-config`         | Release whose assets are used (`source=release`) |
| `--branch`          | `config`               | Branch holding the files (`source=branch`)       |
| `--path`            | branch root            | Directory inside the branch (`source=branch`)    |
| `--allow-override`  | off                    | Overwrite configs that already exist locally     |

* only `*.yaml` / `*.yml` files are taken; directories and other assets are skipped
* the listing is not recursive
* existing local files win unless `--allow-override` is given, so manual fixes
  are never silently replaced
* names that would escape the config directory are rejected
* the files are downloaded from the URLs returned by the API (no auth on the
  download itself), so the config repository must be publicly readable

## Duplicate scheduled runs

A cron schedule produces a run every 30 minutes, and most of them observe exactly
the same upstream state. Those runs are *duplicates* of each other and only clutter
the Actions history, so the ones in between are deleted automatically.

The *key information* of a run is the state of every unit, i.e. the upstream
fingerprints the conditions observed (`last_commit_sha`, `last_tag`, `last_hash`,
...). It is hashed before and after the run:

| | meaning | what happens |
| --- | --- | --- |
| hashes differ | the run discovered something new | kept, booked as the earliest run of that state, never deleted |
| hashes match | the run learned nothing, it is a duplicate | the previous duplicate of that state is deleted, the current run is kept |

So for every distinct state the earliest and the latest run are kept - exactly the
two runs worth keeping - and the duplicates in between are deleted through
`DELETE /repos/{repo}/actions/runs/{id}`.

The bookkeeping is one repository Actions variable, `ACTIONS_TRIGGER_DUP_STATE`,
holding a window per state hash:

```json
{"<hash>": [earliest_run_id, latest_duplicate_run_id], "<hash>": [...]}
```

At most 20 windows are remembered (the least recently used one is dropped, which
only means that a state seen again is booked from scratch). Runs of other events
(`push`, `workflow_dispatch`) are never treated as duplicates, and history is
never guessed: only runs that a run booked itself can be deleted, so enabling this
feature touches nothing that already exists.

It runs automatically at the end of every scheduled run; pruning failures are
logged and never fail the job. For manual inspection or for a workflow step that
reports the result itself:

```pwsh
uv run actions_trigger-prune --status                     # booked windows
uv run actions_trigger-prune --dry-run                    # what would happen now
uv run actions_trigger-prune --hash H --previous-hash P   # act on a declared result
uv run actions_trigger-prune --run-id 123456 --event schedule --dry-run
```

| Option | Meaning |
| --- | --- |
| `--status` | print the booked windows and exit |
| `--hash` | key-information hash of the run (default: the booked one, i.e. "nothing changed since") |
| `--previous-hash` | hash the run observed before starting (default: `--hash`, i.e. "no change") |
| `--run-id` | run to act on (default `GITHUB_RUN_ID`) |
| `--event` | event of the run (default `GITHUB_EVENT_NAME`); only `schedule` is pruned |
| `--dry-run` | report without deleting or writing anything |

`--event schedule --run-id <id>` is how you exercise the logic for an existing run
without waiting for the cron; `--status` also emits a `::notice::` so the booked
windows can be read from the run's annotations. The token needs *Actions: write* to
delete runs and *Variables: read/write* to keep the bookkeeping.

`ACTIONS_TRIGGER_PRUNE_EVENT` overrides the event used for that decision, which is
what the workflow's `prune_event` dispatch input sets - dispatch the workflow with
`prune_event: schedule` to test the pruning path on demand.

### Cleaning historical runs manually

The live pruner only knows about runs created after hash bookkeeping was
introduced. Use `.github/workflows/cleanup.yml` to inspect older scheduled runs.
It classifies successful runs from their unit annotations, never deletes runs
that executed an action, and keeps the first and last run in each consecutive
unchanged segment.

The workflow defaults to a dry-run. Set `delete` to `true` only after reviewing
the annotation output. An optional `before` ISO-8601 timestamp limits the scan
to older runs. The same operation is available locally:

```pwsh
uv run actions_trigger-cleanup --workflow main.yml
uv run actions_trigger-cleanup --workflow main.yml --before 2026-01-01T00:00:00Z --delete
```

Runs without complete unit annotations, failed runs, and runs interrupted by a
change boundary are kept untouched because their historical state cannot be
safely reconstructed.

## CI

`.github/workflows/main.yml` runs the whole thing every 30 minutes (also on push
to `main` and on demand):

1. `uv sync`
2. `uv run actions_trigger-ext-config "${{ github.repository }}" --source branch`
3. `uv run actions_trigger-ext-config "${{ github.repository }}" --source release`
4. `uv run actions_trigger`

`GITHUB_TOKEN` is provided to the job from `secrets.PERSONALTOKEN`, and
`GITHUB_REPOSITORY` is set by Actions automatically - both are picked up by
`settings.py`. The workflow needs `permissions: write-all` because it writes
Actions variables.

## Dependencies

`.github/dependabot.yml` keeps the pinned actions and `uv.lock` current. Both
ecosystems group their minor and patch bumps into a single weekly pull request:
bumping the same `uses:` lines in separate pull requests kept producing
conflicts, and one grouped pull request is easier to merge than a handful that
supersede each other.

Two workflows handle those pull requests:

* `.github/workflows/tests.yml` runs the unit tests and `uv lock --check` on every
  pull request. It has to live apart from `main.yml`, because `main.yml` needs a
  personal token and Dependabot pull requests run without user-defined secrets.
* `.github/workflows/dependabot-auto-merge.yml` approves a Dependabot pull request
  and merges it once its `Tests` run is green. Major bumps are left open for a
  human.

The merge workflow is triggered by the *completed* `Tests` run (`workflow_run`)
rather than by the pull request itself, because either pull request event fails
here: a `pull_request` run started by Dependabot gets a read-only token, and
`pull_request_target` runs in this repository end in `startup_failure` with zero
jobs (even for a workflow that only echoes a string). A `workflow_run` starts with
the normal token, and it still never checks out or executes code from the pull
request - it only reads the finished run and calls the API, so no untrusted code
ever sees the token.

`dependabot/fetch-metadata` expects a `pull_request` in its event payload.
After verifying the PR author, repository and tested commit, the merge workflow
adds the fetched PR to a temporary event file, retaining the original
`workflow_run` fields. It runs the pinned official metadata bundle with this
file passed directly to its process through `GITHUB_EVENT_PATH`, since the
runner recreates its own event file when initializing each step.

`main` has no required status checks, so the merge is gated by the workflow
itself instead of by branch protection: it acts only on a green `Tests` run of
exactly the commit it merges, and `--match-head-commit` makes sure the branch did
not move in between.

## Tests

```pwsh
uv run python -m unittest discover -s tests -v
```

| File                              | Covers                                                                             |
|-----------------------------------|------------------------------------------------------------------------------------|
| `tests/test_main.py`              | unit loop: `actions` list order, failing actions, state merging, config validation |
| `tests/test_external_config.py`   | release/branch sources, yaml filtering, no-override, unsafe names                  |
| `tests/test_duplicate_runs.py`    | key-information hashing, duplicate windows, deletion, dry-run, CLI                  |
| `tests/test_rest_api.py`          | `AttrDict`                                                                         |
| `tests/test_curl_hash_changed.py` | mocked HTTP responses: content changes, success/error statuses, 304, network failures |
| `tests/test_workflow_dispatch.py` | optional workflow inputs, empty/null dictionaries, invalid input types |

## Known limitations

* only the `simple` unit type is implemented
* a unit's whole state is stored in one Actions variable, so keep it small
* duplicate pruning keeps at most 20 state windows and never cleans history that
  was created before the feature existed

## License

LGPL-2.1, see [LICENSE](LICENSE).
