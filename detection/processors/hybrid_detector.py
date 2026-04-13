# detection/processors/hybrid_detector.py
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
from sklearn.decomposition import PCA
import cv2
import logging

logger = logging.getLogger(__name__)

# Use the SAME class names as in your Colab training
class SimplifiedAnomalyDetector:
    """Must match the class from Colab training"""
    
    def __init__(self):
        self.isolation_forest = None
        self.scaler = StandardScaler()
        self.pca = PCA(n_components=10)
        self.real_data_statistics = {}
        self.is_trained = False
        
    def extract_features(self, frame):
        """Extract simple features"""
        features = []
        
        # Basic color statistics (9 features)
        for channel in range(3):
            channel_data = frame[:,:,channel]
            features.extend([
                np.mean(channel_data),
                np.std(channel_data),
                np.median(channel_data)
            ])
            
        # Simple texture features
        gray = cv2.cvtColor((frame * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY)
        
        # Edge density
        edges = cv2.Canny(gray, 100, 200)
        edge_density = np.sum(edges) / (edges.shape[0] * edges.shape[1])
        features.append(edge_density)
        
        # Blur metric
        laplacian = cv2.Laplacian(gray, cv2.CV_64F)
        features.append(laplacian.var())
        
        return np.array(features)
        
    def detect_anomaly(self, frame):
        """Detect if frame is anomalous"""
        if not self.is_trained or self.isolation_forest is None:
            return {
                'is_anomaly': False,
                'anomaly_confidence': 0.5,
                'isolation_score': 0.0,
                'distance': 0.0
            }
        
        try:
            features = self.extract_features(frame).reshape(1, -1)
            features_scaled = self.scaler.transform(features)
            features_reduced = self.pca.transform(features_scaled)
            
            iso_score = self.isolation_forest.score_samples(features_reduced)[0]
            iso_prediction = self.isolation_forest.predict(features_reduced)[0]
            
            if iso_prediction == -1:  # Anomaly
                anomaly_confidence = min(0.8, 1 / (1 + np.exp(iso_score * 2)))
            else:  # Normal
                anomaly_confidence = max(0.2, 1 / (1 + np.exp(-iso_score * 2)))
            
            distance = np.linalg.norm(features_reduced - self.real_data_statistics.get('mean', features_reduced))
            
            return {
                'is_anomaly': iso_prediction == -1,
                'anomaly_confidence': float(anomaly_confidence),
                'isolation_score': float(iso_score),
                'distance': float(distance)
            }
            
        except Exception as e:
            logger.error(f"Anomaly detection error: {e}")
            return {
                'is_anomaly': False,
                'anomaly_confidence': 0.5,
                'isolation_score': 0.0,
                'distance': 0.0
            }

class ProductionHybridDetector:
    """Must match the class from Colab training"""
    
    def __init__(self):
        self.xception_model = None
        self.resnet_model = None
        self.anomaly_detector = SimplifiedAnomalyDetector()
        self.ensemble_weights = {
            'xception': 0.472,
            'resnet': 0.478,
            'unsupervised': 0.05
        }
    
    def predict_hybrid(self, frame, return_details=True):
        """Make hybrid prediction"""
        try:
            frame_batch = np.expand_dims(frame, 0)
            
            # Get supervised predictions
            xception_score = float(self.xception_model.predict(frame_batch, verbose=0)[0, 0])
            resnet_score = float(self.resnet_model.predict(frame_batch, verbose=0)[0, 0])
            
            # Get anomaly detection
            anomaly_result = self.anomaly_detector.detect_anomaly(frame)
            anomaly_confidence = anomaly_result['anomaly_confidence']
            
            # Weighted ensemble
            final_score = (
                self.ensemble_weights['xception'] * xception_score +
                self.ensemble_weights['resnet'] * resnet_score +
                self.ensemble_weights['unsupervised'] * anomaly_confidence
            )
            
            # Calibration
            if final_score < 0.2:
                calibrated_score = final_score * 0.9
            elif final_score > 0.8:
                calibrated_score = 0.8 + (final_score - 0.8) * 1.1
            else:
                calibrated_score = final_score
            
            calibrated_score = np.clip(calibrated_score, 0.0, 1.0)
            
            is_deepfake = calibrated_score > 0.5
            
            if return_details:
                return {
                    'verdict': 'DEEPFAKE' if is_deepfake else 'AUTHENTIC',
                    'confidence': float(calibrated_score),
                    'raw_score': float(final_score),
                    'supervised_scores': {
                        'xception': xception_score,
                        'resnet': resnet_score
                    },
                    'unsupervised_analysis': {
                        'is_anomaly': anomaly_result['is_anomaly'],
                        'confidence': anomaly_result['anomaly_confidence'],
                        'distance': anomaly_result.get('distance', 0)
                    }
                }
            else:
                return calibrated_score
                
        except Exception as e:
            logger.error(f"Prediction error: {e}")
            return {
                'verdict': 'ERROR',
                'confidence': 0.5,
                'supervised_scores': {'xception': 0.5, 'resnet': 0.5},
                'unsupervised_analysis': {'confidence': 0.5}
            }

# IMPORTANT: Create aliases for backward compatibility
ImprovedHybridDeepfakeDetector = ProductionHybridDetector
ImprovedUnsupervisedAnomalyDetector = SimplifiedAnomalyDetector