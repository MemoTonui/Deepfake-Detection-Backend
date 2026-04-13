# casefiles/services.py
import firebase

def get_casefiles():
    """
    Fetch case files from Firebase Firestore (or Realtime DB).
    Adjust collection name to match your Firebase structure.
    """
    db = firebase.db  # assume firebase.py exports db instance
    casefiles_ref = db.collection('digital_evidence')  # change if your collection is named differently
    docs = casefiles_ref.stream()

    casefiles = []
    for doc in docs:
        data = doc.to_dict()
        data['id'] = doc.id
        casefiles.append(data)

    return casefiles
