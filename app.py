import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flask_cors import CORS
from werkzeug.middleware.dispatcher import DispatcherMiddleware
from prometheus_client import make_wsgi_app
from config import Config
from auth.routes import auth_bp
from detection.routes import detect_bp
import firebase
import os
from flask import Flask, send_from_directory, request

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # ← add this


def create_app():
    app = Flask(__name__, static_folder="static")


    CORS(app,
     resources={r"/api/*": {"origins":"*"}},
     supports_credentials=True,
     allow_headers=["Content-Type", "Authorization"],
     methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
     expose_headers=["Content-Type"])


    @app.before_request
    def handle_options():
        if request.method == "OPTIONS":
             return "", 204
        
    # Create required directories
    os.makedirs(os.path.join('static', 'heatmaps'), exist_ok=True)
    
    # Register blueprints
    from auth.routes import auth_bp
    from detection.routes import detect_bp
    from casefiles.routes import casefiles_bp  
    from dashboard.routes import dashboard_bp
    from cases.routes import cases_bp  # ✅ Add this


    app.register_blueprint(auth_bp)
    app.register_blueprint(detect_bp)
    app.register_blueprint(casefiles_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(cases_bp)  # ✅ Add this

    
    # Static file serving route
    @app.route('/static/<path:filename>')
    def serve_static(filename):
        return send_from_directory('static', filename)
    
    return app

app = create_app()

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)