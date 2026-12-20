"""PyInstaller entry point for FanWord.

The frozen executable runs this script; it simply delegates to the normal
``python -m fanword`` entry point so both launch paths share the same logic.
"""

from fanword.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
