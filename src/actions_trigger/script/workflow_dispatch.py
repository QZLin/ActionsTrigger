import argparse
import json
import logging

import requests

from ..rest_api import ResultData, api_headers


# https://docs.github.com/rest/actions/workflows#create-a-workflow-dispatch-event
def handle(args: dict, unit_data: dict) -> ResultData:
    logging.info(__name__)
    try:
        payload = {'ref': args['branch']}
        if args.get('args') is not None:
            if not isinstance(args['args'], dict):
                raise ValueError('workflow_dispatch args must be a dictionary')
            payload['inputs'] = args['args']
        requests.post(f'https://api.github.com/repos/{args["repo"]}/actions/workflows/{args["id"]}/dispatches',
                      headers=api_headers(),
                      data=json.dumps(payload))
        return ResultData(True)
    except Exception as e:
        logging.error(e)
    return ResultData(False, unit_data)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('repo')
    parser.add_argument('branch')
    parser.add_argument('id')
    parser.add_argument('--args', type=json.loads, help='Workflow inputs as a JSON dictionary')

    handle(parser.parse_args().__dict__, {})
