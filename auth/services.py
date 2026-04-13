from firebase_admin import auth, exceptions, firestore
from firebase import db, USERS_COLLECTION
from config import Config
import logging

logger = logging.getLogger(__name__)

class AuthService:
    @staticmethod
    def register_user(user_data):
        try:
            user = auth.create_user(
                email=user_data['email'],
                password=user_data['password']
            )
            
            db.collection(USERS_COLLECTION).document(user.uid).set({
                'role': user_data['role'],
                'badge_number': user_data['badge_number'],
                'full_name': user_data['full_name'],
                'created_at': firestore.SERVER_TIMESTAMP,
                'status': 'active'
            })
            return user
        except exceptions.EmailAlreadyExistsError:
            raise ValueError("Email already registered")
        except Exception as e:
            logger.error(f"Registration failed: {str(e)}")
            raise RuntimeError("User registration failed")