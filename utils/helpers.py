import hashlib
import numpy as np
import uuid  # ✅ ADD THIS IMPORT

from datetime import datetime

def generate_evidence_hash(filename):
    """
    Generate a unique verification hash for evidence
    
    Args:
        filename: Name of the evidence file
        
    Returns:
        str: Unique hash for chain of custody
    """
    # Create unique hash from filename, timestamp, and random UUID
    timestamp = datetime.utcnow().isoformat()
    unique_string = f"{filename}_{timestamp}_{uuid.uuid4()}"
    
    # Generate SHA-256 hash
    hash_object = hashlib.sha256(unique_string.encode())
    return hash_object.hexdigest()

def format_file_size(size_bytes):
    """Format bytes to human readable format"""
    for unit in ['B', 'KB', 'MB', 'GB']:
        if size_bytes < 1024.0:
            return f"{size_bytes:.2f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.2f} TB"

def generate_result_hash(result):
    """Generate hash from detection result for integrity verification"""
    try:
        # Convert to native types first to ensure consistent hashing
        is_fake = bool(result['is_fake']) if isinstance(result.get('is_fake'), np.bool_) else result.get('is_fake', False)
        confidence = float(result['confidence']) if isinstance(result.get('confidence'), (np.floating, np.integer)) else result.get('confidence', 0.0)
        frames = int(result.get('metadata', {}).get('frames_processed', 0))
        
        data = f"{is_fake}{confidence}{frames}".encode()
        return hashlib.sha256(data).hexdigest()
    except Exception as e:
        # Fallback to simple hash if result structure is unexpected
        return hashlib.sha256(str(result).encode()).hexdigest()

def allowed_file(filename, allowed_extensions):
    """Check if file extension is allowed"""
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in allowed_extensions

def convert_to_firestore_compatible(obj):
    """
    Recursively convert NumPy types to native Python types for Firestore/JSON compatibility
    """
    if isinstance(obj, dict):
        return {key: convert_to_firestore_compatible(value) for key, value in obj.items()}
    elif isinstance(obj, list):
        return [convert_to_firestore_compatible(item) for item in obj]
    elif isinstance(obj, tuple):
        return tuple(convert_to_firestore_compatible(item) for item in obj)
    elif isinstance(obj, np.bool_):
        return bool(obj)
    elif isinstance(obj, (np.int_, np.intc, np.intp, np.int8, np.int16, np.int32, np.int64,
                         np.uint8, np.uint16, np.uint32, np.uint64)):
        return int(obj)
    elif isinstance(obj, (np.float_, np.float16, np.float32, np.float64)):
        return float(obj)
    elif isinstance(obj, np.ndarray):
        return obj.tolist()
    else:
        return obj