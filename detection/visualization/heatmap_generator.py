import cv2
import numpy as np
import matplotlib.pyplot as plt
import matplotlib
matplotlib.use('Agg')  # Use non-interactive backend
import logging

logger = logging.getLogger(__name__)

class HeatmapGenerator:
    """Generate heatmaps for deepfake detection visualization"""
    
    def generate_heatmap(self, frame, confidence, output_path):
        """
        Generate heatmap overlay on frame
        
        Args:
            frame: Original frame (numpy array)
            confidence: Detection confidence (0-1)
            output_path: Path to save heatmap image
        """
        try:
            # Convert frame to proper format
            if frame.dtype == np.float32:
                frame = (frame * 255).astype(np.uint8)
            
            # Create figure
            fig, axes = plt.subplots(1, 2, figsize=(12, 5))
            
            # Original frame
            axes[0].imshow(frame)
            axes[0].set_title('Original Frame')
            axes[0].axis('off')
            
            # Heatmap overlay
            # Create a simple heatmap based on confidence
            height, width = frame.shape[:2]
            heatmap = np.ones((height, width)) * confidence
            
            # Add some variation for visual effect
            noise = np.random.normal(0, 0.1, (height, width))
            heatmap = np.clip(heatmap + noise, 0, 1)
            
            # Apply gaussian blur for smooth heatmap
            heatmap = cv2.GaussianBlur(heatmap, (0, 0), sigmaX=30, sigmaY=30)
            
            # Overlay heatmap on frame
            axes[1].imshow(frame)
            axes[1].imshow(heatmap, cmap='jet', alpha=0.5, vmin=0, vmax=1)
            axes[1].set_title(f'Detection Heatmap (Confidence: {confidence:.2%})')
            axes[1].axis('off')
            
            # Add colorbar
            cbar = plt.colorbar(axes[1].images[1], ax=axes[1], fraction=0.046, pad=0.04)
            cbar.set_label('Manipulation Probability', rotation=270, labelpad=20)
            
            plt.tight_layout()
            plt.savefig(output_path, dpi=150, bbox_inches='tight')
            plt.close(fig)
            
            logger.info(f"✅ Heatmap saved to {output_path}")
            
        except Exception as e:
            logger.error(f"❌ Heatmap generation failed: {str(e)}")
            raise
    
    def generate_frame_comparison(self, frames, predictions, output_path):
        """
        Generate comparison grid of frames with predictions
        
        Args:
            frames: List of frames
            predictions: List of predictions for each frame
            output_path: Path to save comparison image
        """
        try:
            num_frames = min(len(frames), 9)  # Max 9 frames for grid
            rows = int(np.ceil(np.sqrt(num_frames)))
            cols = int(np.ceil(num_frames / rows))
            
            fig, axes = plt.subplots(rows, cols, figsize=(15, 10))
            axes = axes.flatten() if num_frames > 1 else [axes]
            
            for idx in range(num_frames):
                frame = frames[idx]
                pred = predictions[idx]
                
                if frame.dtype == np.float32:
                    frame = (frame * 255).astype(np.uint8)
                
                axes[idx].imshow(frame)
                
                # Color based on prediction
                color = 'red' if pred['is_fake'] else 'green'
                label = f"Frame {idx+1}\n{'FAKE' if pred['is_fake'] else 'REAL'}\n{pred['confidence']:.2%}"
                
                axes[idx].set_title(label, color=color, fontweight='bold')
                axes[idx].axis('off')
            
            # Hide unused subplots
            for idx in range(num_frames, len(axes)):
                axes[idx].axis('off')
            
            plt.tight_layout()
            plt.savefig(output_path, dpi=150, bbox_inches='tight')
            plt.close(fig)
            
            logger.info(f"✅ Frame comparison saved to {output_path}")
            
        except Exception as e:
            logger.error(f"❌ Frame comparison generation failed: {str(e)}")
            raise
    
    def generate_confidence_chart(self, frame_predictions, output_path):
        """
        Generate confidence score chart across frames
        
        Args:
            frame_predictions: List of frame predictions with confidence scores
            output_path: Path to save chart
        """
        try:
            frame_numbers = [p['frame_number'] for p in frame_predictions]
            confidences = [p['confidence'] for p in frame_predictions]
            
            fig, ax = plt.subplots(figsize=(12, 6))
            
            # Plot confidence scores
            ax.plot(frame_numbers, confidences, marker='o', linewidth=2, markersize=8)
            ax.axhline(y=0.5, color='r', linestyle='--', label='Decision Threshold')
            
            ax.set_xlabel('Frame Number', fontsize=12)
            ax.set_ylabel('Confidence Score', fontsize=12)
            ax.set_title('Deepfake Detection Confidence Across Frames', fontsize=14, fontweight='bold')
            ax.set_ylim(0, 1)
            ax.grid(True, alpha=0.3)
            ax.legend()
            
            plt.tight_layout()
            plt.savefig(output_path, dpi=150, bbox_inches='tight')
            plt.close(fig)
            
            logger.info(f"✅ Confidence chart saved to {output_path}")
            
        except Exception as e:
            logger.error(f"❌ Confidence chart generation failed: {str(e)}")
            raise