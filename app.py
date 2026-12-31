import os

import requests
from flask import Flask, jsonify, render_template, request

from am_converter import build_project

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 15 * 1024 * 1024  # 15 MB upload limit

VECTORIZER_URL = "https://api.vectorizer.ai/api/v1/vectorize"
ALLOWED_EXT = {"png", "jpg", "jpeg", "webp"}


@app.get("/")
def index():
    return render_template("index.html")


@app.post("/convert")
def convert():
    f = request.files.get("image")
    if not f or not f.filename or f.filename.rsplit(".", 1)[-1].lower() not in ALLOWED_EXT:
        return jsonify(error="Upload a PNG, JPG or WEBP image."), 400

    api_id = os.environ.get("VECTORIZER_API_ID")
    api_secret = os.environ.get("VECTORIZER_API_SECRET")
    if not api_id or not api_secret:
        return jsonify(error="Server is missing Vectorizer.AI credentials."), 500

    canvas = request.form.get("canvas", default=1080, type=int)
    fps = request.form.get("fps", default=60, type=int)

    # The API secret stays on the server; the browser never sees it.
    try:
        r = requests.post(
            VECTORIZER_URL,
            auth=(api_id, api_secret),
            files={"image": (f.filename, f.stream, f.mimetype)},
            data={"output.file_format": "svg"},
            timeout=120,
        )
    except requests.RequestException as e:
        return jsonify(error=f"Could not reach Vectorizer.AI: {e}"), 502

    if not r.ok:
        return jsonify(error=f"Vectorizer.AI error {r.status_code}: {r.text[:300]}"), 502

    svg_text = r.content.decode("utf-8")
    try:
        xml_text, count = build_project(svg_text, canvas=canvas, fps=fps)
    except Exception as e:
        return jsonify(error=f"SVG to Alight Motion conversion failed: {e}"), 422

    return jsonify(svg=svg_text, xml=xml_text, paths=count)


if __name__ == "__main__":
    app.run(debug=True)
