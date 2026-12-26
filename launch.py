from threading import Timer
import webbrowser
from cloud import app, init
from waitress import serve

if __name__ == "__main__":
    init()
    url = "http://127.0.0.1:8765"
    print("Sentinel workspace. Keep this window open. Press Ctrl+C to stop.",url)
    Timer(1, webbrowser.open, args=[url]).start()
    serve(app, host="127.0.0.1", port=8765, threads=6, max_request_body_size=256000)