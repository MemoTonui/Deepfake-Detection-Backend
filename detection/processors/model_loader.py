# detection/processors/model_loader.py
import tensorflow as tf
import pickle
import numpy as np
from config import Config
import threading
import logging
import os

# CRITICAL: Import the classes before loading pickle
from detection.processors.hybrid_detector import (
    ProductionHybridDetector,
    SimplifiedAnomalyDetector,
    ImprovedHybridDeepfakeDetector,  # Alias
    ImprovedUnsupervisedAnomalyDetector  # Alias
)

logger = logging.getLogger(__name__)

class HybridModelLoader:
    """Loads the complete hybrid detection system"""
    _instance = None
    _lock = threading.Lock()
    
    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super(HybridModelLoader, cls).__new__(cls)
                    cls._instance._load_models()
        return cls._instance
    
    def _load_models(self):
        """Load the complete hybrid system"""
        logger.info("🔄 Loading hybrid deepfake detection system...")
        
        # Configure GPU
        gpus = tf.config.list_physical_devices('GPU')
        if gpus:
            try:
                for gpu in gpus:
                    tf.config.experimental.set_memory_growth(gpu, True)
                logger.info(f"✅ GPU configured: {len(gpus)} devices")
            except RuntimeError as e:
                logger.warning(f"⚠️ GPU configuration failed: {e}")
        
        # Check if model file exists
        if not os.path.exists(Config.HYBRID_DETECTOR):
            logger.error(f"❌ Model file not found: {Config.HYBRID_DETECTOR}")
            raise FileNotFoundError(f"Please place hybrid_detector_final.pkl in {Config.MODEL_PATH}")
        
        try:
            # Load the complete hybrid detector
            logger.info(f"Loading from: {Config.HYBRID_DETECTOR}")
            with open(Config.HYBRID_DETECTOR, 'rb') as f:
                self.hybrid_detector = pickle.load(f)
            
            logger.info("✅ Hybrid detector pickle loaded")
            
            # Verify it has the expected attributes
            if not hasattr(self.hybrid_detector, 'predict_hybrid'):
                logger.error("❌ Loaded object doesn't have predict_hybrid method")
                raise AttributeError("Invalid hybrid detector object")
            
            logger.info("✅ Hybrid system ready")
            
        except Exception as e:
            logger.error(f"❌ Failed to load hybrid detector: {e}")
            logger.info("⚠️ Attempting fallback to individual models...")
            self._load_individual_models()
    
    def _load_individual_models(self):
        """Fallback: Load models individually"""
        try:
            logger.info("Loading individual models as fallback...")
            
            # Create a new detector instance
            self.hybrid_detector = ImprovedHybridDeepfakeDetector()
            
            # Load Keras models
            self.hybrid_detector.xception_model = tf.keras.models.load_model(
                Config.XCEPTION_MODEL,
                compile=False
            )
            logger.info("✅ Xception loaded")
            
            self.hybrid_detector.resnet_model = tf.keras.models.load_model(
                Config.RESNET_MODEL,
                compile=False
            )
            logger.info("✅ ResNet loaded")
            
            logger.info("✅ Fallback models loaded successfully")
            
        except Exception as e:
            logger.error(f"❌ Failed to load individual models: {e}")
            raise
    
    def predict_hybrid(self, frame):
        """Make prediction using loaded models"""
        try:
            # Ensure frame is correct shape
            if frame.shape != (224, 224, 3):
                logger.warning(f"Resizing frame from {frame.shape} to (224, 224, 3)")
                frame = cv2.resize(frame, (224, 224))
            
            # Ensure frame is normalized
            if frame.max() > 1.0:
                frame = frame.astype(np.float32) / 255.0
            
            # Get prediction from hybrid detector
            result = self.hybrid_detector.predict_hybrid(frame, return_details=True)
            
            # Log for debugging
            logger.info(f"Prediction result: {result['verdict']} ({result['confidence']:.3f})")
            
            # Format for API
            return {
                'is_fake': result['verdict'] == 'DEEPFAKE',
                'confidence': float(result['confidence']),
                'components': {
                    'xception': float(result['supervised_scores'].get('xception', 0.5)),
                    'resnet': float(result['supervised_scores'].get('resnet', 0.5)),
                    'anomaly': float(result['unsupervised_analysis'].get('confidence', 0.5))
                },
                'verdict': result['verdict']
            }
            
        except Exception as e:
            logger.error(f"❌ Prediction failed: {e}", exc_info=True)
            return {
                'is_fake': False,
                'confidence': 0.5,
                'components': {'xception': 0.5, 'resnet': 0.5, 'anomaly': 0.5},
                'verdict': 'ERROR'
            }