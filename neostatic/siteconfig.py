from __future__ import annotations
from typing import (
    FrozenSet, NamedTuple, Generator, Tuple, Dict, Union, Optional, cast,
)
from collections.abc import Mapping
from pathlib import Path

import logging
import tomllib


__all__ = (
    'BlogPaths',
    'BlogConfig',
    'NeoCitiesConfig',
    'SiteConfig',
    'TomlSiteConfig',
)


_log = logging.getLogger('neostatic')
TomlScalar = Union[str, bool, int, float]
TomlLeafDict = Dict[str, TomlScalar]
TomlDict = Dict[str, Union[TomlScalar, TomlLeafDict]]
StrSection = Dict[str, Optional[str]]


def _subsection(d: TomlDict, k: str) -> TomlLeafDict:
    section = d.pop(k, {})
    if not isinstance(section, Mapping):
        raise TypeError(f'Expected {k!r} to be a section')
    return section


def _meta_section(d: TomlDict, k: str) -> StrSection:
    section = _subsection(d, k)

    def items() -> Generator[Tuple[str, Optional[str]], None, None]:
        for dk, vk in section.items():
            if not isinstance(vk, str):
                raise TypeError(f'Bad type for {f"{k}.{dk}"!r}')
            if not vk:
                yield dk, None
            yield dk, vk

    ret = dict(items())

    # TODO: remark on unknown keys

    return ret


def _section(d: TomlDict, k: str, dfl: TomlLeafDict) -> TomlLeafDict:
    section = _subsection(d, k)

    def items() -> Generator[Tuple[str, TomlScalar], None, None]:
        for dk, dv in dfl.items():
            rv = section.pop(dk, dv)
            if type(rv) is not type(dv):
                raise TypeError(f'Bad type for {f"{k}.{dk}"!r}')
            yield dk, rv

    ret = dict(items())

    # TODO: Remark on unknown keys

    return ret


def _str_section(d: TomlDict, k: str, keys: FrozenSet[str]) -> StrSection:
    section = _subsection(d, k)

    def items() -> Generator[Tuple[str, Optional[str]], None, None]:
        for dk in keys:
            if me := section.pop(dk, None):
                if not isinstance(me, str):
                    raise TypeError(f'Bad type for {f"{k}.{dk}"!r}')
                yield dk, me
            else:
                yield dk, None

    ret = dict(items())

    # TODO: remark on unknown keys

    return ret


class BlogPaths(NamedTuple):
    static: Path
    templates: Path
    posts: Path
    site: Path

    def at(self, p: Path) -> BlogPaths:
        return type(self)(
            p / self.static,
            p / self.templates,
            p / self.posts,
            p / self.site,
        )


class BlogConfig(NamedTuple):
    paths: BlogPaths
    meta: StrSection

    def at(self, p: Path) -> BlogConfig:
        return self._replace(paths=self.paths.at(p))


class NeoCitiesConfig(NamedTuple):
    proxy: Optional[str]
    creds: Optional[Tuple[str, str]]
    api_key: Optional[str]
    api_key_path: Optional[Path]

    def at(self, p: Path) -> NeoCitiesConfig:
        kp = self.api_key_path
        if kp is None:
            return self

        return self._replace(api_key_path=p / kp)


class SiteConfig(NamedTuple):
    blog: BlogConfig
    neocities: NeoCitiesConfig

    def at(self, p: Path) -> SiteConfig:
        return SiteConfig(
            self.blog.at(p),
            self.neocities.at(p),
        )


class TomlSiteConfig:
    _default_blog_paths: Dict[str, TomlScalar] = {
        'static': 'static',
        'templates': 'templates',
        'posts': 'posts',
        'site': 'site',
    }
    _nc_keys: FrozenSet[str] = frozenset({
        'proxy',
        'user',
        'password',
        'api_key',
    })

    @classmethod
    def _blog_config(cls, d: TomlDict) -> BlogConfig:
        blog_cfg = cast(TomlDict, d.pop('blog', {}))

        paths = cast(
            Dict[str, str],
            _section(blog_cfg, 'paths', cls._default_blog_paths),
        )

        blog_paths = BlogPaths(
            static=Path(paths['static']),
            templates=Path(paths['templates']),
            posts=Path(paths['posts']),
            site=Path(paths['site']),
        )

        meta = _meta_section(blog_cfg, 'meta')

        return BlogConfig(blog_paths, meta)

    @classmethod
    def _neocities_config(cls, d: TomlDict) -> NeoCitiesConfig:
        nc = _str_section(d, 'neocities', cls._nc_keys)

        proxy = nc['proxy']
        api_key_fn = nc['api_key']
        user = nc['user']
        password_fn = nc['password']

        api_key_path = None
        api_key = None
        if api_key_fn is not None:
            api_key_path = Path(api_key_fn)
            try:
                api_key = api_key_path.read_text().strip()
            except FileNotFoundError:
                pass

        creds = None
        if api_key is None:
            password = None
            if password_fn is not None:
                try:
                    password = Path(password_fn).read_text().strip()
                except FileNotFoundError:
                    pass

            if user and password:
                creds = (user, password)

        return NeoCitiesConfig(
            proxy,
            creds,
            api_key,
            api_key_path,
        )

    @classmethod
    def from_file(cls, p: Path) -> SiteConfig:
        with p.open('rb') as f:
            cnf = cast(TomlDict, tomllib.load(f))

        blog = cls._blog_config(cnf)
        nc = cls._neocities_config(cnf)

        return SiteConfig(
            blog,
            nc,
        )
