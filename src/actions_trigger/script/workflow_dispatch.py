import argparse
import json
import logging

from ..rest_api import ResultData, dispatch_workflow


# https://docs.github.com/rest/actions/workflows#create-a-workflow-dispatch-event
def handle(args: dict, unit_data: dict) -> ResultData:
    logging.info(__name__)
    try:
        dispatch_workflow(args['repo'], args['id'], args['branch'], args.get('args'))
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
