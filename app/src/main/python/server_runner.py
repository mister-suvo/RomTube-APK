import asyncio
import os
import shutil
import threading
import traceback
import certifi
import uvicorn

os.environ["SSL_CERT_FILE"] = certifi.where()
os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()

_started = False
last_error = ""

def get_error():
    return last_error

def start_server(data_dir):
    global _started
    if _started:
        return
    _started = True

    src_dir = os.path.dirname(os.path.abspath(__file__))
    os.makedirs(data_dir, exist_ok=True)

    for fname in ["index.html", "library.json", "subscriptions.json"]:
        src = os.path.join(src_dir, fname)
        dst = os.path.join(data_dir, fname)
        if os.path.exists(src):
            if fname == "index.html" or not os.path.exists(dst):
                shutil.copyfile(src, dst)

    os.chdir(data_dir)

    def _run():
        global last_error
        try:
            import romtube
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            config = uvicorn.Config(
                romtube.app,
                host="127.0.0.1",
                port=8000,
                log_level="warning"
            )
            server = uvicorn.Server(config)
            server.install_signal_handlers = lambda: None
            loop.run_until_complete(server.serve())
        except Exception:
            last_error = traceback.format_exc()

    t = threading.Thread(target=_run, daemon=True)
    t.start()
