"""The AGentrix banner and signature, shown on interactive commands."""

from __future__ import annotations

import os
import sys

from . import AUTHOR, AUTHOR_HANDLE, REPO_URL, __version__

ART = r"""
     _    ____            _        _
    / \  / ___| ___ _ __ | |_ _ __(_)_  __
   / _ \| |  _ / _ \ '_ \| __| '__| \ \/ /
  / ___ \ |_| |  __/ | | | |_| |  | |>  <
 /_/   \_\____|\___|_| |_|\__|_|  |_/_/\_\
"""

_CYAN = "\033[36m"
_DIM = "\033[2m"
_RESET = "\033[0m"


def signature() -> str:
    """One-line signature used in help text and summaries."""
    return f"AGentrix v{__version__}, crafted by {AUTHOR} (@{AUTHOR_HANDLE}). {REPO_URL}"


def show_banner() -> None:
    """Print the banner to stderr on a terminal, unless AGENTRIX_NO_BANNER is set."""
    if os.environ.get("AGENTRIX_NO_BANNER") or not sys.stderr.isatty():
        return
    use_color = not os.environ.get("NO_COLOR")
    art = f"{_CYAN}{ART}{_RESET}" if use_color else ART
    line = f"   plan-first agentic coding  ·  crafted by {AUTHOR}  ·  v{__version__}"
    print(art + (f"{_DIM}{line}{_RESET}" if use_color else line) + "\n", file=sys.stderr)
