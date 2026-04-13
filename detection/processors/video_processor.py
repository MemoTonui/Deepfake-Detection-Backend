import cv2
import numpy as np
import os
from werkzeug.utils import secure_filename
from config import Config
import logging

logger = logging.getLogger(__name__)

class VideoProcessor:
    """Handles video processing and frame extraction"""
    
    def __init__(self):
        self.upload_folder = Config.UPLOAD_FOLDER
        self.allowed_extensions = Config.ALLOWED_EXTENSIONS
        # Create upload folder if it doesn't exist
        os.makedirs(self.upload_folder, exist_ok=True)
        logger.info(f"Upload folder initialized: {self.upload_folder}")

    def allowed_file(self, filename):
        """Check if the file has an allowed extension"""
        return ('.' in filename and 
                filename.rsplit('.', 1)[1].lower() in self.allowed_extensions)
    
    def save_file(self, file):
        if not file or file.filename == '':
            raise ValueError("No file selected")
        
        if not self.allowed_file(file.filename):
            raise ValueError(f"Unsupported file format. Allowed: {self.allowed_extensions}")
        
        # Ensure upload folder exists
        os.makedirs(self.upload_folder, exist_ok=True)
        
        filename = secure_filename(file.filename)
        temp_path = os.path.join(self.upload_folder, filename)
        
        # Log the path for debugging
        logger.info(f"Saving file to: {temp_path}")
        
        file.save(temp_path)
        return temp_path
    
    def extract_frames(self, video_path, num_frames=5, target_size=(224, 224)):
        """Robust frame extraction with comprehensive validation"""
        frames = []
        cap = None
        try:
            # Validate file first
            if not os.path.exists(video_path):
                raise ValueError(f"File does not exist: {video_path}")
                
            cap = cv2.VideoCapture(video_path)
            if not cap.isOpened():
                raise ValueError("Could not open video file")
                
            # Check for valid video stream
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            if total_frames <= 0:
                raise ValueError("Video contains no frames")
                
            # Select frame indices
            frame_indices = np.linspace(0, total_frames - 1, num_frames, dtype=int)
            
            for idx in frame_indices:
                cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                ret, frame = cap.read()
                if not ret:
                    if frames:  # Use last good frame if available
                        frames.append(frames[-1].copy())
                        continue
                    raise ValueError(f"Failed to read frame at position {idx}")
                
                # Process frame
                frame = cv2.resize(frame, target_size)
                frame = frame.astype(np.float32) / 255.0
                frames.append(frame)
                
            # Ensure we got the requested number of frames
            while len(frames) < num_frames:
                frames.append(frames[-1].copy())
                
            return np.array(frames)
            
        except Exception as e:
            logger.error(f"Video processing error: {str(e)}")
            raise
        finally:
            if cap is not None:
                cap.release()

    def cleanup(self, filepath):
        """Remove temporary files"""
        try:
            if os.path.exists(filepath):
                os.remove(filepath)
                logger.info(f"Cleaned up temporary file: {filepath}")
        except Exception as e:
            logger.warning(f"Could not remove temp file {filepath}: {str(e)}")