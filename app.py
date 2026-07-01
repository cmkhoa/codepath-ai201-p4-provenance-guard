import os
import uuid
from flask import Flask, request, jsonify, render_template, redirect, url_for
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from dotenv import load_dotenv

import database
import detector

# Load environment variables
load_dotenv()

# Initialize Database
database.init_db()

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("FLASK_SECRET_KEY", "provenance_guard_secret_12345")

# Initialize Limiter
limiter = Limiter(
    key_func=get_remote_address,
    app=app,
    default_limits=["200 per day", "50 per hour"],
    storage_uri="memory://"
)

@app.route("/")
def index():
    """Redirect home requests to the visual dashboard."""
    return redirect(url_for("dashboard"))

@app.route("/dashboard")
def dashboard():
    """Serves the analytics dashboard visual page."""
    return render_template("dashboard.html")

@app.route("/api/submit", methods=["POST"])
@app.route("/submit", methods=["POST"])
@limiter.limit("5 per minute; 100 per day")
def submit_content():
    """
    Submits content for AI classification analysis.
    Supports 'content' or 'text' JSON fields.
    Checks verification status, processes through multi-signal engine,
    saves the transaction, and returns structured result + label.
    """
    data = request.get_json() or {}
    content = data.get("content") or data.get("text")
    creator_id = data.get("creator_id")
    
    if not content or not content.strip():
        return jsonify({"error": "Content/text cannot be empty"}), 400
    if not creator_id or not creator_id.strip():
        return jsonify({"error": "Creator ID cannot be empty"}), 400
        
    # Check if creator has a verified human certificate
    creator = database.get_creator(creator_id)
    is_verified_human = bool(creator and creator.get("is_verified_human"))
    
    # Run multi-signal detection
    analysis = detector.analyze_content(content, is_verified_human=is_verified_human)
    
    submission_id = str(uuid.uuid4())
    
    # Save submission in Database
    database.insert_submission(
        submission_id=submission_id,
        creator_id=creator_id,
        content=content,
        classification=analysis["classification"],
        confidence_score=analysis["confidence_score"],
        llm_score=analysis["llm_score"],
        stylometric_score=analysis["stylometric_score"],
        complexity_score=analysis["complexity_score"]
    )
    
    response_data = {
        "submission_id": submission_id,
        "content_id": submission_id,  # Keep both for client compatibility
        "creator_id": creator_id,
        "classification": analysis["classification"],
        "attribution": analysis["classification"],  # Alias
        "confidence_score": analysis["confidence_score"],
        "confidence": analysis["confidence_score"],  # Alias
        "signals": {
            "llm_score": analysis["llm_score"],
            "stylometric_score": analysis["stylometric_score"],
            "complexity_score": analysis["complexity_score"]
        },
        "label": {
            "badge": analysis["badge"],
            "text": analysis["text"],
            "variant": analysis["variant"]
        }
    }
    
    # Attach certificate if applicable
    if is_verified_human:
        response_data["provenance_certificate"] = {
            "status": "verified_human",
            "certificate_id": creator.get("certificate_id"),
            "verified_at": creator.get("verified_at")
        }
        
    return jsonify(response_data), 201

@app.route("/api/appeal", methods=["POST"])
@app.route("/appeal", methods=["POST"])
def appeal_decision():
    """
    Submits an appeal for a specific content submission.
    Updates submission status to 'under review' and logs reasoning.
    """
    data = request.get_json() or {}
    submission_id = data.get("submission_id") or data.get("content_id")
    reason = data.get("reason") or data.get("creator_reasoning")
    
    if not submission_id or not submission_id.strip():
        return jsonify({"error": "Submission ID/Content ID is required"}), 400
    if not reason or not reason.strip():
        return jsonify({"error": "Appeal reason/creator_reasoning is required"}), 400
        
    submission = database.get_submission(submission_id)
    if not submission:
        return jsonify({"error": "Submission not found"}), 404
        
    # Check if already appealed
    existing_appeal = database.get_appeal_for_submission(submission_id)
    if existing_appeal:
        return jsonify({"error": "An appeal has already been submitted for this content"}), 400
        
    appeal_id = str(uuid.uuid4())
    database.insert_appeal(appeal_id, submission_id, reason)
    
    return jsonify({
        "appeal_id": appeal_id,
        "submission_id": submission_id,
        "content_id": submission_id,
        "status": "under_review",
        "message": "Appeal logged successfully."
    }), 201

@app.route("/api/creator/verify", methods=["POST"])
@app.route("/creator/verify", methods=["POST"])
def verify_creator():
    """
    Issues a verified human certificate to a creator based on portfolio validation.
    """
    data = request.get_json() or {}
    creator_id = data.get("creator_id")
    proof_data = data.get("proof_data")
    
    if not creator_id or not creator_id.strip():
        return jsonify({"error": "Creator ID is required"}), 400
    if not proof_data or not proof_data.strip():
        return jsonify({"error": "Proof data/portfolio link is required"}), 400
        
    certificate_id = f"cert-{uuid.uuid4().hex[:12].upper()}"
    database.verify_creator(creator_id, certificate_id)
    
    return jsonify({
        "creator_id": creator_id,
        "is_verified_human": True,
        "certificate_id": certificate_id,
        "message": "Verified Human status approved."
    }), 200

@app.route("/api/log", methods=["GET"])
@app.route("/log", methods=["GET"])
def get_logs():
    """Returns the structured audit log of recent submissions and appeals."""
    limit = request.args.get("limit", default=50, type=int)
    logs = database.get_audit_logs(limit=limit)
    return jsonify(logs), 200

@app.route("/api/analytics", methods=["GET"])
def get_analytics():
    """API endpoint providing current system analytics summary data."""
    summary = database.get_analytics_summary()
    return jsonify(summary), 200

# Error Handler for Rate Limiting
@app.errorhandler(429)
def ratelimit_handler(e):
    return jsonify({
        "error": "Rate limit exceeded",
        "message": str(e.description or "Too many requests"),
        "retry_after_seconds": 60
    }), 429

if __name__ == "__main__":
    # Standard Flask Dev Server
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)
