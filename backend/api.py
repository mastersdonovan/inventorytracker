import os

from flask import Flask, g, jsonify, request
from flask_cors import CORS

import db
from calculations import NotEnoughData, purchase_plan
from optimization import Optimization
from validation import ValidationError, parse_variable, parse_week

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024  # rejects bodies over 64 KB
# None means db.connect() uses DATABASE_PATH or backend/inventory.db.
# Tests point this at a temporary file.
app.config["DATABASE_PATH"] = None
CORS(app, origins=[os.environ.get("FRONTEND_ORIGIN", "http://localhost:5173")])


def get_opt():
    """The Optimization for this request, on its own database connection.

    Opened on first use and closed when the request ends, so nothing is
    shared between requests or server workers.
    """
    if "opt" not in g:
        g.conn = db.connect(app.config["DATABASE_PATH"])
        g.opt = Optimization(g.conn)
    return g.opt


@app.teardown_appcontext
def close_connection(exc):
    conn = g.pop("conn", None)
    if conn is not None:
        conn.close()


def _body():
    """Parsed JSON body, None if invalid or missing."""
    return request.get_json(silent=True)


@app.errorhandler(ValidationError)
def handle_validation_error(e):
    return jsonify({"error": str(e)}), 400


@app.errorhandler(413)
def handle_too_large(e):
    return jsonify({"error": "Request body is too large"}), 413


@app.errorhandler(404)
def handle_not_found(e):
    return jsonify({"error": "Not found"}), 404


@app.errorhandler(405)
def handle_method_not_allowed(e):
    headers = {"Allow": ", ".join(e.valid_methods or [])}
    return jsonify({"error": "Method not allowed"}), 405, headers


@app.errorhandler(500)
def handle_server_error(e):
    # Flask has already logged the traceback. None of it goes to the browser.
    message = "The server hit an error (500). Details are in the server log."
    return jsonify({"error": message}), 500


# ---------------------------------------------------------------------------
# Variables
# ---------------------------------------------------------------------------


@app.route("/api/variables", methods=["GET"])
def get_variables():
    return jsonify(get_opt().get_variables())


@app.route("/api/variables", methods=["POST"])
def add_variable():
    parsed = parse_variable(_body())
    return jsonify(get_opt().add_variable(*parsed)), 201


@app.route("/api/variables/<int:index>", methods=["PUT"])
def update_variable(index):
    parsed = parse_variable(_body())
    try:
        return jsonify(get_opt().update_variable(index, *parsed))
    except IndexError:
        return jsonify({"error": "Index out of range"}), 404


@app.route("/api/variables/<int:index>", methods=["DELETE"])
def remove_variable(index):
    try:
        return jsonify(get_opt().remove_variable(index))
    except IndexError:
        return jsonify({"error": "Index out of range"}), 404


# ---------------------------------------------------------------------------
# Weeks
# ---------------------------------------------------------------------------


@app.route("/api/weeks", methods=["GET"])
def get_weeks():
    return jsonify(get_opt().get_weeks())


@app.route("/api/weeks", methods=["POST"])
def add_week():
    parsed = parse_week(_body())
    try:
        get_opt().add_week(*parsed)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"ok": True}), 201


@app.route("/api/weeks/<int:index>", methods=["PUT"])
def update_week(index):
    parsed = parse_week(_body())
    try:
        get_opt().update_week(index, *parsed)
    except IndexError:
        return jsonify({"error": "Index out of range"}), 404
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"ok": True})


@app.route("/api/weeks/<int:index>", methods=["DELETE"])
def remove_week(index):
    try:
        get_opt().remove_week(index)
    except IndexError:
        return jsonify({"error": "Index out of range"}), 404
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------


@app.route("/api/results", methods=["GET"])
def get_results():
    # One snapshot, so the weeks and the item list can't disagree.
    A, b, variables = get_opt().snapshot()
    try:
        plan = purchase_plan(A, b, variables)
    except NotEnoughData as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"variables": plan})


if __name__ == "__main__":
    # Open and migrate once at startup, so a missing schema or a bad
    # DATABASE_PATH fails here rather than on the first request.
    db.connect(app.config["DATABASE_PATH"]).close()
    debug_mode = os.environ.get("FLASK_DEBUG", "0") == "1"
    app.run(debug=debug_mode, port=5000)
