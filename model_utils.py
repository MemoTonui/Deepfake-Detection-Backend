import tensorflow as tf
import numpy as np
import cv2

class GradCAM:
    def __init__(self, model, layer_name="top_conv"):
        """
        Initialize with trained model and target layer.
        
        :param model: Your trained Keras model
        :param layer_name: Name of final convolutional layer in EfficientNet
        """
        self.model = model
        self.layer_name = layer_name
        
        # Create submodel that outputs both conv layer activations and predictions
        self.grad_model = tf.keras.models.Model(
            inputs=model.inputs,
            outputs=[model.get_layer(layer_name).output, model.output]
        )

    def compute_heatmap(self, img_input, seq_input, class_idx=None):
        """
        Compute heatmap for an input frame and its sequence.
        
        :param img_input: Preprocessed single frame (1, 224, 224, 3)
        :param seq_input: Preprocessed video sequence (1, 5, 224, 224, 3)
        :return: Normalized heatmap array
        """
        with tf.GradientTape() as tape:
            # Forward pass using LIST input format
            conv_outputs, predictions = self.grad_model({
            "encoder_input": img_input,
            "seq_input": seq_input
        })
            
            # Use predicted class if none specified
            if class_idx is None:
                class_idx = 0 if predictions[0][0] > 0.5 else 1

            # Compute gradients
            loss = predictions[:, class_idx]
            grads = tape.gradient(loss, conv_outputs)
            pooled_grads = tf.reduce_mean(grads, axis=(0, 1, 2))

            # Apply heatmap
            heatmap = tf.reduce_sum(tf.multiply(pooled_grads, conv_outputs), axis=-1)
            heatmap = np.maximum(heatmap, 0)  # ReLU
            heatmap = (heatmap - np.min(heatmap)) / (np.max(heatmap) - np.min(heatmap) + 1e-8)

            return heatmap[0]  # Remove batch dimension



    def overlay_heatmap(self, heatmap, original_img, alpha=0.4):
        """
        Overlay heatmap on original image for visualization.
        
        :param heatmap: Raw heatmap array from compute_heatmap()
        :param original_img: Original RGB image (without batch dimension)
        :param alpha: Transparency for overlay (0.4 = 40% heatmap)
        :return: Blended image with heatmap overlay
        """
        # Resize heatmap to match original image
        heatmap = cv2.resize(heatmap, (original_img.shape[1], original_img.shape[0]))
        
        # Convert to 8-bit and apply color map
        heatmap = np.uint8(255 * heatmap)
        heatmap = cv2.applyColorMap(heatmap, cv2.COLORMAP_JET)
        
        # Blend with original image
        superimposed_img = cv2.addWeighted(original_img, alpha, heatmap, 1 - alpha, 0)
        
        return superimposed_img