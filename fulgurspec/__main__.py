import argparse

from . import DISPLAY_NAME, __version__


def main():
    parser = argparse.ArgumentParser(
        prog=DISPLAY_NAME,
        description="Open the FulgurSpec lightning spectroscopy station.",
    )
    parser.add_argument(
        "--version", action="version", version=f"{DISPLAY_NAME} {__version__}"
    )
    parser.parse_args()
    from .gui import main as show_console

    show_console()


if __name__ == "__main__":
    main()
