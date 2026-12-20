# SmartVerifier — Full-Stack AI Fake News Verification Platform

An end-to-end **Web Engineering & AI** semester project that classifies news claims as **Real** or **Fake** using a five-stage scikit-learn machine learning pipeline, cross-references claims against trusted international news outlets, and serves predictions and live evaluation metrics through a **FastAPI + MongoDB** backend with **OAuth2/JWT + RBAC** security and a **Next.js App Router** frontend.

---

## Group Members

| Name | Roll Number | Role |
| --- | --- | --- |
| Muhammad Hasham | `<Roll-Number-1>` | Full-Stack Architecture, ML Pipeline & Deployment |
| `<Group Member 2>` | `<Roll-Number-2>` | Frontend (Next.js, Recharts) |
| `<Group Member 3>` | `<Roll-Number-3>` | Backend Security & MongoDB Integration |

> Update the roll numbers and group member names above before final submission.

---

## Problem Description

Misinformation spreads faster than manual fact-checking can keep up. **SmartVerifier** addresses binary fake-news classification on the Kaggle Fake and Real News dataset (`Fake.csv` + `True.csv`, **44,930** raw news articles across `title`, `text`, `subject`, `date`, and `label`).

The system combines:
1. **Five-stage Python ML pipeline** (`backend/pipeline/`) with Pydantic data validation, IQR outlier filtering, multi-transform feature engineering (`TfidfVectorizer`, `StandardScaler`, `MinMaxScaler`, `OneHotEncoder`), and four ensemble/linear classifiers (`LR`, `DT`, `GBC`, `RFC`).
2. **Trusted-source online corroboration** (`backend/verifier.py`) checking claims against reputable outlets (Reuters, BBC, AP News, WHO, Nature, CDC, Dawn, etc.).
3. **Enterprise-grade security** (`backend/auth.py`): salted `bcrypt` password hashing, OAuth2 password flow (`POST /token`), short-lived HS256 JWTs, and `user` / `admin` Role-Based Access Control (RBAC).
4. **MongoDB persistence** (`backend/database.py`): stores registered users, prediction logs with full CRUD (`GET`, `POST`, `PUT`, `DELETE`), and held-out evaluation metrics.

---

## Repository Structure

```text
Fake-News-Verifier/
├── .gitignore
├── README.md
├── data/
│   ├── Fake.csv
│   ├── True.csv
│   ├── raw/                        # Versioned Pydantic-validated raw CSVs
│   └── processed/                  # Cleaned dataset output
├── backend/
│   ├── .env.example
│   ├── requirements.txt
│   ├── main.py                     # FastAPI app (lifespan loading, CORS, routes, error handlers)
│   ├── config.py                   # Env-backed Pydantic settings
│   ├── database.py                 # Async Motor MongoDB connection & indexes
│   ├── auth.py                     # bcrypt hashing, JWT creation/verification, RBAC dependencies
│   ├── schemas.py                  # Pydantic request/response schemas
│   ├── verifier.py                 # Trusted-source DuckDuckGo news corroboration
│   ├── utils.py                    # Text normalization helper
│   ├── seed_admin.py               # CLI helper to create/promote an admin account
│   ├── artifacts/                  # Saved joblib pipeline, trained models, metrics.json
│   ├── pipeline/
│   │   ├── gather.py               # Stage 1: Data gathering & Pydantic validation
│   │   ├── clean.py                # Stage 2: Missing values, duplicates, IQR outliers, text norm
│   │   ├── features.py             # Stage 3: 4 sklearn transformers (fit on train only)
│   │   ├── model.py                # Stage 4: Train LR/DT/GBC/RFC + startup ModelRegistry
│   │   ├── evaluate.py             # Stage 5: Metrics computation & MongoDB/JSON storage
│   │   └── run_pipeline.py         # End-to-end pipeline orchestrator
│   └── tests/
│       └── test_api.py             # Integration tests for Auth, RBAC, Predict, CRUD, Metrics
└── frontend/
    ├── .env.example
    ├── package.json
    ├── next.config.mjs
    └── src/
        ├── app/
        │   ├── page.jsx            # Public Landing Page (SSG)
        │   ├── docs/page.jsx       # Model & Pipeline Documentation (SSG)
        │   ├── leaderboard/page.jsx# Public Model Leaderboard (ISR: revalidate = 60)
        │   ├── login/page.jsx      # Login Page (CSR)
        │   ├── register/page.jsx   # Register Page (CSR)
        │   ├── dashboard/page.jsx  # Protected AI Workspace & History CRUD (CSR)
        │   ├── metrics/page.jsx    # Protected Live Charts Page (CSR)
        │   └── admin/page.jsx      # Admin-only Users, Logs & Retrain Console (CSR)
        ├── components/             # 8 reusable functional components
        └── hooks/                  # useAuth & useApi custom hooks
```

---

## Next.js Rendering Strategy

| Page | Strategy | Reason |
| --- | --- | --- |
| `/` (Landing) | **SSG** (`force-static`) | Public static marketing overview; fastest load & SEO. |
| `/docs` (Model Docs) | **SSG** (`force-static`) | Public pipeline & architecture documentation; rarely changes. |
| `/leaderboard` | **ISR** (`revalidate = 60`) | Refreshes public model benchmarks periodically without full rebuilds. |
| `/login`, `/register` | **CSR** (`"use client"`) | Controlled validation forms & OAuth2 token handling. |
| `/dashboard` | **CSR** (Protected) | Per-user verification states and MongoDB prediction CRUD. |
| `/metrics` | **CSR** (Protected) | Dynamically fetches live metrics from `GET /metrics` with a Bearer JWT. |
| `/admin` | **CSR** (Admin Role) | Role-gated management console for logs, users, and model retraining. |

---

## Final Model Evaluation Metrics (80/20 Held-Out Test Split)

Evaluated on **7,650** stratified held-out test articles after cleaning **44,930** raw records down to **38,249** deduplicated, IQR-filtered records (**30,599** training rows, **12,014** engineered features):

| Model | Accuracy | Precision | Recall | F1-Score | ROC AUC |
| --- | --- | --- | --- | --- | --- |
| **Decision Tree (`DT`)** | 99.71% | 99.74% | 99.74% | **99.74%** | 0.9971 |
| **Random Forest (`RFC`)** | 99.70% | 99.72% | 99.74% | 99.73% | **0.9997** |
| **Gradient Boosting (`GBC`)** | 99.69% | 99.55% | **99.88%** | 99.72% | 0.9989 |
| **Logistic Regression (`LR`)** | 99.02% | 98.78% | 99.46% | 99.12% | 0.9990 |

---

## Setup & Run Instructions

### 1. Prerequisites
- **Python 3.11+**
- **Node.js 20+** and **npm**
- **MongoDB** running locally (`mongodb://localhost:27017`) or a MongoDB Atlas connection string

### 2. Backend Setup (FastAPI + ML Pipeline)

```bash
cd backend
cp .env.example .env
# Edit .env with your MONGO_URI, JWT_SECRET_KEY, and FRONTEND_URL

pip install -r requirements.txt

# (Optional) Re-run the 5-stage ML pipeline to regenerate artifacts & metrics
python pipeline/run_pipeline.py

# Start the FastAPI server
uvicorn main:app --reload --port 8000
```

To promote or create an **admin** account in MongoDB:

```bash
cd backend
python seed_admin.py --username admin_user --email admin@example.com --password StrongAdminPassword1
```

Run backend integration tests:

```bash
cd backend
pytest -v tests/test_api.py
```

### 3. Frontend Setup (Next.js)

```bash
cd frontend
cp .env.example .env.local
# Ensure NEXT_PUBLIC_API_URL=http://localhost:8000

npm install
npm run dev
```

Open `http://localhost:3000` in your browser (FastAPI interactive docs are at `http://localhost:8000/docs`).

---

## Screenshots (Live Application & Metrics)

Add at least 3 screenshots captured from your running demo inside `docs/screenshots/` before final submission:
1. `docs/screenshots/01-landing-workspace.png` — Public landing page & authenticated AI Workspace verification results.
2. `docs/screenshots/02-live-metrics-charts.png` — Protected `/metrics` page displaying live Accuracy/Precision/Recall/F1 bar chart, ROC curve, and Confusion Matrix.
3. `docs/screenshots/03-history-crud-admin.png` — Saved MongoDB prediction history CRUD and Admin console.
