import argparse
import logging

from ..rest_api import AttrDict, ResultData, get_branch


def handle(args: dict, unit_data: dict) -> ResultData:
    logging.info(__name__)
    args = AttrDict.from_dict(args)
    assert args.repo
    assert args.branch
    branch_data = get_branch(args.repo, args.branch)
    rd = ResultData(False, unit_data)
    if 'last_commit_sha' not in unit_data or branch_data['commit']['sha'] != unit_data['last_commit_sha']:
        print('true')
        rd.unit_data['last_commit_sha'] = branch_data['commit']['sha']
        rd.ok = True
    else:
        print('false')
        rd.ok = False
    return rd


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('repo')
    parser.add_argument('branch')
    parser.add_argument('last_commit_sha')

    handle(parser.parse_args().__dict__, {})
