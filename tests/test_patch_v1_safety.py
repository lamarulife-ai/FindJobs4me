from datetime import date, timedelta

from job_pilot.relevance import is_within_days
from job_pilot.scam_check import check_posting


def test_future_dated_jobs_do_not_pass_recent_filter():
    today = date(2026, 12, 24)
    future = (today + timedelta(days=2)).isoformat()
    assert not is_within_days(future, 7, today)


def test_today_and_recent_jobs_still_pass():
    today = date(2026, 12, 24)
    assert is_within_days(today.isoformat(), 7, today)
    assert is_within_days((today - timedelta(days=7)).isoformat(), 7, today)


def test_old_and_unknown_dates_keep_existing_behavior():
    today = date(2026, 12, 24)
    assert not is_within_days((today - timedelta(days=8)).isoformat(), 7, today)
    assert is_within_days("", 7, today)


def test_scams_are_detected_and_clean_denials_are_not_flagged():
    bad = "Direct joining, no interview. Pay Rs 1500 registration fee. WhatsApp hr.tcs@gmail.com"
    assert len(check_posting(bad)) == 4
    assert check_posting("We never charge any registration fee. Apply at careers@acme.com") == []


def test_unrelated_negation_does_not_hide_later_fee_warning():
    text = "We do not require original certificates. Pay Rs 1500 registration fee."
    assert any("pay money" in warning.lower() for warning in check_posting(text))


def test_explicit_no_fee_and_no_whatsapp_statements_are_not_flagged():
    text = "We do not charge any registration fee. We do not use WhatsApp for recruitment."
    assert check_posting(text) == []


def test_empty_or_non_string_input_is_safe():
    assert check_posting("") == []
    assert check_posting(None) == []
