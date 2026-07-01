# Provenance Guard Planning & Architecture

Provenance Guard is a backend classification microservice designed to help creative platforms identify text-based content attribution, protect original authorship, establish credibility, and handle automated or human classification appeals.

---

## Architecture

The system exposes a Flask REST API connected to a SQLite database. Submitted content undergoes an ensemble of independent detection signals, producing a combined confidence score, classification, and UX-oriented transparency label.

### System Flow Diagrams

#### 1. Content Submission Flow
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
    
    Creator->>App: POST /api/submit (text, creator_id)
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

#### 2. Appeals Flow
```mermaid
sequenceDiagram
    autonumber
    actor Creator as Creative Platform Client
    participant App as Flask API (Provenance Guard)
    participant DB as SQLite Database
    
    Creator->>App: POST /api/appeal (submission_id, reason)
    App->>DB: Query original submission & Verify eligibility
    DB-->>App: Submission Found
    App->>DB: Update submission status to 'under review' & log appeal reason
    DB-->>App: Logged & Updated
    App-->>Creator: Returns appeal details & 'under review' status
```

### Architecture Narrative
- **Submission Flow:** Clients submit content via `POST /api/submit` which passes through an IP-based rate limiter (Flask-Limiter) enforcing a max of 5 requests per minute. The system then queries verification status; if the creator is verified human, evaluation is bypassed (assigned score `1.0`), otherwise the text is evaluated by the Ensemble Detector. The detector aggregates three signals, writes the audit log to SQLite, and returns classification, confidence, and transparency labels.
- **Appeal Flow:** If a creator believes their classification is incorrect, they post the submission ID and an appeal reason to `POST /api/appeal`. The app validates that the record exists and has not been appealed, marks its status as `"under review"`, and saves the appeal statement to the SQLite table for review.

---

## Detection Signals

We implement an ensemble pipeline containing three distinct signals:

### Signal 1: Groq LLM Stylist (Semantic & Coherence Analysis)
- **Model:** `llama-3.3-70b-versatile`
- **Output:** A calibrated float score in `[0.0, 1.0]` representing the probability of human origin, returned via a structured JSON format.
- **Metric Captured:** Evaluates high-level transition words, semantic phrasing patterns, uniform structure templates, and instruction-following traits common in AI text.
- **Why it differs:** It handles the semantic and stylistic composition holistically rather than mathematically counting tokens.
- **Blind spot:** Struggles with highly formal, structured academic human writing, which shares vocabulary styling with LLM outputs.

### Signal 2: Stylometric Heuristics (Structural Diversity)
- **Output:** A computed float in `[0.0, 1.0]` mapping structural variation.
- **Metric Captured:** Combines the **Type-Token Ratio (TTR)** (lexical diversity) and **Sentence Length Variance** (syntactic structure variation).
- **Why it differs:** AI outputs tend to generate sentences of similar lengths and reuse common tokens to satisfy standard probabilistic patterns. Humans naturally write with varying sentence lengths (mixing short punchy statements with descriptive clauses) and high lexical variation.
- **Calibration:** TTR values between `0.4` and `0.75` are linearly scaled to `0.0`–`1.0`. Sentence length variance values between `5.0` (AI-like) and `45.0` (highly expressive human) are mapped to `0.0`–`1.0`. The combined stylometric heuristic score is weighted: `40% TTR` and `60% Sentence Length Variance`.
- **Blind spot:** Short texts (under 50 words) provide insufficient data points, resulting in skewed variance and noisy TTR scores.

### Signal 3: Readability & Complexity (Predictability / Surprisal)
- **Output:** A computed float in `[0.0, 1.0]` measuring linguistic density.
- **Metric Captured:** Merges **Shannon Entropy** (predictability of character/word sequences) and the **Automated Readability Index (ARI)** (structural reading ease).
- **Why it differs:** AI models generate text optimized to minimize perplexity, leading to predictable sequence patterns (low character entropy) and uniform reading grade levels (generally grade 7 to 12).
- **Calibration:** Character Shannon entropy values between `3.5` and `4.7` are mapped to `0.0`–`1.0`. ARI scores outside the standard range of `6.0` to `14.0` receive a human-like weight of `0.8`, whereas standard readability grades receive a weight of `0.4`.
- **Blind spot:** Relies on standardized formulas; technical documents or mathematical abstracts will yield high reading difficulty scores and lower character entropy regardless of authorship.

### Ensemble Weighting
The three signals are combined to compute the final `human_score`:
$$\text{human\_score} = 0.50 \times \text{LLM Score} + 0.25 \times \text{Stylometric Score} + 0.25 \times \text{Complexity Score}$$

---

## Uncertainty Representation

The final score represents the calibrated likelihood that the submission is **human-written**.
- **Score of 0.6:** A score of `0.6` represents a region of moderate uncertainty. It means that while the stylometric or readability heuristic signals may indicate human markers, the LLM signal is ambiguous or conflicting, preventing the system from declaring high-confidence human authorship.
- **Asymmetric Classification Thresholds:**
  - **High-Confidence Human:** `human_score >= 0.70`
  - **Uncertain / Mixed:** `0.20 < human_score < 0.70`
  - **High-Confidence AI:** `human_score <= 0.20`
  
To minimize false positives (labeling a human author's original work as AI-generated), we enforce a low threshold for AI classification (`<= 0.20`). If all signals do not strongly agree that the text is generated by AI, the system defaults to "Uncertain" rather than falsely labeling the creator's text.

---

## Transparency Label Design

The exact verbatim text displayed to the non-technical reader for each classification state is:

### 1. High-Confidence Human Variant (`high-confidence-human`)
- **Badge:** `Verified Human Expression`
- **Verbatim Text:** "This content displays strong patterns of human style, vocabulary diversity, and structural variation. We are highly confident it was written by a human creator."

### 2. High-Confidence AI Variant (`high-confidence-ai`)
- **Badge:** `AI-Generated Content`
- **Verbatim Text:** "This content exhibits high uniformity, low sentence variation, and predictable language patterns characteristic of AI language models. We have high confidence this content is generated by AI."

### 3. Uncertain / Mixed Variant (`uncertain`)
- **Badge:** `Attribution Unverified`
- **Verbatim Text:** "This content has mixed stylistic markers and could not be clearly classified. It may contain a blend of human writing and AI editing, or simply fall in an ambiguous style range."

---

## Appeals & Creator Workflow

### Who can appeal?
Any creator who receives an `ai` or `uncertain` classification badge on their submission can appeal.

### Appeals Workflow details:
1. **Submission:** Creator makes a request to `POST /api/appeal` specifying the `submission_id` and a detailed explanation of their original writing process or tool usage (minimum 1 character).
2. **System Log & Update:**
   - The app verifies that the submission exists in the database.
   - It checks that no previous appeal has been logged for this submission.
   - It updates the submission record status to `"under review"`.
   - It inserts a new appeal record into the `appeals` table linking to the submission ID, containing the creator's reason and timestamp.
3. **Audit Log & Review Display:**
   - When a human reviewer accesses the audit log (or GET `/api/log`), submissions that are appealed display a status of `"under review"`.
   - The reviewer sees the original text, the individual scores for all three signals, and the creator's written reasoning. This allows the reviewer to easily judge whether to approve the appeal and update the classification status to `resolved` or `human`.

---

## Anticipated Edge Cases

1. **Short, Repetitive Creative Writing (e.g. Free-Verse Poetry):**
   - *Behavior:* If a human writes a short poem with repetitive lines (e.g., "Rain falls. Rain runs down. Rain washes the street."), the Sentence Length Variance is near-zero and the Type-Token Ratio (TTR) is extremely low.
   - *Impact:* The stylometric heuristics will misclassify this as AI-generated. However, the LLM signal (weighted at 50%) is expected to recognize the poetic formatting and sentiment coherence, lifting the overall score to the `uncertain` zone rather than `ai`.
2. **Polished Corporate Blog Posts & Press Releases:**
   - *Behavior:* Human-authored corporate text is written with highly standardized grammar, standard transitions ("Furthermore", "In conclusion"), and uniform reading levels.
   - *Impact:* The readability index and stylometric heuristics will look identical to GPT-4 outputs. This will likely trigger an `uncertain` label. The creator can resolve this by applying for Creator Verification to bypass the automated classification engine.

---

## AI Tool Plan

### M3: Submission Endpoint & First Signal (LLM)
- **Spec Sections Provided:** `Architecture (Mermaid Submission Flow)`, `Signal 1: Groq LLM Stylist`, `database.py` models.
- **Generation Request:** A Flask API skeleton in `app.py` defining the `/api/submit` route, extracting `content` and `creator_id`, calling a function `get_groq_llm_score(text)`, and saving results into a SQLite database.
- **Verification:** Start the Flask app, submit a text payload via `curl`, and verify that it returns `201 Created` and logs the transaction.

### M4: Second Signal (Heuristics) & Confidence Scoring
- **Spec Sections Provided:** `Signal 2: Stylometric Heuristics`, `Signal 3: Readability & Complexity`, `Ensemble Weighting`, `Uncertainty Representation`.
- **Generation Request:** Complete `detector.py` implementing `get_stylometric_heuristics_score(text)` and `get_complexity_score(text)`, combining all three signals using a weighted formula, and applying classification thresholds.
- **Verification:** Execute unittest file testing edge inputs (human narrative text vs. AI-looking generated strings) and verifying that the final confidence scores and classification types are updated in the API output.

### M5: Production Layer (Labels, Appeals, & Certificates)
- **Spec Sections Provided:** `Transparency Label Design`, `Appeals & Creator Workflow`, `Architecture (Mermaid Appeals Flow)`.
- **Generation Request:** Add endpoints `POST /api/appeal` and `POST /api/creator/verify`, implement the badge and label rendering logic inside `app.py`, and create a dashboard interface in `templates/dashboard.html`.
- **Verification:** Run a rate-limit stress test ensuring a 429 response is generated on the 6th call, submit an appeal and verify that database status transitions to `"under review"`, and confirm verified creators receive their provenance certificates.
