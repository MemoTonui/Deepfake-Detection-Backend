import firebase_admin
from firebase_admin import credentials, auth, firestore,storage
import logging


logger = logging.getLogger(__name__)



# Collections
CASES_COLLECTION = "cases"
EVIDENCE_COLLECTION = "evidence"
AUDIT_LOGS_COLLECTION = "audit_logs"
USERS_COLLECTION = "users"

cred = credentials.Certificate('serviceAccountKey.json')
firebase_app = firebase_admin.initialize_app(cred, {
    "storageBucket": "deepfakedetectionsystem-74b67.appspot.com"
})


db = firestore.client()
bucket = storage.bucket()


