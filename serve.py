"""Cloud entry point: bind the PORT injected by the host, on 0.0.0.0.

`streamlit run` 不读 PORT 环境变量，交由这里转交，避免部署平台改端口时启不来。
"""
from __future__ import annotations

import os
import sys

from streamlit.web import cli as streamlit_cli

if __name__ == "__main__":
    port = os.environ.get("PORT", "8501")
    sys.argv = [
        "streamlit", "run", "app.py",
        "--server.port", str(port),
        "--server.address", "0.0.0.0",
        "--server.headless", "true",
        "--server.fileWatcherType", "none",
        "--server.enableCORS", "false",
        "--server.enableXsrfProtection", "false",
        "--browser.gatherUsageStats", "false",
    ]
    sys.exit(streamlit_cli.main())
