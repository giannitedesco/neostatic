from __future__ import annotations
from typing import (
    Any, BinaryIO, Dict, FrozenSet, List, Mapping, NamedTuple, Optional, Tuple,
    cast,
)
from argparse import ArgumentParser
from datetime import datetime
from dateutil.parser import parse
from pathlib import Path
from sys import stdout

import logging
import requests

_log = logging.getLogger('neostatic')


class NeoCitiesError(Exception):
    """
    Exception for signalling a request different than 200 OK
    """
    def __init__(self,
                 reason: str,
                 status_code: int = 200,
                 ) -> None:
        super().__init__(reason)
        self.status_code = status_code


def _extract_result(d: Mapping[str, Any], key: str) -> Any:
    try:
        result = d['result']
        info = d[key]
    except KeyError as e:
        print(d)
        raise NeoCitiesError('Malformed JSON response') from e

    if result != 'success':
        print(d)
        raise NeoCitiesError('Bad result')

    return info


class SiteInfo(NamedTuple):
    sitename: str
    views: int
    hits: int
    created_at: datetime
    last_updated: datetime
    domain: Optional[str]
    tags: FrozenSet[str]
    latest_ipfs_hash: Optional[str]

    @classmethod
    def from_json(cls, d: Mapping[str, Any]) -> SiteInfo:
        info = _extract_result(d, 'info')

        try:
            return cls(
                info['sitename'],
                int(info['views']),
                int(info['hits']),
                parse(info['created_at']),
                parse(info['last_updated']),
                info['domain'],
                frozenset(info['tags']),
                info['latest_ipfs_hash'],
            )
        except (KeyError, ValueError) as e:
            raise NeoCitiesError('Malformed JSON response') from e


class FileInfo(NamedTuple):
    path: str
    is_directory: bool
    size: Optional[int]
    updated_at: datetime
    sha1_hash: Optional[bytes]

    @classmethod
    def from_json(cls, d: Mapping[str, Any]) -> FileInfo:
        try:
            hash_str = d.get('sha1_hash')
            if hash_str is None:
                sha1_hash = None
            else:
                sha1_hash = bytes.fromhex(d['sha1_hash'])
                if len(sha1_hash) != 20:
                    raise NeoCitiesError('Malformed SHA1 hash')

            return cls(
                d['path'],
                bool(d['is_directory']),
                int(d.get('size', 0)),
                parse(d['updated_at']),
                sha1_hash,
            )
        except (KeyError, ValueError) as e:
            raise NeoCitiesError('Malformed JSON response') from e

    @classmethod
    def list_from_json(cls, d: Mapping[str, Any]) -> List[FileInfo]:
        info = _extract_result(d, 'files')
        return [cls.from_json(file) for file in info]


class NeoCities:
    __slots__ = (
        '_url',
        '_auth',
        '_hdrs',
        '_proxies',
    )

    _url: str
    _auth: Optional[Tuple[str, str]]
    _hdrs: Dict[str, str]
    _proxies: Dict[str, str]

    def __init__(self,
                 creds: Optional[Tuple[str, str]] = None,
                 api_key: Optional[str] = None,
                 url: str = 'https://neocities.org',
                 proxy: Optional[str] = None,
                 ) -> None:
        if api_key is not None:
            creds = None

        self._url = url
        self._auth = creds
        self._hdrs = {}

        if proxy is not None:
            self._proxies = {
                'http': proxy,
                'https': proxy,
            }
        else:
            self._proxies = {}

        self._set_key(api_key)

    @property
    def needs_key(self) -> bool:
        return not self._hdrs

    def _set_key(self, api_key: Optional[str]) -> None:
        if api_key is not None:
            self._hdrs['Authorization'] = f'Bearer {api_key}'
            self._auth = None
        else:
            self._hdrs.pop('Authorization', None)

    def _request_url(self, method: str) -> str:
        return f'{self._url}/api/{method}'

    def _api_call(self,
                  method: str,
                  /,
                  post: bool = False,
                  args: Optional[Mapping[str, str]] = None,
                  data: Optional[Mapping[str, Any]] = None,
                  files: Optional[Mapping[str, BinaryIO]] = None,
                  ) -> Dict[str, Any]:
        # I would like to use httpx but no support for socks5 proxy without
        # workarounds. Also get cannot receive data so must use request method.
        if post:
            resp = requests.post(
                self._request_url(method),
                proxies=self._proxies,
                auth=self._auth,
                headers=self._hdrs,
                params=args,
                data=data,
                files=files,
            )
        else:
            resp = requests.get(
                self._request_url(method),
                proxies=self._proxies,
                auth=self._auth,
                headers=self._hdrs,
                params=args,
                data=data,
                files=files,
            )

        code = resp.status_code
        if code != 200:
            raise NeoCitiesError(
                f'API request failed with code {code}',
                code,
            )

        return cast(Dict[str, Any], resp.json())

    def key(self, site_name: Optional[str] = None) -> str:
        json = self._api_call('key')
        api_key = str(_extract_result(json, 'api_key'))
        self._set_key(api_key)
        return api_key

    def info(self, site_name: Optional[str] = None) -> SiteInfo:
        """
        Request info for a neocities site (does not require authentication)

        Parameters
        ----------
        site_name : str
            The name of the site

        Returns
        -------
        request : dict
            A JSON-decoded request

        """
        args = {'sitename': site_name} if site_name else None
        json = self._api_call('info', args=args)
        return SiteInfo.from_json(json)

    def list(self, site_name: Optional[str] = None) -> Any:
        """
        Request file listing for a neocities site (does not require
        authentication).

        Parameters
        ----------
        site_name : str
            The name of the site

        Returns
        -------
        request : list of dicts
            A JSON-decoded request

        """
        args = {'sitename': site_name} if site_name else None
        json = self._api_call('list', args=args)
        return FileInfo.list_from_json(json)

    def upload(self, *filenames: Tuple[Path, str]) -> str:
        """
        Upload files to a NeoCities site

        Parameters
        ----------
        filenames: *tuple (str, str)
            The names of the files to be uploaded in the format
            (name_on_disk, name_on_server)
            Note: name_on_server must include the file extension.

        Returns
        -------
        request : dict
            A JSON-decoded request

        """

        files = {svr: local.open('rb') for (local, svr) in filenames}
        json = self._api_call('upload', files=files, post=True)
        return str(_extract_result(json, 'message'))

    def delete(self, *filenames: str) -> str:
        """
        Delete files from a NeoCities site

        Parameters
        ----------
        filenames : *str
            The names of the files to be deleted

        Returns
        -------
        request : dict
            A JSON-decoded request

        """
        data = {'filenames[]': list(filenames)}
        json = self._api_call('delete', data=data, post=True)
        return str(_extract_result(json, 'message'))


def main() -> None:
    _fmt = logging.Formatter('%(message)s')
    _stdio_handler = logging.StreamHandler(stream=stdout)
    _stdio_handler.setFormatter(_fmt)
    _log.addHandler(_stdio_handler)

    opts = ArgumentParser(description='neostatic: neocities')
    opts.add_argument('--verbose', '-v',
                      action='count',
                      default=0,
                      help='Be more talkative')
    opts.add_argument('site',
                      help='Site name')
    opts.add_argument('api_key_file',
                      help='Path to a file containing the Neocities API key')

    args = opts.parse_args()

    if args.verbose:
        _log.setLevel(logging.DEBUG)
    else:
        _log.setLevel(logging.INFO)

    nc = NeoCities(
        proxy='socks5://127.0.0.1:9150',
        api_key=Path(args.api_key_file).read_text().strip(),
    )

    nc.key()

    res = nc.info()
    print(res)

    res = nc.list()
    for file in res:
        print(file)

    # print(nc.upload((Path('test.txt'), '/test.txt')))
    # print(nc.delete('/test.txt'))


if __name__ == '__main__':
    main()
