from flask import Blueprint, request, jsonify
from firebase_admin import auth
import requests
import os
import logging
from config import Config  # Add this import
from .services import AuthService  # Make sure this import works


auth_bp = Blueprint('auth', __name__, url_prefix='/api/auth')
logger = logging.getLogger(__name__)

@auth_bp.route('/register', methods=['POST'])
def register():
    data = request.get_json()
    required_fields = ['email', 'password', 'role', 'badge_number', 'full_name']
    
    if not all(field in data for field in required_fields):
        return jsonify({"error": "Missing required fields"}), 400
        
    if data['role'] not in Config.ROLES:
        return jsonify({"error": "Invalid role specified"}), 400

    try:
        user = AuthService.register_user(data)
        return jsonify({
            "uid": user.uid,
            "email": user.email,
            "role": data['role'],
            "message": "User registered successfully"
        }), 201
        
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        logger.error(f"Registration error: {str(e)}")
        return jsonify({"error": "Registration failed"}), 500

@auth_bp.route('/login', methods=['POST'])
def login():
    data = request.get_json()
    if not data or 'email' not in data or 'password' not in data:
        return jsonify({"error": "Email and password required"}), 400

    try:
        # Get Firebase web API key from config
        FIREBASE_API_KEY = os.getenv('FIREBASE_API_KEY')
        
        # Sign in with email/password to get ID token
        response = requests.post(
            f'https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={FIREBASE_API_KEY}',
            json={
                'email': data['email'],
                'password': data['password'],
                'returnSecureToken': True
            }
        )
        
        if response.status_code != 200:
            error_msg = response.json().get('error', {}).get('message', 'Login failed')
            return jsonify({"error": error_msg}), 401
            
        id_token = response.json().get('idToken')
        refresh_token = response.json().get('refreshToken')
        
        return jsonify({
            "token": id_token,  # The actual ID token to use
            "refresh_token": refresh_token,
            "uid": response.json().get('localId'),
            "email": data['email'],
            "message": "Authentication successful"
        }), 200
        
    except Exception as e:
        logger.error(f"Login failed: {str(e)}")
        return jsonify({"error": "Authentication failed"}), 400