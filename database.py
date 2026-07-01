import sqlite3
import os
from datetime import datetime, timezone

DEFAULT_DB_PATH = "provenance_guard.db"

def get_db_connection(db_path=None):
    if db_path is None:
        db_path = DEFAULT_DB_PATH
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn

def init_db(db_path=None):
    """Initializes the SQLite database tables."""
    if db_path is None:
        db_path = DEFAULT_DB_PATH
    conn = get_db_connection(db_path)
    try:
        with conn:
            cursor = conn.cursor()
            # Create creators table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS creators (
                    id TEXT PRIMARY KEY,
                    is_verified_human INTEGER DEFAULT 0,
                    certificate_id TEXT,
                    verified_at TEXT
                )
            """)
            
            # Create submissions table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS submissions (
                    id TEXT PRIMARY KEY,
                    creator_id TEXT,
                    content TEXT,
                    classification TEXT,
                    confidence_score REAL,
                    llm_score REAL,
                    stylometric_score REAL,
                    complexity_score REAL,
                    status TEXT DEFAULT 'classified',
                    created_at TEXT
                )
            """)
            
            # Create appeals table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS appeals (
                    id TEXT PRIMARY KEY,
                    submission_id TEXT UNIQUE,
                    reason TEXT,
                    status TEXT DEFAULT 'under_review',
                    created_at TEXT,
                    FOREIGN KEY (submission_id) REFERENCES submissions (id)
                )
            """)
    finally:
        conn.close()

def create_creator(creator_id, is_verified_human=0, certificate_id=None, db_path=None):
    if db_path is None:
        db_path = DEFAULT_DB_PATH
    conn = get_db_connection(db_path)
    verified_at = datetime.now(timezone.utc).isoformat() if is_verified_human else None
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO creators (id, is_verified_human, certificate_id, verified_at) VALUES (?, ?, ?, ?)",
                (creator_id, is_verified_human, certificate_id, verified_at)
            )
    except sqlite3.IntegrityError:
        # Creator already exists, update verified status if applicable
        if is_verified_human:
            try:
                with conn:
                    cursor = conn.cursor()
                    cursor.execute(
                        "UPDATE creators SET is_verified_human = ?, certificate_id = ?, verified_at = ? WHERE id = ?",
                        (is_verified_human, certificate_id, verified_at, creator_id)
                    )
            except sqlite3.Error as e:
                print(f"Database error updating creator: {e}")
    finally:
        conn.close()

def get_creator(creator_id, db_path=None):
    if db_path is None:
        db_path = DEFAULT_DB_PATH
    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM creators WHERE id = ?", (creator_id,))
        row = cursor.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()

def verify_creator(creator_id, certificate_id, db_path=None):
    if db_path is None:
        db_path = DEFAULT_DB_PATH
    conn = get_db_connection(db_path)
    verified_at = datetime.now(timezone.utc).isoformat()
    try:
        with conn:
            cursor = conn.cursor()
            # Ensure creator exists, or create them
            cursor.execute("SELECT id FROM creators WHERE id = ?", (creator_id,))
            if cursor.fetchone():
                cursor.execute(
                    "UPDATE creators SET is_verified_human = 1, certificate_id = ?, verified_at = ? WHERE id = ?",
                    (certificate_id, verified_at, creator_id)
                )
            else:
                cursor.execute(
                    "INSERT INTO creators (id, is_verified_human, certificate_id, verified_at) VALUES (?, 1, ?, ?)",
                    (creator_id, certificate_id, verified_at)
                )
    finally:
        conn.close()

def insert_submission(submission_id, creator_id, content, classification, confidence_score, 
                      llm_score, stylometric_score, complexity_score, db_path=None):
    if db_path is None:
        db_path = DEFAULT_DB_PATH
    conn = get_db_connection(db_path)
    created_at = datetime.now(timezone.utc).isoformat()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute(
                """INSERT INTO submissions 
                   (id, creator_id, content, classification, confidence_score, llm_score, stylometric_score, complexity_score, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'classified', ?)""",
                (submission_id, creator_id, content, classification, confidence_score, llm_score, stylometric_score, complexity_score, created_at)
            )
    finally:
        conn.close()

def get_submission(submission_id, db_path=None):
    if db_path is None:
        db_path = DEFAULT_DB_PATH
    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,))
        row = cursor.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()

def insert_appeal(appeal_id, submission_id, reason, db_path=None):
    if db_path is None:
        db_path = DEFAULT_DB_PATH
    conn = get_db_connection(db_path)
    created_at = datetime.now(timezone.utc).isoformat()
    try:
        with conn:
            cursor = conn.cursor()
            # Update submission status to 'under_review'
            cursor.execute("UPDATE submissions SET status = 'under_review' WHERE id = ?", (submission_id,))
            
            # Insert appeal
            cursor.execute(
                "INSERT INTO appeals (id, submission_id, reason, status, created_at) VALUES (?, ?, ?, 'under_review', ?)",
                (appeal_id, submission_id, reason, created_at)
            )
    finally:
        conn.close()

def get_appeal_for_submission(submission_id, db_path=None):
    if db_path is None:
        db_path = DEFAULT_DB_PATH
    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM appeals WHERE submission_id = ?", (submission_id,))
        row = cursor.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()

def get_audit_logs(limit=50, db_path=None):
    """Retrieves standard audit logs by joining submissions and appeals."""
    if db_path is None:
        db_path = DEFAULT_DB_PATH
    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT 
                s.id,
                s.creator_id,
                s.classification,
                s.confidence_score,
                s.llm_score,
                s.stylometric_score,
                s.complexity_score,
                s.status,
                s.created_at,
                a.reason AS appeal_reason,
                a.reason AS appeal_reasoning,
                a.created_at AS appealed_at
            FROM submissions s
            LEFT JOIN appeals a ON s.id = a.submission_id
            ORDER BY s.created_at DESC
            LIMIT ?
        """, (limit,))
        rows = cursor.fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()

def get_analytics_summary(db_path=None):
    """Generates counts and stats for the dashboard."""
    if db_path is None:
        db_path = DEFAULT_DB_PATH
    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()
        
        # Total submissions
        cursor.execute("SELECT COUNT(*) FROM submissions")
        total_submissions = cursor.fetchone()[0]
        
        # Classifications breakdown
        cursor.execute("SELECT classification, COUNT(*) FROM submissions GROUP BY classification")
        classifications = {row[0]: row[1] for row in cursor.fetchall()}
        
        # Total appeals
        cursor.execute("SELECT COUNT(*) FROM appeals")
        total_appeals = cursor.fetchone()[0]
        
        # Verified creators
        cursor.execute("SELECT COUNT(*) FROM creators WHERE is_verified_human = 1")
        verified_creators = cursor.fetchone()[0]
        
        # Average confidence score
        cursor.execute("SELECT AVG(confidence_score) FROM submissions")
        avg_confidence = cursor.fetchone()[0] or 0.0
        
        # Recent submissions (limit 5) for activity list
        cursor.execute("SELECT id, creator_id, classification, confidence_score, created_at, status FROM submissions ORDER BY created_at DESC LIMIT 5")
        recent = [dict(row) for row in cursor.fetchall()]
        
        return {
            "total_submissions": total_submissions,
            "classifications": {
                "human": classifications.get("human", 0),
                "ai": classifications.get("ai", 0),
                "uncertain": classifications.get("uncertain", 0)
            },
            "total_appeals": total_appeals,
            "verified_creators": verified_creators,
            "avg_confidence": round(avg_confidence, 2),
            "recent_submissions": recent
        }
    finally:
        conn.close()
