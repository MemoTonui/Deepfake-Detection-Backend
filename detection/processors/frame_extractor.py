import cv2
import numpy as np
import logging

logger = logging.getLogger(__name__)

class FrameExtractor:
    """Extract frames from video for analysis"""
    
    def __init__(self, target_size=(224, 224)):
        self.target_size = target_size
    
    def extract_frames(self, video_path, max_frames=10, skip_frames=30):
        """
        Extract frames from video file
        
        Args:
            video_path: Path to video file
            max_frames: Maximum number of frames to extract
            skip_frames: Number of frames to skip between extractions
            
        Returns:
            List of preprocessed frames
        """
        try:
            cap = cv2.VideoCapture(video_path)
            
            if not cap.isOpened():
                raise ValueError(f"Could not open video file: {video_path}")
            
            frames = []
            frame_count = 0
            extracted_count = 0
            
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            logger.info(f"📹 Video has {total_frames} total frames")
            
            while True:
                ret, frame = cap.read()
                
                if not ret:
                    break
                
                # Skip frames for faster processing
                if frame_count % skip_frames == 0:
                    # Preprocess frame
                    processed_frame = self._preprocess_frame(frame)
                    frames.append(processed_frame)
                    extracted_count += 1
                    
                    if extracted_count >= max_frames:
                        break
                
                frame_count += 1
            
            cap.release()
            
            logger.info(f"✅ Extracted {len(frames)} frames from video")
            
            return frames
            
        except Exception as e:
            logger.error(f"❌ Frame extraction failed: {str(e)}")
            raise
    
    def _preprocess_frame(self, frame):
        """
        Preprocess frame for model input
        
        Args:
            frame: Raw frame from video
            
        Returns:
            Preprocessed frame normalized for model
        """
        # Resize to target size
        resized = cv2.resize(frame, self.target_size)
        
        # Convert BGR to RGB
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
        
        # Normalize to [0, 1]
        normalized = rgb.astype(np.float32) / 255.0
        
        return normalized
    
    def extract_frames_at_intervals(self, video_path, num_frames=10):
        """
        Extract frames at regular intervals throughout the video
        
        Args:
            video_path: Path to video file
            num_frames: Number of frames to extract
            
        Returns:
            List of preprocessed frames
        """
        try:
            cap = cv2.VideoCapture(video_path)
            
            if not cap.isOpened():
                raise ValueError(f"Could not open video file: {video_path}")
            
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            
            if total_frames < num_frames:
                logger.warning(f"Video has only {total_frames} frames, extracting all")
                num_frames = total_frames
            
            # Calculate frame indices to extract
            indices = np.linspace(0, total_frames - 1, num_frames, dtype=int)
            
            frames = []
            
            for idx in indices:
                cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                ret, frame = cap.read()
                
                if ret:
                    processed_frame = self._preprocess_frame(frame)
                    frames.append(processed_frame)
            
            cap.release()
            
            logger.info(f"✅ Extracted {len(frames)} frames at regular intervals")
            
            return frames
            
        except Exception as e:
            logger.error(f"❌ Frame extraction failed: {str(e)}")
            raise