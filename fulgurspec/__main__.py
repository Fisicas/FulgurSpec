import argparse
from pathlib import Path

from . import DISPLAY_NAME, __version__


def main():
    parser = argparse.ArgumentParser(
        prog=DISPLAY_NAME,
        description="Open the FulgurSpec lightning spectroscopy station.",
    )
    parser.add_argument(
        "--version", action="version", version=f"{DISPLAY_NAME} {__version__}"
    )
    view = parser.add_mutually_exclusive_group()
    view.add_argument(
        "--review", type=Path, metavar="RUN", help="Open a read-only event browser"
    )
    view.add_argument(
        "--monitor",
        type=Path,
        metavar="RUN",
        help="Read live previews and completed events",
    )
    view.add_argument(
        "--meteor",
        action="store_true",
        help="Open with meteor presets, without starting acquisition",
    )
    args = parser.parse_args()
    if args.review:
        if not args.review.is_dir():
            parser.error("Select an existing run directory")
        from .gui import review_only

        review_only(args.review)
        return
    from .gui import main as show_console

    if args.monitor and not (args.monitor / "status.json").is_file():
        parser.error("Select a run directory containing status.json")
    show_console(monitor=args.monitor, meteor=args.meteor)


if __name__ == "__main__":
    main()
