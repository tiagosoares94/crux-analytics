"""Build the live demo (GitHub Pages) from the same fictional data used in the README examples.

Writes the home page, the weekly report and the before × after page to a folder
(default: _site). No API key or browser needed.

Usage:

    python3 scripts/build_demo_site.py [output_dir]
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from make_examples import build_site  # noqa: E402


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "_site").resolve()
    with tempfile.TemporaryDirectory() as tmp:
        reports = build_site(Path(tmp))
        if out.exists():
            shutil.rmtree(out)
        shutil.copytree(reports, out)
    print(f"\nDemo site written to {out}")


if __name__ == "__main__":
    main()
