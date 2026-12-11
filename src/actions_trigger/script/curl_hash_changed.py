import argparse
import hashlib
import logging

import requests

from ..rest_api import ResultData


def handle(args: dict, unit_data: dict) -> ResultData:
    logging.info(__name__)
    assert args['url']
    args.setdefault('headers', None)
    r = requests.get(args['url'], headers=args['headers'], timeout=(10, 30))
    logging.debug('HTTP status: %s', r.status_code)
    if r.status_code == 304:
        return ResultData(False, unit_data)
    r.raise_for_status()
    if not 200 <= r.status_code < 300:
        raise requests.HTTPError(
            f'Unexpected HTTP status {r.status_code} for {args["url"]}',
            response=r,
        )
    content = r.content
    logging.debug(content)
    sha256_hash = hashlib.sha256(content).hexdigest()
    logging.info(sha256_hash)

    rd = ResultData(False, unit_data)
    if 'last_hash' not in unit_data or sha256_hash != unit_data['last_hash']:
        unit_data['last_hash'] = sha256_hash
        rd.ok = True

    return rd


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('url')
    parser.add_argument('headers')

    handle(parser.parse_args().__dict__, {})
