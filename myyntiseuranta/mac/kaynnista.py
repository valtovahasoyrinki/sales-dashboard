"""Käynnistää Streamlit-palvelimen Mac-sovelluksen (Kaynnistin.swift) alla.

Sammuttaa palvelimen, jos Mac-sovellus katoaa (esim. pakotettu lopetus), jotta
taustalle ei jää orpoa prosessia. Portti tulee ensimmäisenä argumenttina.
"""

from __future__ import annotations

import os
import sys
import threading
import time


def _vahdi_isantaa(isanta: int) -> None:
    while os.getppid() == isanta:
        time.sleep(1)
    os._exit(0)


def main() -> None:
    portti = sys.argv[1]
    threading.Thread(target=_vahdi_isantaa, args=(os.getppid(),), daemon=True).start()

    from streamlit.web import cli

    sys.argv = [
        "streamlit", "run", "app.py",
        "--server.port", portti,
        # Vain tämä kone: palvelin ei näy lähiverkkoon
        "--server.address", "127.0.0.1",
        "--server.headless", "true",
        "--server.fileWatcherType", "none",
        "--browser.gatherUsageStats", "false",
        "--client.toolbarMode", "viewer",
    ]
    cli.main()


if __name__ == "__main__":
    main()
