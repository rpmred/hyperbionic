"""Forward just this exercise's local inference requests to Ollama via ADB reverse."""

import http.client
import http.server
import json


class Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/v1/responses":
            return self.send_error(404)
        n = int(self.headers.get("Content-Length", 0))
        if not 0 < n <= 1_000_000:
            return self.send_error(400)
        body = self.rfile.read(n)
        if json.loads(body)["model"] != "qwen3.8:27b":
            return self.send_error(400)
        conn = http.client.HTTPConnection("127.0.0.1", 21546, timeout=240)
        try:
            conn.request("POST", self.path, body, {"Content-Type": "application/json"})
            response = conn.getresponse()
            self.send_response(response.status)
            self.send_header(
                "Content-Type", response.getheader("Content-Type", "application/json")
            )
            self.end_headers()
            while chunk := response.read1(65536):
                self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            conn.close()


if __name__ == "__main__":
    http.server.ThreadingHTTPServer(("127.0.0.1", 21547), Handler).serve_forever()
