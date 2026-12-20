"""端末への出力の設定。"""

import sys


def tolerate_unprintable() -> None:
    """Windows で出力をファイルに流すと文字コードが cp932 になり、表せない文字で止まるので、置き換えて続ける。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
