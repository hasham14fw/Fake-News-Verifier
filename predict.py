import pickle
import pandas as pd
import os
from utils import wordopt

class NewsPredictor:
    def __init__(self, models_dir="models"):
        self.models = {}
        self.vectorizer = None
        self.models_dir = models_dir
        self.feedback_path = "Feedback..csv"
        self.feedback_map = {}
        
        self.load_models()
        self.load_feedback()

    def load_feedback(self):
        try:
            if os.path.exists(self.feedback_path) and os.path.getsize(self.feedback_path) > 0:
                df = pd.read_csv(self.feedback_path)
                # Map processed text to class label (Text in CSV is raw, so we process it)
                self.feedback_map = {}
                for text, label in zip(df['text'], df['class']):
                    try:
                        self.feedback_map[wordopt(str(text))] = label
                    except:
                        continue
                print(f"Loaded {len(self.feedback_map)} feedback entries.")
        except Exception as e:
            print(f"Error loading feedback: {e}")

    def load_models(self):
        try:
            with open(f'{self.models_dir}/vectorizer.pkl', 'rb') as f:
                self.vectorizer = pickle.load(f)
        except Exception as e:
            print(f"Error loading vectorizer: {e}")
            self.vectorizer = None
            return

        model_names = ['LR', 'DT', 'GBC', 'RFC']
        for name in model_names:
            try:
                path = f'{self.models_dir}/{name}.pkl'
                with open(path, 'rb') as f:
                    self.models[name] = pickle.load(f)
                print(f"Loaded model: {name}")
            except Exception as e:
                print(f"Could not load model {name}: {e}")

    def output_label(self, n):
        if n == 0:
            return "Fake News"
        elif n == 1:
            return "Not A Fake News"
        return "Unknown"

    def predict(self, text):
        if not self.vectorizer or not self.models:
            return "Models not loaded."
        
        processed_text = wordopt(text)
        
        # Check feedback memory first (Exact match on processed text)
        if processed_text in self.feedback_map:
            label = self.feedback_map[processed_text]
            outcome = self.output_label(label)
            return {name: f"{outcome} (Learned)" for name in self.models.keys()}
        
        input_data = pd.DataFrame({"text":[processed_text]})
        new_xv_test = self.vectorizer.transform(input_data["text"])
        
        results = {}
        for name, model in self.models.items():
            prediction = model.predict(new_xv_test)
            results[name] = self.output_label(prediction[0])
            
        return results

    def update_feedback(self, text, label):
        """
        Learns from a mistake.
        label: 1 for True, 0 for Fake.
        """
        processed_text = wordopt(text)
        self.feedback_map[processed_text] = label
        
        # 1. Save to feedback.csv for immediate persistence
        try:
            # We save the RAW text to CSV so it can be used for training later
            df = pd.DataFrame({'text': [text], 'class': [label]})
            header = not os.path.exists(self.feedback_path) or os.path.getsize(self.feedback_path) == 0
            df.to_csv(self.feedback_path, mode='a', header=header, index=False)
            print(f"Feedback saved for: {text[:30]}...")
        except Exception as e:
            print(f"Error saving feedback: {e}")

        # 2. Append to main dataset for future training (Persistent Learning)
        # Structure of True.csv/Fake.csv is: title, text, subject, date
        # train.py expects these columns but only uses 'text'.
        try:
            filename = "data/True.csv" if label == 1 else "data/Fake.csv"
            
            # We construct a row that matches the CSV format
            # Using generic placeholders for missing fields
            import csv
            from datetime import datetime
            
            row_data = [
                "Learned from Web Verification",  # title
                text,                             # text (RAW text, train.py processes it)
                "web_verification",               # subject
                datetime.now().strftime("%B %d, %Y") # date
            ]
            
            with open(filename, 'a', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(row_data)
                
            print(f"Appended to {filename}")
            
        except Exception as e:
            print(f"Error appending to training dataset: {e}")

if __name__ == "__main__":
    predictor = NewsPredictor()
    news = str(input("Enter news text: "))
    print(predictor.predict(news))
