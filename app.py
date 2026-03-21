import os
import sys
if sys.stdout.encoding != 'utf-8':
    sys.stdout.reconfigure(encoding='utf-8')
import secrets
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
# import easyocr # DISABLED FOR MEMORY
from predict import NewsPredictor
from verifier import NewsVerifier

# Initialize Flask App
app = Flask(__name__, static_folder='public')
CORS(app)

# Initialize Models (Lazy loading or startup loading)
# print("Loading OCR Model...")
# reader = easyocr.Reader(['en'], gpu=False) 
# print("OCR Model Loaded.")

print("Loading News Predictor...")
predictor = NewsPredictor()
print("News Predictor Loaded.")

# API Key handling for GNews - REMOVED for FREE Search Engine
API_KEY = None 

verifier = NewsVerifier()

@app.route('/')
def index():
    return send_from_directory('public', 'index.html')

@app.route('/<path:path>')
def serve_static(path):
    return send_from_directory('public', path)

@app.route('/api/ocr', methods=['POST'])
def ocr_endpoint():
    # TEMPORARY OUT-OF-MEMORY KILLSWITCH
    return jsonify({
        'success': False, 
        'error': 'Due to backend server memory limitations on the free tier (512MB RAM), the Optical Character Recognition (OCR) deep learning module has been temporarily disabled by developers. Please manually type or paste the news claim into the text box instead!'
    }), 400

    # =========================================================================
    # DISABLED OCR LOGIC BELOW (Uncomment when deployed on a server with >1GB RAM)
    # =========================================================================
    # if 'image' not in request.files:
    #     return jsonify({'success': False, 'error': 'No image file provided'}), 400
    # 
    # file = request.files['image']
    # if file.filename == '':
    #     return jsonify({'success': False, 'error': 'No selected file'}), 400
    # 
    # try:
    #     # Save temporarily
    #     temp_filename = f"temp_{secrets.token_hex(8)}.jpg"
    #     file.save(temp_filename)
    #     
    #     # Perform OCR
    #     # detail=0 returns just the list of text strings
    #     result = reader.readtext(temp_filename, detail=0)
    #     text = " ".join(result)
    #     
    #     # Cleanup
    #     os.remove(temp_filename)
    #     
    #     if not text.strip():
    #          return jsonify({'success': False, 'error': 'No text detected in image'}), 200
    # 
    #     return jsonify({'success': True, 'text': text})
    # 
    # except Exception as e:
    #     print(f"OCR Error: {e}")
    #     return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/verify_news', methods=['POST'])
def verify_endpoint():
    data = request.json
    text = data.get('text', '')
    
    if not text:
         return jsonify({'success': False, 'error': 'No text provided'}), 400

    try:
        # 1. AI Prediction
        prediction_results = predictor.predict(text)
        
        # 2. Online Verification (GNews)
        # Note: predictor returns a dict of model_name -> label
        # verifier returns a string
        online_result = verifier.verify(text)
        
        # 3. Auto-Learning (Feedback Loop)
        # If online verification is highly confident that it is TRUE, we teach the model.
        confidence = online_result.get('confidence_score', 0.0)
        classification = online_result.get('truth_classification', '')
        
        if confidence >= 0.8 and "TRUE" in classification:
            print(f"Auto-learning: Verified as TRUE (Conf: {confidence}). Updating model feedback...")
            predictor.update_feedback(text, 1)
            
            # Refresh predictions to reflect the new learned state
            prediction_results = predictor.predict(text)
            
            # Add a note to the response
            online_result['note'] = "The model has automatically learned this verification result."
        
        return jsonify({
            'success': True, 
            'results': prediction_results,
            'online_verification': online_result
        })

    except Exception as e:
        print(f"Verification Error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

if __name__ == '__main__':
    # Check for API Key in env, otherwise warn but don't block


    print("Starting Flask Server on port 5000...")
    app.run(debug=True, port=5000)
