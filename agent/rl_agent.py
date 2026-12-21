"""Launcher: puts the agent's own folder on the module path (the bundled Python runs in isolated mode) and starts the CLI."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rlagent.cli import main

if __name__ == '__main__':
    sys.exit(main())
