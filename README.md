# Provenance Guard

Provenance Guard is an API and microservice backend that creative sharing platforms (writing, music, art platforms) can integrate to classify text submissions, attach transparency labels, and manage creator appeals.

Demo Video: https://drive.google.com/file/d/12NBVo01de14UJOMzx-yFz8Dle7VFtw10/view?usp=sharing

---

## 1. System Architecture

Provenance Guard is structured as a Flask REST API backed by a SQLite database. Submitted content undergoes an ensemble of independent detection signals, producing a combined confidence score, classification, and UX-oriented transparency label.

### System Flow Diagrams

#### A. Content Submission Flow
```mermaid
sequenceDiagram
    autonumber
    actor Creator as Creative Platform Client
    participant App as Flask API (Provenance Guard)
    participant RateLimiter as Flask-Limiter
    participant Pipeline as Ensemble Detector
    participant Groq as Groq LLM (Signal 1)
    participant Heuristics as Stylometric Heuristics (Signal 2)
    participant Complexity as Readability & Complexity (Signal 3)
    participant DB as SQLite Database
    
    Creator->>App: POST /submit (text, creator_id)
    App->>RateLimiter: Check Rate Limits
    RateLimiter-->>App: Allowed
    App->>Pipeline: Analyze Content
    
    par Run Signals
        Pipeline->>Groq: Request Stylistic Analysis
        Groq-->>Pipeline: Human Score (0.0 to 1.0)
    and
        Pipeline->>Heuristics: Calculate lexical diversity (TTR) & sentence variance
        Heuristics-->>Pipeline: Human Score (0.0 to 1.0)
    and
        Pipeline->>Complexity: Calculate Shannon Entropy & Readability indices
        Complexity-->>Pipeline: Human Score (0.0 to 1.0)
    end
    
    Pipeline->>Pipeline: Compute Weighted Ensemble Score
    Pipeline->>Pipeline: Determine Classification & Generate Label Text
    
    App->>DB: Log Attribution Decision & Signatures
    DB-->>App: Decision Logged
    App-->>Creator: Returns submission ID, classification, confidence, & label text
```

#### B. Appeals Flow
```mermaid
sequenceDiagram
    autonumber
    actor Creator as Creative Platform Client
    participant App as Flask API (Provenance Guard)
    participant DB as SQLite Database
    
    Creator->>App: POST /appeal (content_id, creator_reasoning)
    App->>DB: Query original submission & Verify eligibility
    DB-->>App: Submission Found
    App->>DB: Update submission status to 'under_review' & log appeal reasoning
    DB-->>App: Logged & Updated
    App-->>Creator: Returns appeal details & 'under_review' status
```

### Architecture Narrative
- **Submission Flow:** Clients submit content via `POST /submit` (or `/api/submit`) which passes through an IP-based rate limiter (Flask-Limiter) enforcing a max of 5 requests per minute. The system then queries verification status; if the creator is verified human, evaluation is bypassed (assigned score `1.0`), otherwise the text is evaluated by the Ensemble Detector. The detector aggregates three signals, writes the audit log to SQLite, and returns classification, confidence, and transparency labels.
- **Appeal Flow:** If a creator believes their classification is incorrect, they post the submission ID and an appeal reason to `POST /appeal` (or `/api/appeal`). The app validates that the record exists and has not been appealed, marks its status as `"under_review"`, and saves the appeal statement to the SQLite table for review.

---

## 2. Multi-Signal Detection Pipeline & Rationale

We analyze submitted text using **three distinct signals** combined via a weighted vote:
1. **Groq LLM Classifier (50%)**: Uses `llama-3.3-70b-versatile` to inspect the text's semantic flow, structural coherence, and typical AI phrasing patterns.
2. **Stylometric Heuristics (25%)**: Measures the **Type-Token Ratio (TTR)** for vocabulary diversity and **Sentence Length Variance** to capture the expressive structural variation characteristic of humans.
3. **Complexity & Readability (25%)**: Calculates the **Automated Readability Index (ARI)** and **Shannon Entropy** of character distributions. Predictable (low entropy) structures point to AI, while unexpected patterns suggest human expression.

### Rationale
- **Why these signals:** Combining a semantic check (LLM) with mathematical markers (heuristics & readability) provides a robust defense. A writer can prompt an AI to rewrite text in an informal style, which might fool the LLM, but the text's low sentence length variance and constrained TTR will still trigger heuristic alarms.
- **Production deployment changes:** In a production setting, we would replace the local SQLite database with PostgreSQL, cache LLM responses using Redis to speed up repeated queries, and train a custom BERT-based token classifier instead of relying on general LLM completions.

---

## 3. Confidence Scoring & Calibration

The final `human_score` represents the probability of the text being human-written:
$$\text{human\_score} = 0.50 \times \text{LLM Score} + 0.25 \times \text{Stylometric Score} + 0.25 \times \text{Complexity Score}$$

### Calibration Examples

#### Example A: High-Confidence Human (Casual Review)
* **Text:** `"ok so i finally tried that new ramen place downtown and honestly? underwhelming. the broth was fine but they put WAY too much sodium in it and i was thirsty for like three hours after..."`
* **Signals:**
  * LLM Score: `0.9500`
  * Stylometric Score: `1.0000`
  * Complexity Score: `0.6796`
* **Combined Confidence Score:** `0.8949`
* **Resulting Badge:** `Verified Human Expression`

#### Example B: Lower-Confidence Borderline (Lightly Edited AI)
* **Text:** `"I've been thinking a lot about remote work lately. There are genuine tradeoffs — flexibility and no commute on one side, isolation and blurred work-life boundaries on the other..."`
* **Signals:**
  * LLM Score: `0.3500`
  * Stylometric Score: `0.8800`
  * Complexity Score: `0.5049`
* **Combined Confidence Score:** `0.5212`
* **Resulting Badge:** `Attribution Unverified` (Uncertain)

---

## 4. Transparency Labels

The following table displays the verbatim text displayed for each of the three classification variants:

| Classification | Badge/Label Variant | Verbatim Display Text |
| :--- | :--- | :--- |
| **High-Confidence Human** (`score >= 0.70`) | `high-confidence-human` | **"Verified Human Expression"**<br>This content displays strong patterns of human style, vocabulary diversity, and structural variation. We are highly confident it was written by a human creator. |
| **High-Confidence AI** (`score <= 0.20`) | `high-confidence-ai` | **"AI-Generated Content"**<br>This content exhibits high uniformity, low sentence variation, and predictable language patterns characteristic of AI language models. We have high confidence this content is generated by AI. |
| **Uncertain / Mixed** (`0.20 < score < 0.70`) | `uncertain` | **"Attribution Unverified"**<br>This content has mixed stylistic markers and could not be clearly classified. It may contain a blend of human writing and AI editing, or simply fall in an ambiguous style range. |

---

## 5. Rate Limiting Configuration & Reasoning

Rate limits are configured on the `/submit` endpoint using `Flask-Limiter` with the following thresholds:
- **5 submissions per minute** per IP address.
- **100 submissions per day** per IP address.

#### Reasoning:
- **Creative Pace**: Authentic creative writing (poetry, essays, blog posts) is not written in seconds. A human creator will rarely submit more than 1–2 texts per minute.
- **Abuse Prevention**: Malicious actors or scrapers trying to flood the detection pipeline will hit the 5/min block immediately, protecting our Groq LLM API quota and database storage.

#### Rate Limit Verification Evidence:
We test rate limiting by running a rapid sequence of 12 requests in a shell loop:
```bash
for i in $(seq 1 12); do
  curl -s -o /dev/null -w "%{http_code}\n" -X POST http://127.0.0.1:5005/submit \
    -H "Content-Type: application/json" \
    -d '{"text": "This is a test submission for rate limit testing purposes only.", "creator_id": "ratelimit-test"}'
done
```

This returns the following HTTP status codes, showing the first 5 requests succeeding (creating records with HTTP 201) and the remaining 7 being blocked with HTTP 429:
```text
201
201
201
201
201
429
429
429
429
429
429
429
```

---

## 6. Audit Log (GET /log)

Every submission decision is recorded in SQLite. Below is a sample from the audit log:

```json
[
  {
    "appeal_reason": "I wrote this myself from personal experience. I am a non-native English speaker and my writing style may appear more formal than typical.",
    "appeal_reasoning": "I wrote this myself from personal experience. I am a non-native English speaker and my writing style may appear more formal than typical.",
    "appealed_at": "2026-07-01T00:08:21.550532+00:00",
    "classification": "human",
    "complexity_score": 0.82,
    "confidence_score": 0.86,
    "created_at": "2026-07-01T00:08:16.375372+00:00",
    "creator_id": "creator_blogger",
    "id": "s4-human-poem-67890",
    "llm_score": 0.9,
    "status": "under_review",
    "stylometric_score": 0.82
  },
  {
    "appeal_reason": "I wrote the original text by hand. An automated grammar helper was only used for basic proofreading and comma correction.",
    "appeal_reasoning": "I wrote the original text by hand. An automated grammar helper was only used for basic proofreading and comma correction.",
    "appealed_at": "2026-07-01T00:08:16.374549+00:00",
    "classification": "uncertain",
    "complexity_score": 0.52,
    "confidence_score": 0.48,
    "created_at": "2026-07-01T00:08:16.373923+00:00",
    "creator_id": "creator_blogger",
    "id": "s3-uncertain-blog-98765",
    "llm_score": 0.5,
    "status": "under_review",
    "stylometric_score": 0.42
  },
  {
    "appeal_reason": null,
    "appeal_reasoning": null,
    "appealed_at": null,
    "classification": "ai",
    "complexity_score": 0.13,
    "confidence_score": 0.08,
    "created_at": "2026-07-01T00:08:16.373331+00:00",
    "creator_id": "creator_ai_bot",
    "id": "s2-ai-spammer-54321",
    "llm_score": 0.02,
    "status": "classified",
    "stylometric_score": 0.15
  }
]
```

---

## 7. Known Limitations

- **Free-verse Poetry with Refrains:**
  - *Why it fails:* Human poetry with repetitive phrases (e.g. "I remember the wind, / I remember the cold, / I remember the house") has an extremely low Type-Token Ratio and very little sentence length variance.
  - *Impact:* The stylometric heuristic engine scores it heavily as AI. Although the LLM model helps correct this, the overall result will likely be forced into the `Uncertain` category.
- **Short Texts (Under 40 Words):**
  - *Why it fails:* Statistical variance requires a baseline sample size to establish patterns. A one-sentence input yields a variance of 0.0, skewing heuristic calculations.

---

## 8. Specification Reflection

- **Spec Guidance:** The specification requiring an asymmetric approach to prevent false accusations of human writers heavily influenced our scoring design. Instead of using a simple 0.5 binary threshold, we implemented a 0.20/0.70 buffer which maps ambiguous cases to the safe `Uncertain` zone.
- **Implementation Divergence:** The spec required simple `/submit` and `/appeal` routes. To remain fully backward-compatible with testing tools and frontend dashboards, we implemented a dual routing schema supporting both custom `/api/submit` and `/submit` and alias parameters (`text` vs `content` and `content_id` vs `submission_id`).

---

## 9. AI Tool Usage & Revisions

1. **Instance 1: Heuristic Algorithm Generation**
   - *Prompt:* Requested an algorithm to compute Sentence Length Variance and Type-Token Ratio (TTR) from raw text.
   - *Output:* Generated simple tokenization.
   - *Revision:* Modified the variance calculation to prevent division-by-zero on single-sentence inputs and adjusted normalization to map typical ranges cleanly.
2. **Instance 2: Flask-Limiter Memory Storage**
   - *Prompt:* Requested setup for Flask-Limiter in a multi-route environment.
   - *Output:* Provided basic setup missing a storage URI.
   - *Revision:* Corrected it by adding `storage_uri="memory://"` to prevent deprecation startup warnings in modern Flask environments.

---

## 10. Technical Setup & Running

### Requirements
- Python 3.10+
- Groq API Key

### Setup
1. Clone the repository.
2. Build virtual environment:
   ```bash
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. Create a `.env` file (refer to `.env.example`):
   ```env
   GROQ_API_KEY=your_groq_api_key_here
   FLASK_SECRET_KEY=some_random_secret_string
   PORT=5005
   ```
4. Run the application:
   ```bash
   PORT=5005 python app.py
   ```
5. View the dashboard by navigating to `http://127.0.0.1:5005/dashboard`.
