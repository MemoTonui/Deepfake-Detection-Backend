import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.cluster import DBSCAN
import logging

logger = logging.getLogger(__name__)

class HybridDeepfakeDetector:
    """
    Anomaly detection component using Isolation Forest + DBSCAN
    This class must match the one used during model training
    """
    
    def __init__(self, isolation_forest=None, dbscan=None):
        self.isolation_forest = isolation_forest
        self.dbscan = dbscan
    
    def detect_anomaly(self, frame):
        """
        Detect anomalies in a single frame
        Returns dict with is_anomaly flag and confidence score
        """
        try:
            # Flatten frame for anomaly detection
            frame_flat = frame.flatten().reshape(1, -1)
            
            # Get anomaly score from Isolation Forest
            if self.isolation_forest is not None:
                anomaly_score = self.isolation_forest.decision_function(frame_flat)[0]
                is_anomaly = self.isolation_forest.predict(frame_flat)[0] == -1
                
                # Normalize score to 0-1 range
                confidence = float(1 / (1 + np.exp(-anomaly_score)))
                
                return {
                    'is_anomaly': bool(is_anomaly),
                    'confidence': confidence,
                    'method': 'isolation_forest'
                }
            
            # Fallback if model is not available
            return {
                'is_anomaly': False,
                'confidence': 0.5,
                'method': 'fallback'
            }
            
        except Exception as e:
            logger.error(f"Anomaly detection failed: {str(e)}")
            return {
                'is_anomaly': False,
                'confidence': 0.5,
                'method': 'error_fallback'
            }