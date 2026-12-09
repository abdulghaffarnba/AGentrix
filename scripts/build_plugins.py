#!/usr/bin/env python3
"""Regenerate the Claude Code plugin and Gemini CLI extension from src/agentrix/assets.

Usage:
  python scripts/build_plugins.py          write any changed files
  python scripts/build_plugins.py --check  exit 1 if committed files are out of date (CI)
  python scripts/build_plugins.py --zip    also write dist/agentrix-codex-<version>.zip for the
                                           OpenAI plugin directory submission portal
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agentrix import __version__
from agentrix.plugins import build_bundle, stale_files, write_bundle, zip_plugin


def main() -> int:
    """Build or check the plugin bundles."""
    bundle = build_bundle()
    if "--check" in sys.argv[1:]:
        stale = stale_files(ROOT, bundle)
        if stale:
            print("Plugin files are out of date. Run: python scripts/build_plugins.py")
            print("\n".join(f"  {p}" for p in stale[:20]))
            return 1
        print(f"Plugin files are up to date ({len(bundle.files)} files).")
        return 0
    written = write_bundle(ROOT, bundle)
    print(f"Wrote {len(written)} of {len(bundle.files)} plugin files.")
    if "--zip" in sys.argv[1:]:
        out = zip_plugin(ROOT, "plugins/codex", ROOT / "dist" / f"agentrix-codex-{__version__}.zip")
        print(f"Codex submission package: {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
