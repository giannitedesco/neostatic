"""
neostatic: Static site generator for neocities
"""

from .post import Post
from .site import Site
from .neocities import NeoCities, NeoCitiesError

__all__ = (
    'Post',
    'Site',
    'NeoCities',
    'NeoCitiesError',
)
