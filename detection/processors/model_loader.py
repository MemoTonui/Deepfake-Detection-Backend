# detection/processors/model_loader.py
import os
import logging
import threading

import joblib
import numpy as np
import tensorflow as tf
import cv2

from config import Config

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# LearnedFeatureAnomalyDetector
# Reconstructed from anomaly_components.joblib without needing the original
# class definition — loads the sklearn objects directly.
# ══════════════════════════════════════════════════════════════════════════════
class LearnedFeatureAnomalyDetector:
    """
    Reconstructed from anomaly_components.joblib.
    Mirrors ImprovedUnsupervisedAnomalyDetector.detect_anomaly() exactly:
        frame → feature extractor (Xception pooling layer, 2048-d)
              → StandardScaler → PCA(100) → IsolationForest
              → z-score calibration → sigmoid → anomaly_confidence
    """

    def __init__(self, components: dict, feature_extractor: tf.keras.Model):
        self.isolation_forest = components["isolation_forest"]
        self.scaler           = components["scaler"]
        self.pca              = components["pca"]
        self.calibration      = components.get("calibration", {
            "iso_mean": 0.0, "iso_std": 1.0, "threshold": -0.5
        })
        self._extractor = feature_extractor   # Xception → global_average_pooling2d

    def detect_anomaly(self, frame: np.ndarray) -> dict:
        """
        Returns:
            is_anomaly         bool
            anomaly_confidence float  0 = real, 1 = fake/anomalous
        """
        try:
            batch   = np.expand_dims(frame, 0)
            feats   = self._extractor.predict(batch, verbose=0)   # (1, 2048)

            if len(feats.shape) > 2:
                feats = feats.reshape(1, -1)

            scaled  = self.scaler.transform(feats)                # (1, 2048)
            reduced = self.pca.transform(scaled)                  # (1, 100)

            iso_score = self.isolation_forest.score_samples(reduced)[0]

            # Z-score using calibration from training  (higher z = more anomalous)
            iso_mean = self.calibration.get("iso_mean", 0.0)
            iso_std  = self.calibration.get("iso_std",  1.0)
            threshold = self.calibration.get("threshold", iso_mean - 2 * iso_std)

            z_score = -(iso_score - iso_mean) / (iso_std + 1e-7)

            # Sigmoid → probability
            anomaly_confidence = float(np.clip(
                1.0 / (1.0 + np.exp(-z_score)), 0.0, 1.0
            ))

            is_anomaly = iso_score < threshold

            logger.debug(
                f"Anomaly — iso={iso_score:.4f}  z={z_score:.4f}  "
                f"conf={anomaly_confidence:.4f}  anomaly={is_anomaly}"
            )

            return {
                "is_anomaly":         is_anomaly,
                "anomaly_confidence": anomaly_confidence,
                "isolation_score":    float(iso_score),
                "z_score":            float(z_score),
            }

        except Exception as e:
            logger.error(f"Anomaly detection error: {e}")
            return {"is_anomaly": False, "anomaly_confidence": 0.5,
                    "isolation_score": 0.0, "z_score": 0.0}


# ══════════════════════════════════════════════════════════════════════════════
# HybridModelLoader  (singleton)
# ══════════════════════════════════════════════════════════════════════════════
class HybridModelLoader:
    _instance = None
    _lock     = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    instance = super().__new__(cls)
                    instance._loaded = False
                    cls._instance = instance
        return cls._instance

    def __init__(self):
        # Called every time HybridModelLoader() is written, but _load() only
        # runs once because of the _loaded guard.
        if not self._loaded:
            self._load()
            self._loaded = True

    def load_models(self):
        """No-op — kept for backward compatibility."""
        pass

    # ── Private ──────────────────────────────────────────────────────────────

    def _load(self):
        logger.info("🔄 Loading hybrid deepfake detection system…")

        # GPU memory growth
        for gpu in tf.config.list_physical_devices("GPU"):
            try:
                tf.config.experimental.set_memory_growth(gpu, True)
            except RuntimeError:
                pass

        # 1. Xception
        xception_path = self._resolve(
            "improved_xception.h5",
            "xception_production.h5",
            "hybrid_Xception_final.h5",
        )
        self.xception_model = tf.keras.models.load_model(xception_path, compile=False)
        logger.info(f"✅ Xception loaded  ({xception_path})")

        # 2. ResNet50V2
        resnet_path = self._resolve(
            "improved_resnet.h5",
            "resnet_production.h5",
            "hybrid_ResNet50V2.h5",
        )
        self.resnet_model = tf.keras.models.load_model(resnet_path, compile=False)
        logger.info(f"✅ ResNet50V2 loaded ({resnet_path})")

        # 3. Anomaly components
        # Try anomaly_components.joblib first (plain dict, no class needed).
        # Falls back to the original pkl if joblib file not yet downloaded.
        anomaly_path = self._resolve(
            "anomaly_components.joblib",   # ← generated by Colab Cell 12B
            "hybrid_detector_final.pkl",   # ← fallback (may fail on class load)
            "anomaly_components.pkl",
        )
        self.anomaly_detector = self._load_anomaly(anomaly_path)

        # 4. Ensemble weights — read from anomaly_components or use thesis defaults
        self.weights = {"xception": 0.35, "resnet": 0.40, "anomaly": 0.25}
        try:
            comps = joblib.load(anomaly_path)
            if isinstance(comps, dict) and "weights" in comps:
                raw_w = comps["weights"]
                self.weights = {
                    "xception": float(raw_w.get("xception",     0.35)),
                    "resnet":   float(raw_w.get("resnet",       0.40)),
                    "anomaly":  float(raw_w.get("unsupervised",
                                      raw_w.get("anomaly",      0.25))),
                }
        except Exception:
            pass   # keep thesis defaults

        logger.info(
            f"✅ Weights — "
            f"Xception {self.weights['xception']:.0%}  "
            f"ResNet {self.weights['resnet']:.0%}  "
            f"Anomaly {self.weights['anomaly']:.0%}"
        )

    def _resolve(self, *filenames: str) -> str:
        """Return the first filename that exists in Config.MODEL_PATH."""
        for name in filenames:
            path = os.path.join(Config.MODEL_PATH, name)
            if os.path.exists(path):
                return path
        raise FileNotFoundError(
            f"None of {filenames} found in {Config.MODEL_PATH}"
        )

    def _load_anomaly(self, path: str):
        """
        Load anomaly_components.joblib as a plain dict and reconstruct
        LearnedFeatureAnomalyDetector.  No class pickle involved.
        """
        try:
            components = joblib.load(path)
            logger.info(
                f"✅ Anomaly components loaded ({path})  "
                f"keys={list(components.keys())}"
            )

            # Feature extractor: Xception up to global_average_pooling2d (2048-d)
            # This is exactly what Colab used during Phase 2 training.
            pooling = self.xception_model.get_layer("global_average_pooling2d")
            extractor = tf.keras.Model(
                inputs=self.xception_model.input,
                outputs=pooling.output,
            )

            detector = LearnedFeatureAnomalyDetector(components, extractor)
            # Store flip flag — if Colab's weight optimiser inverted scores, backend must too
            self._flip_unsupervised = components.get("flip_unsupervised", False)
            if self._flip_unsupervised:
                logger.warning("⚠️  Unsupervised scores will be flipped (as per training)")
            logger.info("✅ LearnedFeatureAnomalyDetector ready")
            return detector

        except Exception as e:
            logger.error(f"❌ Could not load anomaly detector: {e}")
            logger.warning("⚠️  Anomaly unavailable — predict_hybrid will use CNN fallback")
            return None

    # ── Inference ─────────────────────────────────────────────────────────────

    def predict_hybrid(self, frame: np.ndarray) -> dict:
        """
        Single-frame ensemble prediction.

        Returns a dict that detection/services.py can consume:
            is_fake     bool
            confidence  float   ensemble score (0–1, deepfake probability)
            components  dict    individual model scores
            verdict     str
        """
        # Normalise frame
        if frame.shape[:2] != (224, 224):
            frame = cv2.resize(frame, (224, 224))
        if frame.max() > 1.0:
            frame = frame.astype(np.float32) / 255.0

        batch = np.expand_dims(frame, 0)

        xception_score = float(self.xception_model.predict(batch, verbose=0)[0, 0])
        resnet_score   = float(self.resnet_model.predict(batch,   verbose=0)[0, 0])

        # ── Anomaly score ─────────────────────────────────────────────────────
        if self.anomaly_detector is not None:
            result      = self.anomaly_detector.detect_anomaly(frame)
            # anomaly_confidence is already a probability of being anomalous (fake)
            raw_anomaly = result["anomaly_confidence"]
            # Apply flip if weight optimisation inverted scores during training
            flip = getattr(self, "_flip_unsupervised", False)
            if flip:
                raw_anomaly = 1.0 - raw_anomaly
        else:
            raw_anomaly = 0.5   # detector not loaded

        # If stuck at 0.5 (error fallback), substitute CNN-weighted average
        # so the 25% anomaly weight still contributes signal rather than noise.
        if abs(raw_anomaly - 0.5) < 0.001:
            cnn_total   = self.weights["xception"] + self.weights["resnet"]
            raw_anomaly = (
                self.weights["xception"] * xception_score
                + self.weights["resnet"] * resnet_score
            ) / cnn_total
            logger.warning(
                f"Anomaly score stuck at 0.5 → CNN average ({raw_anomaly:.3f}) used instead."
            )

        anomaly_score = raw_anomaly

        # ── Ensemble  (thesis weights: 35 / 40 / 25) ─────────────────────────
        ensemble = (
            self.weights["xception"] * xception_score
            + self.weights["resnet"]  * resnet_score
            + self.weights["anomaly"] * anomaly_score
        )

        is_fake = ensemble > 0.5
        verdict = "DEEPFAKE" if is_fake else "AUTHENTIC"

        logger.debug(
            f"X={xception_score:.3f}  R={resnet_score:.3f}  "
            f"A={anomaly_score:.3f}  ens={ensemble:.3f}  → {verdict}"
        )

        return {
            "is_fake":    is_fake,
            "confidence": round(ensemble, 4),
            "components": {
                "xception": round(xception_score, 4),
                "resnet":   round(resnet_score,   4),
                "anomaly":  round(anomaly_score,  4),
            },
            "verdict": verdict,
        }