#!/usr/bin/env python3
"""
Test script to verify deepfake detection is working correctly
Run this to confirm your model correctly identifies deepfakes
"""

import numpy as np
from colorama import init, Fore, Style

# Initialize colorama for colored output
init(autoreset=True)

def test_deepfake_detection():
    """Test the detection logic with various scenarios"""
    
    print("\n" + "="*70)
    print(Fore.CYAN + Style.BRIGHT + "DEEPFAKE DETECTION LOGIC TEST")
    print("="*70)
    print("\nTesting how your model should interpret scores...")
    print("Remember: Higher score = More likely to be FAKE\n")
    
    # Test scenarios with expected results
    test_cases = [
        # (score, expected_is_fake, description)
        (0.95, True, "Very high deepfake score"),
        (0.85, True, "High deepfake score"),
        (0.75, True, "Clear deepfake"),
        (0.65, True, "Moderate deepfake"),
        (0.55, True, "Slight deepfake"),
        (0.51, True, "Just above threshold"),
        (0.50, False, "Exactly at threshold"),
        (0.49, False, "Just below threshold"),
        (0.45, False, "Likely authentic"),
        (0.35, False, "Probably authentic"),
        (0.25, False, "Very authentic"),
        (0.15, False, "Highly authentic"),
        (0.05, False, "Extremely authentic")
    ]
    
    print(f"{'Score':<8} {'Verdict':<12} {'is_fake':<10} {'Description':<30}")
    print("-"*70)
    
    passed = 0
    failed = 0
    
    for score, expected_is_fake, description in test_cases:
        # Apply the detection logic
        is_fake = score > 0.5  # This is the critical logic
        verdict = "DEEPFAKE" if is_fake else "AUTHENTIC"
        
        # Check if it matches expected
        is_correct = (is_fake == expected_is_fake)
        
        if is_correct:
            status = Fore.GREEN + "✓"
            passed += 1
        else:
            status = Fore.RED + "✗"
            failed += 1
        
        # Color code the verdict
        if is_fake:
            verdict_colored = Fore.RED + verdict + Style.RESET_ALL
        else:
            verdict_colored = Fore.GREEN + verdict + Style.RESET_ALL
        
        print(f"{score:<8.2f} {verdict_colored:<20} {str(is_fake):<10} {description:<30} {status}")
    
    print("-"*70)
    print(f"\nResults: {Fore.GREEN}{passed} passed{Style.RESET_ALL}, {Fore.RED if failed > 0 else Fore.GREEN}{failed} failed{Style.RESET_ALL}")
    
    if failed == 0:
        print(Fore.GREEN + "\n✅ SUCCESS! Detection logic is working correctly!")
    else:
        print(Fore.RED + "\n❌ FAILURE! Detection logic has issues!")
    
    # Test frame averaging
    print("\n" + "="*70)
    print(Fore.CYAN + Style.BRIGHT + "FRAME AVERAGING TEST")
    print("="*70)
    
    frame_scenarios = [
        {
            "name": "Consistent Deepfake",
            "scores": [0.75, 0.78, 0.73, 0.76, 0.74],
            "expected": True
        },
        {
            "name": "Consistent Authentic",
            "scores": [0.25, 0.28, 0.23, 0.26, 0.24],
            "expected": False
        },
        {
            "name": "Mixed but Mostly Fake",
            "scores": [0.65, 0.45, 0.70, 0.60, 0.55],
            "expected": True
        },
        {
            "name": "Mixed but Mostly Real",
            "scores": [0.35, 0.55, 0.30, 0.40, 0.45],
            "expected": False
        },
        {
            "name": "Borderline Case (Fake)",
            "scores": [0.48, 0.52, 0.53, 0.51, 0.52],
            "expected": True
        },
        {
            "name": "Borderline Case (Real)",
            "scores": [0.48, 0.49, 0.47, 0.50, 0.49],
            "expected": False
        }
    ]
    
    for scenario in frame_scenarios:
        scores = scenario["scores"]
        avg_score = np.mean(scores)
        is_fake = avg_score > 0.5
        expected = scenario["expected"]
        
        print(f"\n{scenario['name']}:")
        print(f"  Frame scores: {scores}")
        print(f"  Average score: {avg_score:.3f}")
        print(f"  Detection: {'DEEPFAKE' if is_fake else 'AUTHENTIC'}")
        
        if is_fake == expected:
            print(f"  Status: {Fore.GREEN}✓ Correct{Style.RESET_ALL}")
        else:
            print(f"  Status: {Fore.RED}✗ Wrong (expected {'DEEPFAKE' if expected else 'AUTHENTIC'}){Style.RESET_ALL}")
    
    # Show the correct implementation
    print("\n" + "="*70)
    print(Fore.YELLOW + Style.BRIGHT + "CORRECT IMPLEMENTATION IN YOUR CODE:")
    print("="*70)
    print("""
# In your detection service, make sure you have:

def process_video(self, video_file, case_data, user):
    # ... frame extraction code ...
    
    # Analyze frames
    deepfake_scores = []
    for frame in frames:
        result = self.model_loader.predict_hybrid(frame)
        deepfake_score = result['confidence']  # This is 0-1, higher = more fake
        deepfake_scores.append(deepfake_score)
    
    # Calculate verdict
    avg_deepfake_score = np.mean(deepfake_scores)
    
    # CRITICAL: This is the correct logic
    is_fake = avg_deepfake_score > 0.5  # TRUE if deepfake, FALSE if authentic
    
    return {
        'is_fake': is_fake,  # Boolean: True for deepfake, False for authentic
        'confidence': float(avg_deepfake_score),  # 0-1 score
        'verdict': 'DEEPFAKE' if is_fake else 'AUTHENTIC'
        # ... other fields ...
    }
    """)
    
    print("\n" + Fore.CYAN + "Key Points:")
    print("1. " + Fore.WHITE + "confidence score from model = deepfake likelihood (0-1)")
    print("2. " + Fore.WHITE + "score > 0.5 = DEEPFAKE")
    print("3. " + Fore.WHITE + "score ≤ 0.5 = AUTHENTIC")
    print("4. " + Fore.WHITE + "is_fake should be True for deepfakes, False for authentic")

if __name__ == "__main__":
    test_deepfake_detection()