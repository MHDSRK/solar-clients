from email.message import Message
from http import HTTPStatus
from io import BytesIO

from flask import Flask, Response, request

from disun_core import Handler

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 4_200_000


class FlaskRequest(Handler):
    def __init__(self):
        self.path = request.full_path.rstrip("?")
        self.command = request.method
        self.client_address = (request.remote_addr or "unknown", 0)
        if request.environ.get("REMOTE_ADDR") and request.headers.get("X-Vercel-Forwarded-For"):
            from os import environ
            if environ.get("VERCEL") == "1":
                self.client_address = (request.headers["X-Vercel-Forwarded-For"][:100], 0)
        self.rfile = request.stream
        self.headers = Message()
        for key in ("Content-Type", "Content-Length", "Cookie", "Sec-Fetch-Site"):
            if key in request.headers:
                self.headers[key] = request.headers[key]
        self.response_headers = []
        self.wfile = BytesIO()

    def send_response(self, code, message=None):
        self.status = HTTPStatus(code)

    def send_header(self, key, value):
        self.response_headers.append((key, value))

    def end_headers(self):
        pass


@app.route("/", defaults={"path": ""}, methods=["GET", "POST", "PUT", "DELETE"])
@app.route("/<path:path>", methods=["GET", "POST", "PUT", "DELETE"])
def dispatch(path):
    routed = FlaskRequest()
    routed.route()
    return Response(routed.wfile.getvalue(), status=routed.status, headers=routed.response_headers)
