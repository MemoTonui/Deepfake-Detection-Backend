import os
import sys
from flask import Flask, send_from_directory
from flask_cors import CORS

# Ensure local imports work
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)


def create_app():
    app = Flask(__name__, static_folder="static")

    # ─────────────────────────────────────────────
    # CORS CONFIG
    # ─────────────────────────────────────────────
    CORS(
        app,
        resources={r"/api/*": {
            "origins": [
                "http://localhost:5173",
                "http://localhost:3000",
                "https://deepfake-detection-4ujfpaxo3-tonuis-projects.vercel.app"
            ]
        }},
        supports_credentials=True,
        allow_headers=["Content-Type", "Authorization"],
        methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"]
    )

    # ─────────────────────────────────────────────
    # Ensure static folders exist
    # ─────────────────────────────────────────────
    os.makedirs(os.path.join(BASE_DIR, "static", "heatmaps"), exist_ok=True)

    # ─────────────────────────────────────────────
    # Register Blueprints
    # ─────────────────────────────────────────────
    from auth.routes import auth_bp
    from detection.routes import detect_bp
    from casefiles.routes import casefiles_bp
    from dashboard.routes import dashboard_bp
    from cases.routes import cases_bp

    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(detect_bp, url_prefix="/api/detect")
    app.register_blueprint(casefiles_bp, url_prefix="/api/casefiles")
    app.register_blueprint(dashboard_bp, url_prefix="/api/dashboard")
    app.register_blueprint(cases_bp, url_prefix="/api/cases")

    # ─────────────────────────────────────────────
    # Static file serving
    # ─────────────────────────────────────────────
    @app.route("/static/<path:filename>")
    def serve_static(filename):
        return send_from_directory(os.path.join(BASE_DIR, "static"), filename)

    return app


# Create app instance
app = create_app()

# ─────────────────────────────────────────────
# Run locally
# ─────────────────────────────────────────────
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)