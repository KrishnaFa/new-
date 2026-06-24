"""
R1 Date Predictor — Web Server
Runs the prediction model and serves the dashboard.
"""

from flask import Flask, send_from_directory, jsonify
import os
import json

# Run prediction on startup
from r1_predictor import run_prediction

app = Flask(__name__, static_folder='.', static_url_path='')

# Run prediction engine
print("\n>> Running R1 Date Prediction Engine...\n")
df, analysis = run_prediction(filepath='Supply Mapping.xlsx', output_dir='.')
print("\n>> Prediction engine complete! Starting web server...\n")


@app.route('/')
def index():
    return send_from_directory('.', 'index.html')


@app.route('/analysis_data.json')
def analysis_json():
    return send_from_directory('.', 'analysis_data.json')


@app.route('/full_predictions.json')
def full_predictions_json():
    return send_from_directory('.', 'full_predictions.json')


@app.route('/styles.css')
def styles():
    return send_from_directory('.', 'styles.css')


@app.route('/app.js')
def app_js():
    return send_from_directory('.', 'app.js')


@app.route('/api/summary')
def api_summary():
    with open('analysis_data.json', 'r') as f:
        data = json.load(f)
    return jsonify(data)


if __name__ == '__main__':
    print("\n" + "=" * 50)
    print("  R1 Date Predictor Dashboard")
    print("  Open: http://localhost:5000")
    print("=" * 50 + "\n")
    app.run(debug=False, port=5000, host='0.0.0.0')
