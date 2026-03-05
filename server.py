from flask import Flask, render_template, jsonify, request
from flask_socketio import SocketIO, emit
import json
import os
import asyncio
import threading
from scraper import state, run_scraper, config

app = Flask(__name__)
app.config['SECRET_KEY'] = 'coffee-secret-key'
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')

scraper_thread = None

# Subscribe to state updates
def on_state_update(data):
    socketio.emit('update', data)

state.subscribers.append(on_state_update)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/stats')
def get_stats():
    return jsonify(state.stats)

@app.route('/api/logs')
def get_logs():
    return jsonify(state.logs[-100:])

@app.route('/api/results')
def get_results():
    return jsonify(state.results)

@app.route('/api/start', methods=['POST'])
def start_scraper():
    global scraper_thread
    
    if state.stats['status'] == 'running':
        return jsonify({'error': 'Already running'}), 400
    
    # Load input
    input_file = request.json.get('file', 'input.json')
    
    try:
        with open(input_file, 'r', encoding='utf-8') as f:
            input_data = json.load(f)
    except Exception as e:
        return jsonify({'error': f'Cannot load {input_file}: {e}'}), 400
    
    # Reset state
    state.stats = {
        'total': 0,
        'success': 0,
        'failed': 0,
        'current_roaster': '',
        'current_url': '',
        'start_time': None,
        'status': 'running'
    }
    state.logs = []
    state.results = []
    
    # Start in thread
    def run():
        asyncio.run(run_scraper(input_data))
    
    scraper_thread = threading.Thread(target=run, daemon=True)
    scraper_thread.start()
    
    return jsonify({'status': 'started'})

@app.route('/api/config', methods=['GET', 'POST'])
def handle_config():
    if request.method == 'GET':
        return jsonify({
            'max_concurrent': config.MAX_CONCURRENT,
            'timeout': config.TIMEOUT,
            'output_file': config.OUTPUT_JSON
        })
    else:
        data = request.json
        if 'max_concurrent' in data:
            config.MAX_CONCURRENT = int(data['max_concurrent'])
        if 'timeout' in data:
            config.TIMEOUT = int(data['timeout'])
        return jsonify({'status': 'updated'})

@socketio.on('connect')
def handle_connect():
    emit('update', {'type': 'stats', 'data': state.stats})
    emit('update', {'type': 'logs', 'data': state.logs[-50:]})

if __name__ == '__main__':
    os.makedirs('templates', exist_ok=True)
    print("🚀 Starting server at http://localhost:5000")
    socketio.run(app, host='0.0.0.0', port=5000, debug=False)
