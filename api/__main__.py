"""Start the app on this computer and open the browser."""
import os
import threading
import webbrowser

import uvicorn

from api.main import create_app

if __name__ == "__main__":
    host, port = os.environ.get("BVA_HOST", "127.0.0.1"), int(os.environ.get("BVA_PORT", "8000"))
    if host == "127.0.0.1" and not os.environ.get("BVA_NO_BROWSER"):
        threading.Timer(1.5, webbrowser.open, [f"http://localhost:{port}"]).start()
    uvicorn.run(create_app(), host=host, port=port, log_level="warning")
