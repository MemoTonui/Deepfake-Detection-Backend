# dashboard/routes.py
from flask import Blueprint, jsonify
from auth.middleware import auth_required
from dashboard.services import get_dashboard_stats, get_recent_evidence

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/api")

@dashboard_bp.route("/dashboard/stats", methods=["GET"])
@auth_required()  # ✅ Remove role restriction - allow all authenticated users
def stats():
    try:
        return jsonify(get_dashboard_stats()), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@dashboard_bp.route("/dashboard/recent", methods=["GET"])
@auth_required()  # ✅ Remove role restriction - allow all authenticated users
def recent():
    try:
        return jsonify(get_recent_evidence()), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500