from flask import jsonify, request
from firebase_admin import auth
from firebase_admin import exceptions as fb_exceptions
from firebase import db, USERS_COLLECTION
from functools import wraps, lru_cache
import logging
from prometheus_client import Counter
import time

logger = logging.getLogger(__name__)

# Prometheus metrics
auth_failures = Counter('auth_failures_total', 'Number of failed authentication attempts')
auth_successes = Counter('auth_successes_total', 'Number of successful authentications')

# Small cache for verified tokens (5 min TTL)
@lru_cache(maxsize=1000)
def verify_token_cached(id_token):
    """Cache Firebase token verification for 5 minutes."""
    decoded_token = auth.verify_id_token(id_token)
    return decoded_token, int(time.time())

def auth_required(roles=None):
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            auth_header = request.headers.get('Authorization')
            if not auth_header or not auth_header.startswith('Bearer '):
                auth_failures.inc()
                return jsonify({"error": "Authorization token required"}), 401

            id_token = auth_header.split('Bearer ')[1]

            try:
                # Try cached verification
                cached = verify_token_cached(id_token)
                decoded_token, issued_at = cached

                # Expire after 5 minutes in cache
                if int(time.time()) - issued_at > 300:
                    verify_token_cached.cache_clear()
                    decoded_token = auth.verify_id_token(id_token)

                uid = decoded_token['uid']

                # Get user document from Firestore
                user_ref = db.collection(USERS_COLLECTION).document(uid)
                user_doc = user_ref.get()

                if not user_doc.exists:
                    auth_failures.inc()
                    return jsonify({"error": "User not registered"}), 403

                user_data = user_doc.to_dict()

                # Role check
                if roles and user_data.get('role') not in roles:
                    auth_failures.inc()
                    return jsonify({
                        "error": f"Requires {roles} role, but user has {user_data.get('role')}"
                    }), 403

                # Attach user info to request
                request.user = {**decoded_token, **user_data}

                # Success
                logger.info(f"✅ Authenticated user {uid} with role {user_data.get('role')}")
                auth_successes.inc()
                return f(*args, **kwargs)

            except fb_exceptions.InvalidArgumentError:
                # Raised when token is invalid (bad signature, expired, revoked, etc.)
                logger.warning("❌ Invalid or expired ID token")
                auth_failures.inc()
                return jsonify({"error": "Invalid or expired token"}), 401
            except ValueError:
                # Raised when the token format itself is bad (malformed JWT)
                logger.warning("❌ Malformed token")
                auth_failures.inc()
                return jsonify({"error": "Malformed token"}), 401
            except fb_exceptions.FirebaseError as e:
                logger.error(f"❌ Firebase auth error: {str(e)}")
                auth_failures.inc()
                return jsonify({"error": "Authentication failed"}), 401
            except Exception as e:
                logger.error(f"❌ Unexpected authorization error: {str(e)}", exc_info=True)
                auth_failures.inc()
                return jsonify({"error": "Authorization failed"}), 500

        return wrapper
    return decorator
