"""Check the local web server and API without opening a browser."""

from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
import json
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import Handler

server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
try:
    client = HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    for path in ("/", "/style.css", "/chat.js"):
        client.request("GET", path)
        response = client.getresponse()
        assert response.status == 200, (path, response.status)
        assert response.read()
    client.request("POST", "/api/ask", json.dumps({"question": "What is the score of Interstellar?"}),
                   {"Content-Type": "application/json"})
    response = client.getresponse()
    result = json.loads(response.read())
    assert response.status == 200 and result["columns"] == ["title", "score"], result
    print("Local interface and query API passed.")
    client.close()
finally:
    server.shutdown()
    server.server_close()
