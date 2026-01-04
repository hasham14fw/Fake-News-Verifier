import pandas as pd
import numpy as np
import seaborn as sns
import matplotlib.pyplot as plt
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, classification_report, f1_score, log_loss, confusion_matrix, roc_curve, auc
import re
import string
import pickle
import os
import time
from utils import wordopt

# Create models directory if not exists
if not os.path.exists('models'):
    os.makedirs('models')

def load_and_process_data():
    print("Loading complete data from CSV files...")
    try:
        df_fake = pd.read_csv("data/Fake.csv")
        df_true = pd.read_csv("data/True.csv")
    except FileNotFoundError:
        print("Error: data/Fake.csv or data/True.csv not found.")
        return None

    df_fake["class"] = 0
    df_true["class"] = 1

    # Use the COMPLETE dataset
    print(f"Loaded {len(df_fake)} Fake news and {len(df_true)} True news articles.")

    df_merge = pd.concat([df_fake, df_true], axis=0)
    
    # Ensure text column exists
    if 'text' not in df_merge.columns:
        print("Error: 'text' column missing.")
        return None
        
    df = df_merge.drop(["title", "subject", "date"], axis=1, errors='ignore')
    
    # Shuffle
    df = df.sample(frac=1, random_state=42).reset_index(drop=True)
    
    print("Preprocessing text...")
    # Apply wordopt
    df["text"] = df["text"].apply(wordopt)
    
    # Remove empty rows
    initial_len = len(df)
    df = df[df["text"].str.strip().astype(bool)]
    print(f"Dropped {initial_len - len(df)} empty rows after processing.")
    
    return df

def save_confusion_matrix(y_true, y_pred, model_name):
    """Generates and saves a confusion matrix heatmap."""
    cm = confusion_matrix(y_true, y_pred)
    plt.figure(figsize=(6, 5))
    sns.heatmap(cm, annot=True, fmt='d', cmap='Blues', cbar=False)
    plt.title(f'Confusion Matrix: {model_name}')
    plt.xlabel('Predicted')
    plt.ylabel('Actual')
    plt.xticks([0.5, 1.5], ['Fake', 'True'])
    plt.yticks([0.5, 1.5], ['Fake', 'True'])
    plt.tight_layout()
    plt.savefig(f'models/cm_{model_name}.png')
    plt.close()
    print(f"Confusion Matrix for {model_name} saved.")

def save_roc_curve(y_true, y_prob, model_name):
    """Generates and saves the ROC curve."""
    fpr, tpr, thresholds = roc_curve(y_true, y_prob)
    roc_auc = auc(fpr, tpr)
    
    plt.figure(figsize=(8, 6))
    plt.plot(fpr, tpr, color='darkorange', lw=2, label=f'ROC curve (area = {roc_auc:.2f})')
    plt.plot([0, 1], [0, 1], color='navy', lw=2, linestyle='--')
    plt.xlim([0.0, 1.0])
    plt.ylim([0.0, 1.05])
    plt.xlabel('False Positive Rate')
    plt.ylabel('True Positive Rate')
    plt.title(f'Receiver Operating Characteristic: {model_name}')
    plt.legend(loc="lower right")
    plt.grid(True)
    plt.savefig(f'models/roc_{model_name}.png')
    plt.close()
    print(f"ROC Curve for {model_name} saved (AUC = {roc_auc:.2f}).")

def save_training_history(history, model_name):
    """Plots training metrics over estimators."""
    if not history: return

    estimators = history['estimators']
    
    plt.figure(figsize=(12, 5))
    
    # Accuracy Plot
    plt.subplot(1, 2, 1)
    plt.plot(estimators, history['accuracy'], marker='o', label='Accuracy')
    plt.plot(estimators, history['f1'], marker='s', label='F1 Score')
    plt.title(f'{model_name} Performance over Estimators')
    plt.xlabel('Number of Estimators')
    plt.ylabel('Score')
    plt.legend()
    plt.grid(True)
    
    # Loss Plot
    plt.subplot(1, 2, 2)
    plt.plot(estimators, history['loss'], marker='x', color='red', label='Log Loss')
    plt.title(f'{model_name} Log Loss over Estimators')
    plt.xlabel('Number of Estimators')
    plt.ylabel('Log Loss')
    plt.legend()
    plt.grid(True)
    
    plt.tight_layout()
    plt.savefig(f'models/history_{model_name}.png')
    plt.close()
    print(f"Training History for {model_name} saved.")

def train_iterative(model, name, x_train, y_train, x_test, y_test, max_estimators=100, step=10):
    """
    Trains an ensemble model iteratively to show live progress and records history.
    """
    print(f"\n[{name}] Starting Iterative Training...")
    print(f"{'Estimators':<12} | {'Time (s)':<10} | {'Acc':<10} | {'F1':<10} | {'Log Loss':<10}")
    print("-" * 65)
    
    model.warm_start = True
    model.n_estimators = 0
    
    start_time = time.time()
    
    history = {'estimators': [], 'accuracy': [], 'f1': [], 'loss': []}

    for n in range(step, max_estimators + 1, step):
        model.n_estimators = n
        model.fit(x_train, y_train)
        
        y_pred = model.predict(x_test)
        
        try:
            y_prob = model.predict_proba(x_test)
            loss = log_loss(y_test, y_prob)
        except:
            loss = 0.0
        
        acc = accuracy_score(y_test, y_pred)
        f1 = f1_score(y_test, y_pred, average='binary') # Explicit binary
        
        elapsed = time.time() - start_time
        print(f"{n:<12} | {elapsed:<10.2f} | {acc:<10.4f} | {f1:<10.4f} | {loss:<10.4f}")
        
        history['estimators'].append(n)
        history['accuracy'].append(acc)
        history['f1'].append(f1)
        history['loss'].append(loss)
    
    return model, acc, f1, loss, history

def train_models(df):
    if df is None: return

    x = df["text"]
    y = df["class"]
    
    print("\nSplitting data (75% Train, 25% Test) with Stratification...")
    x_train, x_test, y_train, y_test = train_test_split(x, y, test_size=0.25, random_state=42, stratify=y)
    
    print("Saving Validation Data (Test Set) to 'data/validation_data.csv'...")
    validation_df = pd.DataFrame({'text': x_test, 'class': y_test})
    validation_df.to_csv('data/validation_data.csv', index=False)
    print("Validation Data Saved.")

    from sklearn.feature_extraction.text import TfidfVectorizer
    print("Vectorizing text...")
    vectorization = TfidfVectorizer()
    xv_train = vectorization.fit_transform(x_train)
    xv_test = vectorization.transform(x_test)
    
    print(f"Training features shape: {xv_train.shape}")

    # Save vectorizer
    with open('models/vectorizer.pkl', 'wb') as f:
        pickle.dump(vectorization, f)
    
    print("\n" + "="*60)
    print("STARTING MODEL TRAINING")
    print("="*60)

    results = {}

    # --- Logistic Regression ---
    from sklearn.linear_model import LogisticRegression
    print("\n[1/4] Training Logistic Regression...")
    LR = LogisticRegression(verbose=1, max_iter=1000, n_jobs=1) # Increased max_iter
    
    start = time.time()
    LR.fit(xv_train, y_train)
    end = time.time()
    
    pred_lr = LR.predict(xv_test)
    prob_lr = LR.predict_proba(xv_test)[:, 1]
    acc_lr = LR.score(xv_test, y_test)
    f1_lr = f1_score(y_test, pred_lr)
    loss_lr = log_loss(y_test, prob_lr)
    
    results['LR'] = {'accuracy': acc_lr, 'f1': f1_lr, 'loss': loss_lr}
    print(f"Done in {end-start:.2f}s")
    print(f"LR Accuracy: {acc_lr:.4f}")
    
    print("\nClassification Report (LR):")
    print(classification_report(y_test, pred_lr))
    save_confusion_matrix(y_test, pred_lr, "LR")
    save_roc_curve(y_test, prob_lr, "LR")
    
    with open('models/LR.pkl', 'wb') as f:
        pickle.dump(LR, f)

    # --- Decision Tree ---
    from sklearn.tree import DecisionTreeClassifier
    print("\n[2/4] Training Decision Tree Classifier...")
    DT = DecisionTreeClassifier()
    start = time.time()
    DT.fit(xv_train, y_train)
    end = time.time()
    
    pred_dt = DT.predict(xv_test)
    prob_dt = DT.predict_proba(xv_test)[:, 1]
    acc_dt = DT.score(xv_test, y_test)
    f1_dt = f1_score(y_test, pred_dt)
    loss_dt = log_loss(y_test, prob_dt)
    
    results['DT'] = {'accuracy': acc_dt, 'f1': f1_dt, 'loss': loss_dt}
    print(f"Done in {end-start:.2f}s")
    print(f"DT Accuracy: {acc_dt:.4f}")

    print("\nClassification Report (DT):")
    print(classification_report(y_test, pred_dt))
    save_confusion_matrix(y_test, pred_dt, "DT")
    save_roc_curve(y_test, prob_dt, "DT")

    with open('models/DT.pkl', 'wb') as f:
        pickle.dump(DT, f)

    # --- Gradient Boosting ---
    from sklearn.ensemble import GradientBoostingClassifier
    print("\n[3/4] Training Gradient Boosting Classifier (Iterative)...")
    
    GBC = GradientBoostingClassifier(random_state=0, warm_start=True)
    GBC, acc_gbc, f1_gbc, loss_gbc, history_gbc = train_iterative(GBC, "GBC", xv_train, y_train, xv_test, y_test, max_estimators=50, step=10)
    
    pred_gbc = GBC.predict(xv_test)
    prob_gbc = GBC.predict_proba(xv_test)[:, 1]
    
    results['GBC'] = {'accuracy': acc_gbc, 'f1': f1_gbc, 'loss': loss_gbc}
    
    print("\nClassification Report (GBC):")
    print(classification_report(y_test, pred_gbc))
    save_confusion_matrix(y_test, pred_gbc, "GBC")
    save_roc_curve(y_test, prob_gbc, "GBC")
    save_training_history(history_gbc, "GBC")

    with open('models/GBC.pkl', 'wb') as f:
        pickle.dump(GBC, f)

    # --- Random Forest ---
    from sklearn.ensemble import RandomForestClassifier
    print("\n[4/4] Training Random Forest Classifier (Iterative)...")
    RFC = RandomForestClassifier(random_state=0, warm_start=True, n_jobs=1)
    RFC, acc_rfc, f1_rfc, loss_rfc, history_rfc = train_iterative(RFC, "RFC", xv_train, y_train, xv_test, y_test, max_estimators=50, step=10)
    
    pred_rfc = RFC.predict(xv_test)
    prob_rfc = RFC.predict_proba(xv_test)[:, 1]
    
    results['RFC'] = {'accuracy': acc_rfc, 'f1': f1_rfc, 'loss': loss_rfc}
    
    print("\nClassification Report (RFC):")
    print(classification_report(y_test, pred_rfc))
    save_confusion_matrix(y_test, pred_rfc, "RFC")
    save_roc_curve(y_test, prob_rfc, "RFC")
    save_training_history(history_rfc, "RFC")
    
    with open('models/RFC.pkl', 'wb') as f:
        pickle.dump(RFC, f)
        
    print("\nModels saved successfully.")
    
    # Final Summary
    print("\n" + "="*60)
    print("FINAL TRAINING RESULTS")
    print("="*60)
    print(f"{'Model':<10} | {'Accuracy':<10} | {'F1 Score':<10} | {'Log Loss':<10}")
    print("-" * 50)
    for model_name, metrics in results.items():
        print(f"{model_name:<10} | {metrics['accuracy']:<10.4f} | {metrics['f1']:<10.4f} | {metrics['loss']:<10.4f}")

if __name__ == "__main__":
    df = load_and_process_data()
    train_models(df)
