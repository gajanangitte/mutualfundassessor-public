"""Tests for SIP auto-processing in tracker.py."""
import pytest
import httpx
from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

pytestmark = pytest.mark.asyncio(loop_scope="session")


class TestSIPProcessing:
    """Test that SIP installments are correctly created and holdings updated."""

    @pytest.fixture
    def mock_db(self):
        """Create a mock async database session."""
        db = AsyncMock()
        return db

    async def test_sip_skips_future_dates(self):
        """SIP scheduled for 28th should not process on the 8th."""
        from app.services.tracker import process_sip_installments
        from unittest.mock import MagicMock

        holding = MagicMock()
        holding.id = 1
        holding.is_sip = True
        holding.sip_active = True
        holding.sip_amount = 5000.0
        holding.sip_day = 28
        holding.sip_end_date = None
        holding.scheme_code = "129047"
        holding.units = 27.43
        holding.invested_amount = 14999.0
        holding.created_at = datetime.now()  # Created today

        db = AsyncMock()
        # Mock the query to return our holding
        result_mock = MagicMock()
        result_mock.scalars.return_value.all.return_value = [holding]
        db.execute.return_value = result_mock

        # If today is before the 28th, SIP should not process
        with patch("app.services.tracker.date") as mock_date:
            mock_date.today.return_value = date(2026, 3, 8)
            mock_date.side_effect = lambda *a, **kw: date(*a, **kw)
            result = await process_sip_installments(db)

        # No SIP should have been created (date hasn't passed)
        assert result["created"] == 0

    async def test_sip_processes_on_date(self):
        """SIP should process when the SIP date has passed."""
        from app.services.tracker import process_sip_installments
        from unittest.mock import MagicMock

        holding = MagicMock()
        holding.id = 1
        holding.is_sip = True
        holding.sip_active = True
        holding.sip_amount = 5000.0
        holding.sip_day = 5
        holding.sip_end_date = None
        holding.scheme_code = "129047"
        holding.units = 27.43
        holding.invested_amount = 14999.0
        holding.created_at = datetime(2026, 3, 1)

        db = AsyncMock()
        # First execute returns holdings, second returns no existing txn
        holdings_result = MagicMock()
        holdings_result.scalars.return_value.all.return_value = [holding]

        no_txn_result = MagicMock()
        no_txn_result.scalar_one_or_none.return_value = None

        db.execute.side_effect = [holdings_result, no_txn_result]

        with patch("app.services.tracker.fetch_nav_on_date", return_value=100.0):
            with patch("app.services.tracker.date") as mock_date:
                mock_date.today.return_value = date(2026, 3, 8)
                mock_date.side_effect = lambda *a, **kw: date(*a, **kw)
                result = await process_sip_installments(db)

        assert result["created"] == 1
        # Units should be updated: 5000 / 100 = 50 units added
        assert holding.units == 27.43 + 50.0
        assert holding.invested_amount == 14999.0 + 5000.0

    async def test_sip_idempotency(self):
        """Running SIP processor twice should not create duplicate transactions."""
        from app.services.tracker import process_sip_installments
        from unittest.mock import MagicMock

        holding = MagicMock()
        holding.id = 1
        holding.is_sip = True
        holding.sip_active = True
        holding.sip_amount = 3000.0
        holding.sip_day = 5
        holding.sip_end_date = None
        holding.scheme_code = "116725"
        holding.units = 16.08
        holding.invested_amount = 3000.0
        holding.created_at = datetime(2026, 3, 1)

        db = AsyncMock()
        holdings_result = MagicMock()
        holdings_result.scalars.return_value.all.return_value = [holding]

        # Simulate existing transaction (already processed)
        existing_txn = MagicMock()
        existing_result = MagicMock()
        existing_result.scalar_one_or_none.return_value = existing_txn

        db.execute.side_effect = [holdings_result, existing_result]

        with patch("app.services.tracker.date") as mock_date:
            mock_date.today.return_value = date(2026, 3, 8)
            mock_date.side_effect = lambda *a, **kw: date(*a, **kw)
            result = await process_sip_installments(db)

        assert result["created"] == 0
        assert result["skipped"] == 1

    async def test_sip_inactive_skipped(self):
        """Inactive SIPs should not be processed."""
        from app.services.tracker import process_sip_installments
        from unittest.mock import MagicMock

        holding = MagicMock()
        holding.is_sip = True
        holding.sip_active = False  # Inactive
        holding.sip_amount = 5000.0

        db = AsyncMock()
        result_mock = MagicMock()
        # sip_active=False won't be returned by the query (WHERE clause filters it)
        result_mock.scalars.return_value.all.return_value = []
        db.execute.return_value = result_mock

        result = await process_sip_installments(db)
        assert result["created"] == 0

    async def test_nav_fetch_on_date(self):
        """NAV fetch should parse the exact requested date."""
        from app.services.tracker import fetch_nav_on_date

        response = MagicMock()
        response.status_code = 200
        response.json.return_value = {
            "data": [
                {"date": "06-03-2026", "nav": "123.45"},
                {"date": "05-03-2026", "nav": "122.10"},
            ]
        }
        client = AsyncMock()
        client.get.return_value = response

        with patch("app.services.tracker.httpx.AsyncClient") as client_cls:
            client_cls.return_value.__aenter__.return_value = client
            nav = await fetch_nav_on_date("129047", date(2026, 3, 6))

        assert nav == 123.45

    async def test_nav_fetch_returns_none_when_provider_is_unavailable(self):
        """A provider outage must not crash the scheduled SIP job."""
        from app.services.tracker import fetch_nav_on_date

        client = AsyncMock()
        client.get.side_effect = httpx.ConnectError("DNS unavailable")

        with patch("app.services.tracker.httpx.AsyncClient") as client_cls:
            client_cls.return_value.__aenter__.return_value = client
            nav = await fetch_nav_on_date("129047", date(2026, 3, 6))

        assert nav is None
