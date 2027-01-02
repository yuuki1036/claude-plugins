"""`sort -u` が別々の日本語名を同じとみなす環境を再現する部品（GitHub issue #883）.

同じとみなすかは OS とロケールで変わる。macOS 26 の `LC_ALL=en_US.UTF-8` では下の名前が 1 個になり、`C` では全部残る。
"""

from __future__ import annotations

import subprocess
import unittest

UTF8 = "en_US.UTF-8"
JAPANESE_NAMES = ("会議", "予定", "設計", "画面", "注文")


def has_utf8() -> bool:
    try:
        out = subprocess.run(["locale", "-a"], capture_output=True, text=True, errors="replace").stdout
    except FileNotFoundError:
        return False
    return any(line.lower().replace("-", "") == "en_us.utf8" for line in out.splitlines())


needs_utf8 = unittest.skipUnless(has_utf8(), f"{UTF8} が無い実行機では照合の違いを再現できない")
