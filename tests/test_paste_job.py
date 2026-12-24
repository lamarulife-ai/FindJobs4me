import customtkinter as ctk

from job_pilot.models import CandidateProfile
from job_pilot.scam_check import check_posting
from job_pilot.ui.paste_job import PasteJobModal, analyze


def test_scam_signs():
    bad = "Direct joining, no interview. Pay Rs 1500 registration fee. WhatsApp hr.tcs@gmail.com"
    assert len(check_posting(bad)) == 4
    assert check_posting("We never charge any registration fee. Apply at careers@acme.com") == []


def test_analyze_with_and_without_resume():
    text = "QA Automation Engineer\nMust have Python, Selenium and Kubernetes."
    report, job = analyze(text, CandidateProfile(primary_role="QA Engineer", skills=["Python", "Selenium"]))
    assert job and "Kubernetes" in job.missing_skills and "Match score" in report
    assert analyze(text, CandidateProfile())[1] is None


def test_window_runs():
    app = ctk.CTk()
    app.config = None
    app._sync_profile_from_sidebar = lambda: CandidateProfile()
    modal = PasteJobModal(app)
    modal.input.insert("1.0", "Tester\nPay Rs 500 deposit")
    modal.run_check()
    assert "pay money" in modal.output.get("1.0", "end")
    app.destroy()
