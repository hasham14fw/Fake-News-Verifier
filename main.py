import os
import pandas as pd
from predict import NewsPredictor
from verifier import NewsVerifier

def save_feedback(text, label):
    # label: 0 for Fake, 1 for True
    file_path = "data/Fake.csv" if label == 0 else "data/True.csv"
    
    # Check if header exists
    header = False
    if not os.path.exists(file_path):
        header = True
        
    df = pd.DataFrame({"title": ["Manual Entry"], "text": [text], "subject": ["Manual"], "date": ["Manual"]})
    
    # We only really care about text for training in our script, but maintaining CSV structure is good
    # Actually train.py expects title, text, subject, date cols to exist even if dropped.
    
    df.to_csv(file_path, mode='a', header=False, index=False)
    print(f"Added to {file_path}")

def main():
    print("Initializing Fake News Verifier...")
    predictor = NewsPredictor()
    
    api_key = input("Enter GNews API Key (or press Enter to skip verification): ").strip()
    verifier = NewsVerifier(api_key if api_key else None)
    
    while True:
        print("\n" + "="*50)
        text = input("Enter news text to verify (or 'exit' to quit): ")
        if text.lower() == 'exit':
            break
            
        # Prediction
        print("\n--- AI Prediction ---")
        results = predictor.predict(text)
        if isinstance(results, dict):
            for model, result in results.items():
                print(f"{model}: {result}")
        else:
            print(results)
            
        # Verification
        if api_key:
            print("\n--- Online Verification ---")
            verification_result = verifier.verify(text)
            import json
            print(json.dumps(verification_result, indent=2))
            
        # Feedback
        feedback = input("\nIs this news True (t) or Fake (f)? (Press Enter to skip saving): ").lower()
        if feedback == 't':
            save_feedback(text, 1)
        elif feedback == 'f':
            save_feedback(text, 0)
            
    print("Exiting...")

if __name__ == "__main__":
    main()
