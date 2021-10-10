from __future__ import annotations
from typing import (
    Generator, List, Union, Dict, NamedTuple, Any, Iterator, Optional,
    NoReturn,
)
from pathlib import Path
from shutil import copyfile, rmtree
from enum import Enum, auto

import logging

from jinja2 import Environment, FileSystemLoader

from .post import Post
from .siteconfig import TomlSiteConfig, SiteConfig, BlogPaths
from .neocities import NeoCities


TomlDictVal = Union[str, bool, int, float]
TomlDictLevel = Dict[str, TomlDictVal]
TomlDict = Dict[str, Union[TomlDictVal, TomlDictLevel]]


_log = logging.getLogger('neostatic')


def assert_never(value: NoReturn) -> NoReturn:
    assert False, f'Unhandled value: {value} ({type(value).__name__})'


class RenderCommandType(Enum):
    MKDIR = auto()
    STATIC = auto()
    TEMPLATE = auto()


class RenderCommand(NamedTuple):
    type: RenderCommandType
    path: str
    tmpl: Optional[str] = None
    tmpl_args: Dict[str, Any] = {}
    in_path: Optional[Path] = None

    @classmethod
    def mkdir(cls, p: str) -> RenderCommand:
        return cls(
            RenderCommandType.MKDIR,
            p,
        )

    @classmethod
    def static(cls, p: str, in_path: Path) -> RenderCommand:
        return cls(
            RenderCommandType.STATIC,
            p,
            in_path=in_path,
        )

    @classmethod
    def template(cls,
                 p: str,
                 tmpl: str,
                 args: Dict[str, Any]) -> RenderCommand:
        return cls(
            RenderCommandType.TEMPLATE,
            p,
            tmpl=tmpl,
            tmpl_args=args,
        )


class Site:
    _config_name = 'neostatic.toml'
    _default_blog_paths = {
        'static': 'static',
        'templates': 'templates',
        'posts': 'posts',
        'site': 'site',
    }
    _allowed_suffixes = {
        '.html', '.htm',
        '.jpg', '.png', '.gif', '.svg', '.ico',
        '.md', '.markdown',
        '.js', '.json', '.geojson',
        '.css',
        '.txt', '.text', '.csv', '.tsv',
        '.xml',
        '.ttf', '.eot', '.woff', '.woff2',
    }

    __slots__ = (
        '_base',
        '_posts',
        '_paths',
        '_meta',
        '_env',
        '_nc',
        '_nc_api_key_path',
    )

    _base: Path
    _posts: List[Post]
    _paths: BlogPaths
    _meta: Dict[str, Optional[str]]
    _env: Environment
    _nc: NeoCities
    _nc_api_key_path: Optional[Path]

    def __init__(self, base_dir: Path, cfg: SiteConfig):
        self._base = base_dir
        cfg = cfg.at(base_dir)

        blog = cfg.blog
        meta = blog.meta
        paths = blog.paths

        nc = cfg.neocities

        self._meta = meta
        self._paths = paths

        self._posts = Post.from_dir(paths.posts)
        self._env = Environment(loader=FileSystemLoader(paths.templates))

        self._nc = NeoCities(
            proxy=nc.proxy,
            creds=nc.creds,
            api_key=nc.api_key,
        )
        self._nc_api_key_path = nc.api_key_path

    @property
    def meta(self) -> Dict[str, Any]:
        return self._meta

    @property
    def posts(self) -> Iterator[Post]:
        return iter(self._posts)

    @property
    def published_posts(self) -> Iterator[Post]:
        return (p for p in self._posts if p.meta.published)

    @classmethod
    def _cowardly(cls, p: Path) -> bool:
        if (p / '.git').is_dir():
            return True
        if (p / cls._config_name).is_file():
            return True
        return False

    def _render_list(self) -> Generator[RenderCommand, None, None]:
        yield RenderCommand.mkdir('')

        static = self._paths.static
        for p in static.rglob('*'):
            rel = p.relative_to(static)
            if p.is_dir():
                yield RenderCommand.mkdir(str(rel))
                continue
            if rel.suffix not in self._allowed_suffixes:
                continue
            yield RenderCommand.static(str(rel), p)

        yield RenderCommand.template(
            'index.html',
            'index.html',
            args={
                'blog': self,
            }
        )

        for post in self.published_posts:
            yield RenderCommand.mkdir(f'{post.meta.slug}')

            yield RenderCommand.template(
                f'{post.meta.slug}/index.html',
                f'{post.meta.template}.html',
                args={
                    'blog': self,
                    'post': post,
                },
            )

    def render(self, force: bool = False) -> None:
        paths = self._paths
        out_dir = paths.site

        if not force and self._cowardly(out_dir):
            raise ValueError(f'Too cowardly to rm -rf {out_dir}')
        rmtree(out_dir, ignore_errors=True)

        dirs_list = []
        files_list = []
        for t, path, tmpl_name, args, in_path in self._render_list():
            p = out_dir / path
            if t is RenderCommandType.MKDIR:
                _log.info('mkdir %s', p)
                dirs_list.append(path)
                p.mkdir(parents=True, exist_ok=True)
            elif t is RenderCommandType.STATIC:
                _log.info('copy %s -> %s', in_path, p)
                files_list.append((p, path))
                assert in_path is not None
                p.parent.mkdir(parents=True, exist_ok=True)
                copyfile(in_path, p)
            elif t is RenderCommandType.TEMPLATE:
                _log.info('render %s', p)
                assert tmpl_name is not None
                tmpl = self._env.get_template(tmpl_name)
                p.write_text(tmpl.render(**args))
                files_list.append((p, path))
            else:
                assert_never(t)

    def upload(self,
               dry_run: bool = False,
               delete: bool = False,
               ) -> None:
        nc = self._nc

        if nc.needs_key:
            _log.info('requesting neocities api key')
            api_key = nc.key()
            p = self._nc_api_key_path
            if p is not None:
                _log.info('writing api key to %s', p)
                p.write_text(api_key)

        render_list = list(self._render_list())
        files = [cmd.path for cmd in render_list
                 if cmd.type is not RenderCommandType.MKDIR]

        site_dir = self._paths.site
        if not dry_run:
            _log.info('uploading site from %s ...', site_dir.resolve())
            nc.upload(*((site_dir / rel, rel) for rel in files))

        if delete:
            up_there = nc.list()
            existing = frozenset(f.path for f in up_there)
            needed = frozenset(cmd.path for cmd in render_list)
            to_delete = sorted(existing - needed, reverse=True)
            for x in to_delete:
                _log.info('delete %s', x)
            if not dry_run:
                nc.delete(*to_delete)

    @classmethod
    def from_dir(cls, p: Path) -> Site:
        conf_path = p / cls._config_name
        cfg = TomlSiteConfig.from_file(conf_path)
        return cls(p, cfg)
