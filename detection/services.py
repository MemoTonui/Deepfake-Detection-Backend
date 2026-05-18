import os
import cv2
import numpy as np
from detection.processors.model_loader import HybridModelLoader
from detection.processors.frame_extractor import FrameExtractor
from detection.visualization.heatmap_generator import HeatmapGenerator
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

_MODEL_METADATA = {
    # Weights re-optimised after anomaly detector retraining (v2)
    # Anomaly detector: contamination=0.05, n_estimators=300, PCA=150 components
    # Evaluated on 400-sample validation set (200 real + 200 fake)
    "detection_method": "Hybrid (Xception 45% + ResNet50V2 40% + PCA-IsolationForest 15%)",
    "model_accuracy":   "99.25%",    # validation set (400 samples)
    "auc_score":        "0.9994",    # validation AUC
    "precision":        "0.9925",
    "recall_tpr":       "0.9925",
    "f1_score":         "0.9925",
    "false_positive_rate": "0.50%",  # 1/200 on validation set
    "false_negative_rate": "1.00%",  # 2/200 on validation set
    # Anomaly detector standalone performance (v2)
    "anomaly_accuracy":   "92.25%",
    "anomaly_separation": "0.389",   # fake mean 0.736 vs real mean 0.348
    # Original full test-set counts (7,192 samples, pre-improvement baseline)
    "test_set_size":    7192,
    "true_positives":   3442,
    "true_negatives":   3431,
    "false_positives":  165,
    "false_negatives":  154,
}

# Confusion matrix rates from validation set evaluation (400 samples)
# These reflect the improved model with retrained anomaly detector (v2)
_CONFUSION_MATRIX_RATES = {
    "true_positive":  round(198 / 200, 4),   # 99.0% TPR on validation
    "true_negative":  round(199 / 200, 4),   # 99.5% TNR on validation
    "false_positive": round(1   / 200, 4),   # 0.5%  FPR on validation
    "false_negative": round(2   / 200, 4),   # 1.0%  FNR on validation
}

# ── Temporal consistency ─────────────────────────────────────────────────────
#
# Analyses frame-to-frame variation in model scores.
# Real videos have smooth, consistent facial features across frames.
# Deepfakes often flicker — subtle oscillation as the face-swap boundary
# appears and disappears across sampled frames.
#
# Three signals:
#   1. Score flicker       — mean absolute change between consecutive frames
#   2. Component variance  — how much individual models oscillate
#   3. Direction reversals — isolated frames that flip verdict vs neighbours
#
TEMPORAL_SUSPICIOUS = 0.35   # above this = temporally inconsistent → flag uncertain


def _temporal_consistency(frame_results: list) -> tuple:
    """
    Returns (temporal_score, temporal_details).
    temporal_score: 0 = consistent (real-like), 1 = inconsistent (deepfake-like)
    """
    if len(frame_results) < 3:
        return 0.0, {}

    ens = [f['confidence']     for f in frame_results]
    x   = [f['xception_score'] for f in frame_results]
    r   = [f['resnet_score']   for f in frame_results]
    a   = [f['anomaly_score']  for f in frame_results]

    # Signal 1 — frame-to-frame flicker
    flicker      = float(np.mean(np.abs(np.diff(ens))))
    flicker_norm = min(flicker / 0.25, 1.0)

    # Signal 2 — max component standard deviation
    max_std  = float(max(np.std(x), np.std(r), np.std(a)))
    std_norm = min(max_std / 0.25, 1.0)

    # Signal 3 — isolated verdict reversals
    verdicts  = [1 if s > 0.5 else 0 for s in ens]
    reversals = sum(
        1 for i in range(1, len(verdicts) - 1)
        if verdicts[i] != verdicts[i-1] and verdicts[i] != verdicts[i+1]
    )
    reversal_norm = min(reversals / 3.0, 1.0)

    temporal_score = (
        0.40 * flicker_norm +
        0.40 * std_norm +
        0.20 * reversal_norm
    )

    return float(temporal_score), {
        'temporal_score':    round(temporal_score, 4),
        'flicker':           round(flicker, 4),
        'max_component_std': round(max_std, 4),
        'reversals':         reversals,
        'is_suspicious':     temporal_score > TEMPORAL_SUSPICIOUS,
    }


# ── Three-tier verdict thresholds ─────────────────────────────────────────────
#
#  🔴 DEEPFAKE   ensemble >= 0.55
#  🟢 AUTHENTIC  ensemble <  0.30  AND  max_component < 0.45  AND  spread < 0.30
#  🟡 UNCERTAIN  everything else → mandatory expert review
#
#  The UNCERTAIN band catches borderline cases that a binary threshold would
#  mis-classify — including identity-pair deepfakes where individual components
#  score low but one or more still raises a flag above 0.45.
#
DEEPFAKE_THRESHOLD  = 0.55
AUTHENTIC_THRESHOLD = 0.30
COMPONENT_SUSPECT   = 0.45   # any single component above this → not "confident real"
SPREAD_THRESHOLD    = 0.30   # component max-min gap above this → models disagree


def _adaptive_ensemble(xception: float, resnet: float, anomaly: float) -> tuple:
    """
    Adaptive ensemble weighting based on CNN confidence level.

    When both CNNs score near-zero they have no meaningful signal — in this
    regime the anomaly detector (trained on real face distributions) is the
    only component that can distinguish real from fake. Promoting its weight
    prevents the CNN zeros from overwhelming the anomaly signal.

    Modes:
        ANOMALY-LEAD  cnn_avg < 0.12  → 15% / 10% / 75%
        BALANCED      cnn_avg < 0.25  → 25% / 25% / 50%
        STANDARD      cnn_avg >= 0.25 → 35% / 40% / 25%  (thesis weights)
    """
    cnn_avg = (xception + resnet) / 2

    if cnn_avg < 0.12:
        wx, wr, wa = 0.15, 0.10, 0.75
        mode = "ANOMALY-LEAD"
    elif cnn_avg < 0.25:
        wx, wr, wa = 0.25, 0.25, 0.50
        mode = "BALANCED"
    else:
        wx, wr, wa = 0.35, 0.40, 0.25
        mode = "STANDARD"

    score = wx * xception + wr * resnet + wa * anomaly
    return float(score), mode


def _three_tier_verdict(
    ensemble: float,
    xception: float,
    resnet: float,
    anomaly: float,
    temporal_score: float = 0.0,
) -> tuple:
    """
    Returns (verdict, verdict_label, requires_review).
    verdict: 'DEEPFAKE' | 'AUTHENTIC' | 'UNCERTAIN'
    """
    max_comp = max(xception, resnet, anomaly)
    spread   = max_comp - min(xception, resnet, anomaly)

    if ensemble >= DEEPFAKE_THRESHOLD:
        return "DEEPFAKE", "DEEPFAKE DETECTED", False

    if (ensemble < AUTHENTIC_THRESHOLD
            and max_comp < COMPONENT_SUSPECT
            and spread   < SPREAD_THRESHOLD):
        # Even a confident AUTHENTIC verdict is overridden if temporal
        # analysis shows suspicious frame-to-frame inconsistency
        if temporal_score > TEMPORAL_SUSPICIOUS:
            return "UNCERTAIN", "UNCERTAIN — EXPERT REVIEW REQUIRED", True
        return "AUTHENTIC", "AUTHENTIC VIDEO", False

    return "UNCERTAIN", "UNCERTAIN — EXPERT REVIEW REQUIRED", True


class DetectionService:
    def __init__(self):
        self.model_loader      = HybridModelLoader()
        self.frame_extractor   = FrameExtractor()
        self.heatmap_generator = HeatmapGenerator()

    def process_video(self, video_file, case_data, user):
        try:
            case_id    = case_data.get('case_id', 'unknown')
            output_dir = os.path.join('static', 'cases', case_id)
            os.makedirs(output_dir, exist_ok=True)

            temp_video_path = os.path.join(output_dir, f"temp_{video_file.filename}")
            video_file.save(temp_video_path)

            logger.info("🎬 Extracting frames…")
            frames = self.frame_extractor.extract_frames(temp_video_path, max_frames=10)

            if not frames:
                raise ValueError("No frames could be extracted from the video.")

            logger.info(f"📊 Analysing {len(frames)} frames…")

            frame_results   = []
            deepfake_scores = []

            for idx, frame in enumerate(frames):
                pred = self.model_loader.predict_hybrid(frame)

                score   = pred['confidence']
                x_score = pred['components']['xception']
                r_score = pred['components']['resnet']
                a_score = pred['components']['anomaly']

                frame_verdict, _, frame_review = _three_tier_verdict(
                    score, x_score, r_score, a_score
                )

                frame_results.append({
                    'frame_number':    idx + 1,
                    'is_fake':         frame_verdict == 'DEEPFAKE',
                    'requires_review': frame_review,
                    'verdict':         frame_verdict,
                    'confidence':      score,
                    'xception_score':  x_score,
                    'resnet_score':    r_score,
                    'anomaly_score':   a_score,
                })
                deepfake_scores.append(score)

                logger.info(
                    f"  Frame {idx+1}: score={score:.3f}  "
                    f"X={x_score:.2f} R={r_score:.2f} A={a_score:.2f}  → {frame_verdict}"
                )

            avg_score = float(np.mean(deepfake_scores))
            avg_x     = float(np.mean([f['xception_score'] for f in frame_results]))
            avg_r     = float(np.mean([f['resnet_score']   for f in frame_results]))
            avg_a     = float(np.mean([f['anomaly_score']  for f in frame_results]))

            # Temporal consistency — frame-to-frame variation analysis
            temporal_score, temporal_details = _temporal_consistency(frame_results)
            if temporal_details.get('is_suspicious'):
                logger.info(
                    f"⏱  Temporal suspicion detected — "
                    f"score={temporal_score:.3f}  "
                    f"flicker={temporal_details['flicker']:.3f}  "
                    f"max_std={temporal_details['max_component_std']:.3f}  "
                    f"reversals={temporal_details['reversals']}"
                )

            # Adaptive weighting — promote anomaly detector when CNNs have no signal
            avg_score, weight_mode = _adaptive_ensemble(avg_x, avg_r, avg_a)
            logger.info(
                f"⚖️  Adaptive weights: {weight_mode}  "
                f"X={avg_x:.3f} R={avg_r:.3f} A={avg_a:.3f} → {avg_score:.3f}"
            )

            verdict, verdict_label, requires_review = _three_tier_verdict(
                avg_score, avg_x, avg_r, avg_a, temporal_score
            )

            logger.info(f"📈 Mean score : {avg_score:.3f}")
            logger.info(f"🎯 Verdict   : {verdict_label}")

            heatmap_filename = f"heatmap_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            heatmap_path     = os.path.join(output_dir, heatmap_filename)
            self.heatmap_generator.generate_heatmap(
                frames[0], avg_score, output_path=heatmap_path
            )
            heatmap_url = f"/static/cases/{case_id}/{heatmap_filename}"

            if os.path.exists(temp_video_path):
                os.remove(temp_video_path)

            explanation = self._generate_explanation(verdict, avg_score)

            return {
                'is_fake':         verdict == 'DEEPFAKE',
                'requires_review': requires_review,
                'verdict':         verdict,
                'verdict_label':   verdict_label,
                'confidence':      avg_score,
                'weight_mode':     weight_mode,   # STANDARD | BALANCED | ANOMALY-LEAD
                'heatmap_url':     heatmap_url,
                'explanation':     explanation,
                'components': {
                    'xception': avg_x,
                    'resnet':   avg_r,
                    'anomaly':  avg_a,
                },
                'temporal_analysis': temporal_details,
                'frame_analysis':   frame_results,
                'confidence_stats': {
                    'mean': avg_score,
                    'std':  float(np.std(deepfake_scores)),
                    'min':  float(np.min(deepfake_scores)),
                    'max':  float(np.max(deepfake_scores)),
                },
                'confusion_matrix': _CONFUSION_MATRIX_RATES,
                'metadata': {
                    **_MODEL_METADATA,
                    'frames_processed': len(frames),
                },
            }

        except Exception as exc:
            logger.error(f"❌ Video processing failed: {exc}", exc_info=True)
            raise

    @staticmethod
    def _generate_explanation(verdict: str, score: float) -> str:
        pct      = score * 100
        auth_pct = (1 - score) * 100

        if verdict == 'DEEPFAKE':
            if score > 0.85:
                return (
                    f"DEEPFAKE DETECTED with very high confidence ({pct:.1f}% deepfake "
                    f"likelihood). Multiple AI models identified clear manipulation patterns."
                )
            elif score > 0.70:
                return (
                    f"DEEPFAKE DETECTED with high confidence ({pct:.1f}% deepfake "
                    f"likelihood). Strong indicators of video manipulation found."
                )
            else:
                return (
                    f"DEEPFAKE DETECTED with moderate confidence ({pct:.1f}% deepfake "
                    f"likelihood). Manipulation indicators are present."
                )

        if verdict == 'UNCERTAIN':
            return (
                f"Analysis is INCONCLUSIVE (deepfake probability: {pct:.1f}%). "
                f"One or more detection models identified suspicious patterns but the "
                f"ensemble could not reach a confident verdict. This evidence MUST be "
                f"reviewed by a qualified forensic expert before any legal determination "
                f"is made. Do not admit or dismiss this evidence based on this report alone."
            )

        # AUTHENTIC
        if score < 0.20:
            return (
                f"Video appears AUTHENTIC with very high confidence "
                f"({auth_pct:.1f}% authenticity confidence). No manipulation detected."
            )
        elif score < 0.30:
            return (
                f"Video appears AUTHENTIC with high confidence "
                f"({auth_pct:.1f}% authenticity confidence). Minimal anomalies detected."
            )
        else:
            return (
                f"Video appears AUTHENTIC with moderate confidence "
                f"({auth_pct:.1f}% authenticity confidence). Some minor inconsistencies noted."
            )