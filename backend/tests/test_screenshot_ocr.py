"""Tests for the screenshot/image portfolio importer (Gemini Vision)."""

import sys
import types as _t

import pytest

from app.services.importers.screenshot_ocr import extract_from_image


class TestGuards:
    @pytest.mark.asyncio
    async def test_missing_key_raises_valueerror(self):
        with pytest.raises(ValueError, match="[Gg]emini"):
            await extract_from_image(b"\x89PNG\r\n", "image/png", None)

    @pytest.mark.asyncio
    async def test_unsupported_mime_raises_valueerror(self):
        with pytest.raises(ValueError, match="[Uu]nsupported"):
            await extract_from_image(b"data", "image/tiff", "fake-key")


class _FakeBlob:
    def __init__(self, mime_type=None, data=None, **kw):
        self.mime_type = mime_type
        self.data = data


class _FakePart:
    def __init__(self, text=None, inline_data=None, **kw):
        self.text = text
        self.inline_data = inline_data


class _FakeContent:
    def __init__(self, parts=None, **kw):
        self.parts = parts or []


class _FakeCfg:
    def __init__(self, **kw):
        pass


class _FakeResponse:
    text = '[{"fund_name": "Parag Parikh Flexi Cap Fund", "units": 100.5, "invested_amount": 5547.6}]'


class _CapturingModels:
    def __init__(self, sink):
        self._sink = sink

    def generate_content(self, model=None, config=None, contents=None):
        # Capture the Blob so the test can assert what bytes were sent.
        for content in contents:
            for part in content.parts:
                if getattr(part, "inline_data", None) is not None:
                    self._sink["blob"] = part.inline_data
        return _FakeResponse()


class _FakeClient:
    _sink = {}

    def __init__(self, api_key=None):
        self.models = _CapturingModels(_FakeClient._sink)


def _install_fake_genai(monkeypatch):
    """Inject a fake `google.genai` + `google.genai.types` so extract_from_image
    runs without the real SDK or network."""
    genai_mod = _t.ModuleType("google.genai")
    genai_mod.Client = _FakeClient
    types_mod = _t.ModuleType("google.genai.types")
    types_mod.GenerateContentConfig = _FakeCfg
    types_mod.Content = _FakeContent
    types_mod.Part = _FakePart
    types_mod.Blob = _FakeBlob
    genai_mod.types = types_mod
    google_pkg = sys.modules.get("google") or _t.ModuleType("google")
    monkeypatch.setitem(sys.modules, "google", google_pkg)
    monkeypatch.setitem(sys.modules, "google.genai", genai_mod)
    monkeypatch.setitem(sys.modules, "google.genai.types", types_mod)
    # `from google import genai` resolves `genai` as an ATTRIBUTE of the google
    # package, so if the real module was already imported by another test we must
    # override the attribute too — not just sys.modules.
    monkeypatch.setattr(google_pkg, "genai", genai_mod, raising=False)
    _FakeClient._sink.clear()


class TestServiceUnavailable:
    """Quota / rate-limit / 5xx from Gemini must surface as a distinct
    ScreenshotServiceUnavailable (→ HTTP 503), not a 'bad image' ValueError."""

    @pytest.mark.asyncio
    async def test_quota_error_becomes_service_unavailable(self, monkeypatch):
        from app.services.importers.screenshot_ocr import ScreenshotServiceUnavailable

        class _BoomModels:
            def generate_content(self, **kw):
                raise RuntimeError(
                    "429 RESOURCE_EXHAUSTED. Your prepayment credits are depleted."
                )

        class _BoomClient:
            def __init__(self, api_key=None):
                self.models = _BoomModels()

        _install_fake_genai(monkeypatch)
        # extract_from_image does `from google import genai; genai.Client(...)`,
        # so overriding Client on the injected fake module is sufficient.
        sys.modules["google.genai"].Client = _BoomClient

        with pytest.raises(ScreenshotServiceUnavailable):
            await extract_from_image(b"\x89PNG rawbytes", "image/png", "fake-key")

    def test_is_service_unavailable_detection(self):
        from app.services.importers.screenshot_ocr import _is_service_unavailable

        class _E(Exception):
            def __init__(self, msg, code=None):
                super().__init__(msg)
                self.code = code

        assert _is_service_unavailable(_E("429 RESOURCE_EXHAUSTED"))
        assert _is_service_unavailable(_E("boom", code=503))
        assert _is_service_unavailable(_E("quota exceeded"))
        assert _is_service_unavailable(_E("model is overloaded"))
        assert not _is_service_unavailable(_E("invalid argument: bad mime"))
        assert not _is_service_unavailable(_E("could not parse json"))

    """Regression: the Blob must receive RAW image bytes, not a base64 string.
    Passing base64 double-encodes the image and Gemini can't read it."""

    @pytest.mark.asyncio
    async def test_raw_bytes_passed_to_blob(self, monkeypatch):
        _install_fake_genai(monkeypatch)
        raw = b"\x89PNG\r\n\x1a\n-some-binary-image-bytes-\xff\xd8"
        holdings = await extract_from_image(raw, "image/png", "fake-key")
        blob = _FakeClient._sink["blob"]
        assert blob.data == raw, "Blob.data must be the raw bytes, not base64"
        assert isinstance(blob.data, (bytes, bytearray))
        assert blob.mime_type == "image/png"
        # And the fake JSON response is parsed into a holding.
        assert holdings[0]["scheme_name"] == "Parag Parikh Flexi Cap Fund"
        assert holdings[0]["units"] == 100.5
        assert holdings[0]["invested_amount"] == 5547.6
