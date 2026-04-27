from flask import Flask, request, jsonify
from flask_cors import CORS
from services.import_service import analyze_rows, confirm_import

app = Flask(__name__)
CORS(app)


@app.route("/analyze", methods=["POST"])
def analyze():
    data = request.json
    rows = data.get("rows", [])
    column_map = data.get("column_map", {})
    subdomain = data.get("subdomain", "")
    token = data.get("token", "")
    pipeline_id = data.get("pipeline_id")

    if not rows or not subdomain or not token or not pipeline_id:
        return jsonify({"error": "Missing required fields"}), 400

    try:
        results = analyze_rows(rows, column_map, subdomain, token, int(pipeline_id))
        return jsonify({"results": results})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/confirm", methods=["POST"])
def confirm():
    data = request.json
    rows = data.get("results", [])
    column_map = data.get("column_map", {})
    subdomain = data.get("subdomain", "")
    token = data.get("token", "")
    pipeline_id = data.get("pipeline_id")
    status_id = data.get("status_id")

    if not rows or not subdomain or not token or not pipeline_id or not status_id:
        return jsonify({"error": "Missing required fields"}), 400

    try:
        results = confirm_import(rows, column_map, subdomain, token, int(pipeline_id), int(status_id))
        return jsonify({"results": results})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
