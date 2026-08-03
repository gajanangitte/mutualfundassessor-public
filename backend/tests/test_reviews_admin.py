"""Integration tests for the admin reviews (customer feedback) endpoint."""

import pytest

REVIEWS_URL = "/api/analysis/reviews"


@pytest.mark.asyncio
async def test_reviews_disabled_without_admin_secret(async_client, monkeypatch):
    monkeypatch.delenv("ADMIN_SECRET", raising=False)
    resp = await async_client.get(REVIEWS_URL)
    assert resp.status_code == 403
    assert "disabled" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_reviews_forbidden_with_wrong_secret(async_client, monkeypatch):
    monkeypatch.setenv("ADMIN_SECRET", "s3cr3t")
    resp = await async_client.get(REVIEWS_URL, headers={"X-Admin-Secret": "wrong"})
    assert resp.status_code == 403
    resp2 = await async_client.get(REVIEWS_URL)  # no header at all
    assert resp2.status_code == 403


@pytest.mark.asyncio
async def test_reviews_ok_with_correct_secret(async_client, monkeypatch):
    monkeypatch.setenv("ADMIN_SECRET", "s3cr3t")
    resp = await async_client.get(REVIEWS_URL, headers={"X-Admin-Secret": "s3cr3t"})
    assert resp.status_code == 200
    body = resp.json()
    assert "summary" in body and "reviews" in body
    summary = body["summary"]
    for key in ("total", "avg_rating", "with_text", "skipped",
                "rating_distribution", "by_trigger"):
        assert key in summary
    # Empty DB in tests
    assert summary["total"] == 0
    assert body["reviews"] == []
