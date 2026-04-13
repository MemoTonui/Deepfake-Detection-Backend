import os

class Config:
    # Model paths (update these to your actual paths)
    MODEL_PATH = 'models/'
    XCEPTION_MODEL = os.path.join(MODEL_PATH, 'improved_xception.h5')
    RESNET_MODEL = os.path.join(MODEL_PATH, 'improved_resnet.h5')
    ANOMALY_DETECTOR = os.path.join(MODEL_PATH, 'hybrid_detector_final.pkl')
    HYBRID_DETECTOR = os.path.join(MODEL_PATH, 'hybrid_detector_final.pkl')  # ADD THIS LINE

    
    # Upload settings
    UPLOAD_FOLDER = 'static/uploads'
    ALLOWED_EXTENSIONS = {'mp4', 'avi', 'mov', 'mkv'}
    MAX_CONTENT_LENGTH = 500 * 1024 * 1024  # 500MB
    
    # Processing settings
    FRAMES_PER_VIDEO = 5
    TARGET_SIZE = (224, 224)
    
    # System metadata (for reports)
    SYSTEM_ACCURACY = "93.83%"
    FALSE_POSITIVE_RATE = "5.02%"
    FALSE_NEGATIVE_RATE = "7.33%"
    AUC_SCORE = "0.9871"

    # User Roles
    ROLES = [
        'judge',
        'prosecutor', 
        'defense',
        'clerk',
        'investigator',
        'admin'
    ]