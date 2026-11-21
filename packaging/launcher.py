"""Entry point of the standalone build (PyInstaller). Same commands as the `clipwright` CLI."""
import multiprocessing
import sys

from clipwright.cli import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
