import os
from werkzeug.utils import secure_filename
from config import Config
import tempfile
import cv2
import numpy as np

class VideoProcessor:
    def __init__(self):
        self.upload_folder = Config.UPLOAD_FOLDER
        self.allowed_extensions = Config.ALLOWED_EXTENSIONS

    def save_file(self, file):
        """Save uploaded file to temporary location"""
        if not file or file.filename == '':
            raise ValueError("No selected file")
            
        if not self.allowed_file(file.filename):
            raise ValueError("Unsupported file format")

        filename = secure_filename(file.filename)
        temp_path = os.path.join(self.upload_folder, filename)
        file.save(temp_path)
        return temp_path

    def extract_frames(self, video_path, num_frames=5, target_size=(224, 224)):
        """Extract frames from video"""
        frames = []
        try:
            cap = cv2.VideoCapture(video_path)
            if not cap.isOpened():
                raise ValueError("Could not open video file")
                
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            if total_frames == 0:
                raise ValueError("Video contains no frames")
                
            frame_indices = np.linspace(0, total_frames - 1, num_frames, dtype=int)
            
            for idx in frame_indices:
                cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                ret, frame = cap.read()
                if ret:
                    frame = cv2.resize(frame, target_size)
                    frame = frame.astype(np.float32) / 255.0
                    frames.append(frame)
                else:
                    if frames:
                        frames.append(frames[-1].copy())
                    else:
                        raise ValueError("Failed to read frames")
                        
            cap.release()
            
            while len(frames) < num_frames:
                frames.append(frames[-1].copy())
                
            return np.array(frames)
            
        except Exception as e:
            raise RuntimeError(f"Video processing error: {str(e)}")

    def cleanup(self, filepath):
        """Remove temporary files"""
        try:
            if os.path.exists(filepath):
                os.remove(filepath)
        except Exception as e:
            print(f"Warning: Could not remove temp file {filepath}: {str(e)}")