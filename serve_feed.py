#!/usr/bin/env python3
"""serve_feed.py — local preview of the data feed with CORS headers.

Usage:
  python3 serve_feed.py            # serves this folder on http://localhost:8000

Point the AI-Studio app at:  VITE_FEED_BASE=http://localhost:8000/data
"""

import http.server
import os


class CORS(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    with http.server.ThreadingHTTPServer(("127.0.0.1", 8000), CORS) as httpd:
        print("feed:  http://localhost:8000/data/fleet.json   (Ctrl+C to stop)")
        httpd.serve_forever()
