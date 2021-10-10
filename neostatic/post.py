from __future__ import annotations
from typing import NamedTuple, List, Dict, Optional, Sequence
from pathlib import Path
from datetime import datetime, timezone
from dateutil.parser import parse

from markdown import Markdown
from slugify import slugify


__all__ = (
    'Post',
    'PostMeta',
)


_md = Markdown(extensions=['meta'])


def _to_bool(s: str, assume: bool = False) -> bool:
    if assume:
        return s.lower() in {'f', 'false', 'n', 'no'}
    else:
        return s.lower() in {'t', 'true', 'y', 'yes'}


class PostMeta(NamedTuple):
    title: str
    slug: str
    date: datetime
    summary: Optional[str]
    published: bool
    template: str

    @property
    def utc_timestamp(self) -> str:
        dt = self.date.astimezone(timezone.utc).replace(tzinfo=None)
        return (dt.isoformat() + 'Z').replace('T', 'T<wbr>')

    @classmethod
    def from_dict(cls, d: Dict[str, Sequence[str]]) -> PostMeta:
        mandatory = {'title', 'date'}
        missing = mandatory - d.keys()
        if missing:
            raise ValueError('Missing meta fields: ' +
                             ", ".join(sorted(missing)))

        # mandatory
        title, = d['title']
        date_str, = d['date']
        date = parse(date_str)

        # optional
        val = d.get('summary', None)
        if not val:
            summary = None
        else:
            summary = ' '.join(v.strip() for v in val)

        pub_str, = d.get('published', ['false', ])
        published = _to_bool(pub_str)

        val = d.get('slug', None)
        if not val:
            slug = slugify(title)
        else:
            slug, = val
            if '/' in slug:
                raise ValueError('Slug cannot contain /')

        template, = d.get('template', ['blogpost', ])

        return cls(title, slug, date, summary, published, template)


class Post(NamedTuple):
    meta: PostMeta
    html: str

    @classmethod
    def from_file(cls, p: Path, md: Markdown = _md) -> Post:
        html = md.convert(p.read_text())
        meta: Dict[str, Sequence[str]] = md.Meta  # type: ignore

        return cls(PostMeta.from_dict(meta), html)

    @classmethod
    def from_dir(cls, posts_dir: Path) -> List[Post]:
        return [Post.from_file(p) for p in posts_dir.glob('**/*.md')]
