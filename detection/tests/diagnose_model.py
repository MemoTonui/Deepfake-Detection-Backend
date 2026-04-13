#!/usr/bin/env python3
"""
Diagnostic script to understand what your model is actually outputting
Run this to see real model outputs and debug the issue
"""

import numpy as np
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from detection.processors.model_loader import HybridModelLoader
    print("✅ Successfully imported HybridModelLoader")
except ImportError as e:
    print(f"❌ Failed to import HybridModelLoader: {e}")
    print("Make sure you're running this from the backend directory")
    sys.exit(1)

def diagnose_model_output():
    """Test what the model actually outputs for different inputs"""
    
    print("\n" + "="*70)
    print("MODEL OUTPUT DIAGNOSTIC")
    print("="*70)
    
    try:
        # Load the model
        print("\n🔄 Loading model...")
        model = HybridModelLoader()
        print("✅ Model loaded successfully")
        
        # Test with different types of frames
        test_frames = {
            "Random noise (should be flagged as anomaly)": np.random.rand(224, 224, 3).astype(np.float32),
            "Mostly black frame": np.zeros((224, 224, 3), dtype=np.float32),
            "Mostly white frame": np.ones((224, 224, 3), dtype=np.float32),
            "Normal-looking frame": np.full((224, 224, 3), 0.5, dtype=np.float32) + np.random.normal(0, 0.1, (224, 224, 3)).astype(np.float32),
        }
        
        print("\n" + "-"*70)
        print("Testing different frame types:")
        print("-"*70)
        
        for description, frame in test_frames.items():
            print(f"\nTest: {description}")
            print(f"  Frame shape: {frame.shape}")
            print(f"  Frame dtype: {frame.dtype}")
            print(f"  Frame value range: [{frame.min():.3f}, {frame.max():.3f}]")
            
            try:
                # Get model prediction
                result = model.predict_hybrid(frame)
                
                print(f"\n  Model Output:")
                print(f"    Raw result keys: {list(result.keys())}")
                print(f"    is_fake: {result.get('is_fake', 'NOT FOUND')}")
                print(f"    confidence: {result.get('confidence', 'NOT FOUND'):.3f}")
                print(f"    verdict: {result.get('verdict', 'NOT FOUND')}")
                
                if 'components' in result:
                    print(f"\n  Component scores:")
                    print(f"    Xception: {result['components']['xception']:.3f}")
                    print(f"    ResNet: {result['components']['resnet']:.3f}")
                    print(f"    Anomaly: {result['components']['anomaly']:.3f}")
                
                # Apply the detection logic
                confidence_score = result.get('confidence', 0)
                should_be_fake = confidence_score > 0.5
                
                print(f"\n  Interpretation:")
                print(f"    Confidence score: {confidence_score:.3f}")
                print(f"    Should be marked as: {'DEEPFAKE' if should_be_fake else 'AUTHENTIC'}")
                print(f"    Model says is_fake: {result.get('is_fake')}")
                
                # Check if logic is correct
                if result.get('is_fake') == should_be_fake:
                    print(f"    ✅ Logic is correct")
                else:
                    print(f"    ❌ LOGIC MISMATCH! Model says {result.get('is_fake')} but should be {should_be_fake}")
                
            except Exception as e:
                print(f"  ❌ Error processing frame: {e}")
        
        # Test with a real video frame simulation
        print("\n" + "="*70)
        print("MULTI-FRAME AVERAGING TEST")
        print("="*70)
        
        # Simulate processing multiple frames
        print("\nSimulating video with 5 frames...")
        frame_scores = []
        
        for i in range(5):
            # Create slightly different frames
            test_frame = np.full((224, 224, 3), 0.5, dtype=np.float32) + \
                        np.random.normal(0, 0.1 + i*0.02, (224, 224, 3)).astype(np.float32)
            test_frame = np.clip(test_frame, 0, 1)
            
            result = model.predict_hybrid(test_frame)
            score = result.get('confidence', 0)
            frame_scores.append(score)
            
            print(f"  Frame {i+1}: score={score:.3f}, verdict={'FAKE' if score > 0.5 else 'REAL'}")
        
        avg_score = np.mean(frame_scores)
        final_is_fake = avg_score > 0.5
        
        print(f"\nFinal Analysis:")
        print(f"  Average score: {avg_score:.3f}")
        print(f"  Final verdict: {'DEEPFAKE' if final_is_fake else 'AUTHENTIC'}")
        print(f"  Confidence in {'deepfake' if final_is_fake else 'authenticity'}: {avg_score if final_is_fake else (1-avg_score):.1%}")
        
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")
        import traceback
        traceback.print_exc()
        
        print("\n" + "="*70)
        print("TROUBLESHOOTING TIPS:")
        print("="*70)
        print("""
1. Make sure all model files exist in the 'models/' directory:
   - hybrid_Xception_final.h5
   - hybrid_ResNet50V2.h5
   - hybrid_detector_final.pkl

2. Check that TensorFlow is installed:
   pip install tensorflow

3. Run from the backend directory:
   cd ~/StudioProjects/deepfake-detection/backend
   python test_detection_logic.py

4. If the anomaly detector is failing, regenerate it:
   python create_anomaly_detector.py
        """)

if __name__ == "__main__":
    # First run the logic test
    print("Running logic test first...")
    import test_detection_logic
    test_detection_logic.test_deepfake_detection()
    
    print("\n" + "="*70)
    print("\nNow testing actual model output...")
    diagnose_model_output()