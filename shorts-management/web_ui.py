#!/usr/bin/env python3
"""
YouTube Shorts Processing Web UI
Simple web interface to manage video processing
"""

import os
import json
import shutil
import subprocess
import threading
import sys
from datetime import datetime
from flask import Flask, render_template, request, jsonify

# Add parent directory to Python path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

app = Flask(__name__)

# The page has no sign-in. Without this list, a website could point its own
# domain at this machine and use the page through the visitor's browser.
app.config["TRUSTED_HOSTS"] = ["localhost", "127.0.0.1"] + [
    h.strip() for h in os.getenv("WEB_UI_ALLOWED_HOSTS", "").split(",") if h.strip()
]


@app.before_request
def only_json_posts():
    """Browsers let other sites send plain forms here, but not JSON."""
    if request.method == "POST" and not request.is_json:
        return jsonify({'success': False, 'message': 'Send JSON'}), 415


@app.after_request
def no_framing(response):
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def positive_int(value):
    """True for whole numbers from 1 up. bool counts as int in Python, so it is excluded."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


# Configuration
VIDEOS_FILE = "videos_today.json"
PROCESSED_FILE = "processed.json"
QUEUE_FILE = "video_queue.json"
SHORTS_UPDATER = "shorts_updater.py"

# Set OpenAI API key from environment
if os.getenv("OPENAI_API_KEY"):
    os.environ["OPENAI_API_KEY"] = os.getenv("OPENAI_API_KEY")

class ProcessingManager:
    def __init__(self):
        self.current_process = None
        self.processing_log = []
        self.is_processing = False
        self.exit_code = None
        self.stopped = False
        self.lock = threading.Lock()
    
    def start_processing(self, limit=None, dry_run=False):
        cmd = [sys.executable, SHORTS_UPDATER, "--input", VIDEOS_FILE]
        if limit:
            cmd.extend(["--limit", str(limit)])
        if dry_run:
            cmd.append("--dry-run")
        
        # Two clicks at once must not start two runs
        with self.lock:
            if self.is_processing:
                return False, "Already processing"
            self.is_processing = True
        self.processing_log = []
        self.exit_code = None
        self.stopped = False
        
        def run_process():
            try:
                # Set environment variables for the subprocess
                env = os.environ.copy()
                if os.getenv("OPENAI_API_KEY"):
                    env["OPENAI_API_KEY"] = os.getenv("OPENAI_API_KEY")
                
                # Set PYTHONPATH to include parent directory
                python_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                if "PYTHONPATH" in env:
                    env["PYTHONPATH"] = f"{python_path}:{env['PYTHONPATH']}"
                else:
                    env["PYTHONPATH"] = python_path
                
                process = subprocess.Popen(
                    cmd, 
                    stdout=subprocess.PIPE, 
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                    universal_newlines=True,
                    env=env,
                    cwd=os.getcwd()  # Ensure we're in the right directory
                )
                self.current_process = process
                
                for line in process.stdout:
                    self.processing_log.append({
                        'timestamp': datetime.now().isoformat(),
                        'message': line.strip()
                    })
                
                self.exit_code = process.wait()
                self.is_processing = False
                self.current_process = None
                
            except Exception as e:
                self.processing_log.append({
                    'timestamp': datetime.now().isoformat(),
                    'message': f"Error: {str(e)}"
                })
                self.exit_code = 1
                self.is_processing = False
                self.current_process = None
        
        thread = threading.Thread(target=run_process)
        thread.daemon = True
        thread.start()
        
        return True, "Processing started"
    
    def stop_processing(self):
        if self.current_process:
            # run_process clears is_processing once the process has ended
            self.stopped = True
            self.current_process.terminate()
            return True, "Processing stopped"
        return False, "No process running"
    
    def get_status(self):
        return {
            'is_processing': self.is_processing,
            'stopped': self.stopped,
            'exit_code': self.exit_code,
            'log_total': len(self.processing_log),
            'log': self.processing_log[-200:]
        }

manager = ProcessingManager()

def get_video_stats():
    """Get statistics about videos"""
    stats = {
        'total_videos': 0,
        'processed_videos': 0,
        'queue_videos': 0
    }
    
    # Count videos in main file
    if os.path.exists(VIDEOS_FILE):
        try:
            with open(VIDEOS_FILE, 'r') as f:
                videos = json.load(f)
                stats['total_videos'] = len(videos)
        except (OSError, ValueError):
            pass
    
    # Count processed videos
    if os.path.exists(PROCESSED_FILE):
        try:
            with open(PROCESSED_FILE, 'r') as f:
                processed = json.load(f)
                stats['processed_videos'] = len(processed)
        except (OSError, ValueError):
            pass
    
    # Count queue videos
    if os.path.exists(QUEUE_FILE):
        try:
            with open(QUEUE_FILE, 'r') as f:
                queue = json.load(f)
                stats['queue_videos'] = len(queue)
        except (OSError, ValueError):
            pass
    
    return stats

@app.route('/')
def index():
    stats = get_video_stats()
    status = manager.get_status()
    # Pass datetime to the template
    return render_template('index.html', 
                         stats=stats, 
                         status=status, 
                         datetime=datetime)

@app.route('/api/start', methods=['POST'])
def start_processing():
    data = request.get_json()
    limit = data.get('limit')
    dry_run = bool(data.get('dry_run', False))
    if limit is not None and not positive_int(limit):
        return jsonify({'success': False, 'message': 'Limit must be 1 or more'}), 400
    
    success, message = manager.start_processing(limit, dry_run)
    return jsonify({'success': success, 'message': message})

@app.route('/api/stop', methods=['POST'])
def stop_processing():
    success, message = manager.stop_processing()
    return jsonify({'success': success, 'message': message})

@app.route('/api/status')
def get_processing_status():
    return jsonify(manager.get_status())

@app.route('/api/resume', methods=['POST'])
def resume_from():
    data = request.get_json()
    video_number = data.get('video_number')
    if not positive_int(video_number):
        return jsonify({'success': False, 'message': 'Video number must be 1 or more'}), 400
    if manager.is_processing:
        return jsonify({'success': False, 'message': 'Stop the current run first'}), 409
    start_index = video_number - 1
    
    try:
        if os.path.exists(VIDEOS_FILE):
            with open(VIDEOS_FILE, 'r') as f:
                videos = json.load(f)
            
            if start_index >= len(videos):
                return jsonify({'success': False, 'message': f'There are only {len(videos)} videos'})
            
            # Keep only videos from start_index onward
            remaining_videos = videos[start_index:]
            
            # The earlier videos leave the list, so keep the full one
            shutil.copyfile(VIDEOS_FILE, VIDEOS_FILE + '.backup')
            with open(VIDEOS_FILE, 'w') as f:
                json.dump(remaining_videos, f, indent=2, ensure_ascii=False)
            
            return jsonify({
                'success': True, 
                'message': f'{len(remaining_videos)} videos left, starting at number {video_number}. The full list is in {VIDEOS_FILE}.backup.'
            })
        else:
            return jsonify({'success': False, 'message': 'Videos file not found'})
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error: {str(e)}'})

@app.route('/api/stats')
def get_stats():
    return jsonify(get_video_stats())

if __name__ == '__main__':
    # The page has no sign-in and debug mode can run any code, so it stays
    # on this machine. debug=False also overrides FLASK_DEBUG in .env, which Flask reads.
    app.run(host=os.getenv("WEB_UI_HOST", "127.0.0.1"), port=5000, debug=False)
