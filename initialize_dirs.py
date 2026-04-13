import os
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def create_directories():
    """Create all required directories for the application"""
    directories = [
        'static/uploads',
        'static/heatmaps',
        'static/casefiles',
        'models',
        'logs'
    ]
    
    for directory in directories:
        os.makedirs(directory, exist_ok=True)
        logger.info(f"✅ Created/verified directory: {directory}")

if __name__ == "__main__":
    create_directories()
    print("\n✅ All directories initialized successfully!")