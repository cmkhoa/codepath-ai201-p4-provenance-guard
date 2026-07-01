import unittest
import os
import json
import sqlite3
from unittest.mock import patch

# Set environment variable to prevent actual Groq calls
os.environ["GROQ_API_KEY"] = "mock_key"

import database
import detector
import app as flask_app

TEST_DB_PATH = "test_provenance_guard.db"

class ProvenanceGuardTestCase(unittest.TestCase):
    
    @classmethod
    def setUpClass(cls):
        # Point the app and database to use the test db path
        database.DEFAULT_DB_PATH = TEST_DB_PATH
        flask_app.database.DEFAULT_DB_PATH = TEST_DB_PATH
        
    def setUp(self):
        # Ensure fresh database for each test
        if os.path.exists(TEST_DB_PATH):
            os.remove(TEST_DB_PATH)
        database.init_db(TEST_DB_PATH)
        
        # Configure app for testing
        flask_app.app.config["TESTING"] = True
        self.client = flask_app.app.test_client()
        
        # Reset limiter for tests to prevent rate limit noise on other endpoints
        flask_app.limiter.reset()

    def tearDown(self):
        # Clean up database
        if os.path.exists(TEST_DB_PATH):
            try:
                os.remove(TEST_DB_PATH)
            except PermissionError:
                pass

    @patch("detector.get_groq_llm_score")
    @patch("detector.get_stylometric_heuristics_score")
    @patch("detector.get_complexity_score")
    def test_submit_high_confidence_human(self, mock_complexity, mock_stylometric, mock_groq):
        """Test submitting human text that results in high-confidence human classification."""
        mock_groq.return_value = (0.95, "Strong human markers.")
        mock_stylometric.return_value = 0.90
        mock_complexity.return_value = 0.85
        
        payload = {
            "content": "This is a beautiful story written from the heart by a real author.",
            "creator_id": "creator_human_1"
        }
        response = self.client.post("/api/submit", json=payload)
        self.assertEqual(response.status_code, 201)
        
        data = response.get_json()
        self.assertEqual(data["classification"], "human")
        self.assertGreaterEqual(data["confidence_score"], 0.70)
        self.assertEqual(data["label"]["variant"], "high-confidence-human")
        self.assertIn("Verified Human Expression", data["label"]["badge"])
        
        # Verify db entry
        sub = database.get_submission(data["submission_id"], TEST_DB_PATH)
        self.assertIsNotNone(sub)
        self.assertEqual(sub["classification"], "human")

    @patch("detector.get_groq_llm_score")
    @patch("detector.get_stylometric_heuristics_score")
    @patch("detector.get_complexity_score")
    def test_submit_high_confidence_ai(self, mock_complexity, mock_stylometric, mock_groq):
        """Test submitting text that results in high-confidence AI classification."""
        mock_groq.return_value = (0.02, "Highly uniform syntax.")
        mock_stylometric.return_value = 0.10
        mock_complexity.return_value = 0.15
        
        payload = {
            "content": "As an AI, I am programmed to generate coherent text segments.",
            "creator_id": "creator_ai_1"
        }
        response = self.client.post("/api/submit", json=payload)
        self.assertEqual(response.status_code, 201)
        
        data = response.get_json()
        self.assertEqual(data["classification"], "ai")
        self.assertLessEqual(data["confidence_score"], 0.20)
        self.assertEqual(data["label"]["variant"], "high-confidence-ai")
        
        # Verify db entry
        sub = database.get_submission(data["submission_id"], TEST_DB_PATH)
        self.assertEqual(sub["classification"], "ai")

    @patch("detector.get_groq_llm_score")
    @patch("detector.get_stylometric_heuristics_score")
    @patch("detector.get_complexity_score")
    def test_submit_uncertain(self, mock_complexity, mock_stylometric, mock_groq):
        """Test submitting text that results in uncertain classification."""
        mock_groq.return_value = (0.45, "Ambiguous style markers.")
        mock_stylometric.return_value = 0.50
        mock_complexity.return_value = 0.40
        
        payload = {
            "content": "Some mixed content with spelling mistakes and structured layouts.",
            "creator_id": "creator_uncertain_1"
        }
        response = self.client.post("/api/submit", json=payload)
        self.assertEqual(response.status_code, 201)
        
        data = response.get_json()
        self.assertEqual(data["classification"], "uncertain")
        self.assertTrue(0.20 < data["confidence_score"] < 0.70)
        self.assertEqual(data["label"]["variant"], "uncertain")

    def test_submit_invalid_payload(self):
        """Test missing fields return bad request 400 errors."""
        response = self.client.post("/api/submit", json={"creator_id": "creator_1"})
        self.assertEqual(response.status_code, 400)
        
        response = self.client.post("/api/submit", json={"content": "Some text."})
        self.assertEqual(response.status_code, 400)

    @patch("detector.get_groq_llm_score")
    @patch("detector.get_stylometric_heuristics_score")
    @patch("detector.get_complexity_score")
    def test_appeals_workflow(self, mock_complexity, mock_stylometric, mock_groq):
        """Test submitting an appeal and checking status transition."""
        mock_groq.return_value = (0.05, "Likely AI generated.")
        mock_stylometric.return_value = 0.12
        mock_complexity.return_value = 0.18
        
        # Create submission
        payload = {"content": "Text to appeal", "creator_id": "creator_to_appeal"}
        res_submit = self.client.post("/api/submit", json=payload)
        sub_id = res_submit.get_json()["submission_id"]
        
        # Appeal submission
        appeal_payload = {
            "submission_id": sub_id,
            "reason": "This is original work, inspired by old folklore."
        }
        res_appeal = self.client.post("/api/appeal", json=appeal_payload)
        self.assertEqual(res_appeal.status_code, 201)
        
        appeal_data = res_appeal.get_json()
        self.assertIsNotNone(appeal_data["appeal_id"])
        self.assertEqual(appeal_data["status"], "under_review")
        
        # Check database status updated
        sub = database.get_submission(sub_id, TEST_DB_PATH)
        self.assertEqual(sub["status"], "under_review")
        
        # Attempt duplicate appeal
        res_duplicate = self.client.post("/api/appeal", json=appeal_payload)
        self.assertEqual(res_duplicate.status_code, 400)

    def test_appeal_nonexistent_submission(self):
        """Test appeal for non-existent submission returns 404."""
        appeal_payload = {
            "submission_id": "does-not-exist",
            "reason": "This is original work."
        }
        response = self.client.post("/api/appeal", json=appeal_payload)
        self.assertEqual(response.status_code, 404)

    @patch("detector.get_groq_llm_score")
    @patch("detector.get_stylometric_heuristics_score")
    @patch("detector.get_complexity_score")
    def test_verified_creator_workflow(self, mock_complexity, mock_stylometric, mock_groq):
        """Test verified creator certificate issuance and bypass logic."""
        mock_groq.return_value = (0.02, "Uniform styling.")
        mock_stylometric.return_value = 0.10
        mock_complexity.return_value = 0.15
        
        creator_id = "creator_pro_writer"
        
        # Verify the creator
        verify_payload = {
            "creator_id": creator_id,
            "proof_data": "https://portfolio.mywriting.com"
        }
        res_verify = self.client.post("/api/creator/verify", json=verify_payload)
        self.assertEqual(res_verify.status_code, 200)
        verify_data = res_verify.get_json()
        self.assertTrue(verify_data["is_verified_human"])
        self.assertIsNotNone(verify_data["certificate_id"])
        
        # Submit content from verified creator (should bypass scoring thresholds or return certified status)
        submit_payload = {
            "content": "This text looks highly uniform but I am verified.",
            "creator_id": creator_id
        }
        res_submit = self.client.post("/api/submit", json=submit_payload)
        self.assertEqual(res_submit.status_code, 201)
        
        submit_data = res_submit.get_json()
        self.assertEqual(submit_data["classification"], "human")
        self.assertEqual(submit_data["confidence_score"], 1.0)
        self.assertEqual(submit_data["provenance_certificate"]["certificate_id"], verify_data["certificate_id"])

    @patch("detector.get_groq_llm_score")
    @patch("detector.get_stylometric_heuristics_score")
    @patch("detector.get_complexity_score")
    def test_rate_limiting(self, mock_complexity, mock_stylometric, mock_groq):
        """Test that rate limit of 5 per minute triggers 429 when exceeded."""
        mock_groq.return_value = (0.80, "Human.")
        mock_stylometric.return_value = 0.75
        mock_complexity.return_value = 0.85
        
        payload = {"content": "Fast text", "creator_id": "creator_fast"}
        
        # Make 5 successful submissions
        for _ in range(5):
            res = self.client.post("/api/submit", json=payload)
            self.assertEqual(res.status_code, 201)
            
        # The 6th submission should exceed rate limits and return 429
        res_limit = self.client.post("/api/submit", json=payload)
        self.assertEqual(res_limit.status_code, 429)
        self.assertEqual(res_limit.get_json()["error"], "Rate limit exceeded")

if __name__ == "__main__":
    unittest.main()
