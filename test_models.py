# test_models.py
import tensorflow as tf
import numpy as np
from config import Config

# Load models
print("Loading models...")
xception = tf.keras.models.load_model(Config.XCEPTION_MODEL, compile=False)
resnet = tf.keras.models.load_model(Config.RESNET_MODEL, compile=False)

print(f"\nXception:")
print(f"  Input shape: {xception.input_shape}")
print(f"  Output shape: {xception.output_shape}")
xception.summary()

print(f"\nResNet:")
print(f"  Input shape: {resnet.input_shape}")
print(f"  Output shape: {resnet.output_shape}")
resnet.summary()

# Test with dummy data
dummy_frame = np.random.rand(1, 224, 224, 3).astype(np.float32)

xception_out = xception.predict(dummy_frame, verbose=0)
resnet_out = resnet.predict(dummy_frame, verbose=0)

print(f"\nTest predictions:")
print(f"  Xception output: {xception_out}")
print(f"  Xception shape: {xception_out.shape}")
print(f"  ResNet output: {resnet_out}")
print(f"  ResNet shape: {resnet_out.shape}")