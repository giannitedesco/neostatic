from argparse import ArgumentParser
from pathlib import Path
from sys import stdout
import logging

from neostatic import Site

_fmt = logging.Formatter('%(message)s')
_stdio_handler = logging.StreamHandler(stream=stdout)
_stdio_handler.setFormatter(_fmt)
_log = logging.getLogger('neostatic')
_log.addHandler(_stdio_handler)


def main() -> None:
    opts = ArgumentParser(description='neostatic: Static site generator')
    opts.add_argument('--verbose', '-v',
                      action='count',
                      default=0,
                      help='Be more talkative')
    opts.add_argument('--offline',
                      action='store_true',
                      default=False,
                      help="Don't connect to internet")
    opts.add_argument('--dry-run', '-n',
                      action='store_true',
                      default=False,
                      help="Don't overwrite or delete anything online")
    opts.add_argument('--delete', '-d',
                      action='store_true',
                      default=False,
                      help="Delete remote files no longer part of the site")
    opts.add_argument('site',
                      type=Path,
                      help='Base directory for site')

    args = opts.parse_args()

    if args.verbose:
        _log.setLevel(logging.DEBUG)
    else:
        _log.setLevel(logging.INFO)

    site = Site.from_dir(args.site)
    site.render()
    if not args.offline:
        site.upload(
            dry_run=args.dry_run,
            delete=args.delete,
        )


if __name__ == '__main__':
    main()
