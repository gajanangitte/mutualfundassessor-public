"""Tests for app.core.utils — sanitize_numpy recursive converter."""
import pytest
from app.core.utils import sanitize_numpy


class TestSanitizeNumpyWithNumpy:
    """Tests that exercise actual numpy type conversion."""

    @pytest.fixture(autouse=True)
    def _require_numpy(self):
        pytest.importorskip("numpy")

    def test_bool_true(self):
        import numpy as np
        result = sanitize_numpy(np.bool_(True))
        assert result is True
        assert type(result) is bool

    def test_bool_false(self):
        import numpy as np
        result = sanitize_numpy(np.bool_(False))
        assert result is False
        assert type(result) is bool

    def test_int32(self):
        import numpy as np
        result = sanitize_numpy(np.int32(42))
        assert result == 42
        assert type(result) is int

    def test_int64(self):
        import numpy as np
        result = sanitize_numpy(np.int64(-100))
        assert result == -100
        assert type(result) is int

    def test_float32(self):
        import numpy as np
        result = sanitize_numpy(np.float32(3.14))
        assert isinstance(result, float)
        assert abs(result - 3.14) < 0.001

    def test_float64(self):
        import numpy as np
        result = sanitize_numpy(np.float64(2.718281828))
        assert type(result) is float
        assert abs(result - 2.718281828) < 1e-6

    def test_float64_zero(self):
        import numpy as np
        result = sanitize_numpy(np.float64(0.0))
        assert result == 0.0
        assert type(result) is float

    def test_float64_negative(self):
        import numpy as np
        result = sanitize_numpy(np.float64(-99.5))
        assert result == -99.5
        assert type(result) is float

    def test_ndarray_1d(self):
        import numpy as np
        arr = np.array([1, 2, 3])
        result = sanitize_numpy(arr)
        assert result == [1, 2, 3]
        assert isinstance(result, list)

    def test_ndarray_2d(self):
        import numpy as np
        arr = np.array([[1, 2], [3, 4]])
        result = sanitize_numpy(arr)
        assert result == [[1, 2], [3, 4]]
        assert isinstance(result, list)
        assert isinstance(result[0], list)

    def test_ndarray_float(self):
        import numpy as np
        arr = np.array([1.1, 2.2, 3.3])
        result = sanitize_numpy(arr)
        assert isinstance(result, list)
        assert all(isinstance(x, float) for x in result)

    def test_dict_with_numpy_values(self):
        import numpy as np
        data = {
            "score": np.float64(85.5),
            "count": np.int32(10),
            "is_valid": np.bool_(True),
            "name": "test_fund",
        }
        result = sanitize_numpy(data)
        assert result == {"score": 85.5, "count": 10, "is_valid": True, "name": "test_fund"}
        assert type(result["score"]) is float
        assert type(result["count"]) is int
        assert type(result["is_valid"]) is bool
        assert type(result["name"]) is str

    def test_list_with_numpy_values(self):
        import numpy as np
        data = [np.float64(1.0), np.int64(2), np.bool_(False), "hello"]
        result = sanitize_numpy(data)
        assert result == [1.0, 2, False, "hello"]
        assert type(result[0]) is float
        assert type(result[1]) is int
        assert type(result[2]) is bool

    def test_tuple_preserved(self):
        import numpy as np
        data = (np.float64(1.0), np.int32(2))
        result = sanitize_numpy(data)
        assert isinstance(result, tuple)
        assert result == (1.0, 2)
        assert type(result[0]) is float

    def test_nested_dict_in_list(self):
        import numpy as np
        data = [
            {"score": np.float64(90.0), "features": [np.float64(1.0), np.float64(2.0)]},
            {"score": np.float64(80.0), "features": [np.float64(3.0), np.float64(4.0)]},
        ]
        result = sanitize_numpy(data)
        assert type(result[0]["score"]) is float
        assert type(result[0]["features"][0]) is float
        assert result[0]["score"] == 90.0
        assert result[1]["features"] == [3.0, 4.0]

    def test_deeply_nested(self):
        import numpy as np
        data = {"level1": {"level2": {"level3": np.float64(42.0)}}}
        result = sanitize_numpy(data)
        assert type(result["level1"]["level2"]["level3"]) is float
        assert result["level1"]["level2"]["level3"] == 42.0

    def test_mixed_list_with_dicts_and_arrays(self):
        import numpy as np
        data = {
            "funds": [
                {"name": "Fund A", "scores": np.array([85.5, 90.1, 78.3])},
                {"name": "Fund B", "scores": np.array([70.0, 65.5, 80.2])},
            ],
            "total_count": np.int64(2),
            "avg_score": np.float64(78.27),
        }
        result = sanitize_numpy(data)
        assert isinstance(result["funds"][0]["scores"], list)
        assert type(result["total_count"]) is int
        assert type(result["avg_score"]) is float

    def test_nan_and_inf(self):
        import numpy as np
        import math
        data = {"nan_val": np.float64("nan"), "inf_val": np.float64("inf")}
        result = sanitize_numpy(data)
        assert type(result["nan_val"]) is float
        assert math.isnan(result["nan_val"])
        assert type(result["inf_val"]) is float
        assert math.isinf(result["inf_val"])

    def test_empty_containers(self):
        import numpy as np
        assert sanitize_numpy({}) == {}
        assert sanitize_numpy([]) == []
        assert sanitize_numpy(()) == ()

    def test_round_on_numpy_float_produces_native(self):
        """Verify the exact pattern that caused the original bug:
        round(numpy.float64(x), 2) returns numpy.float64, not float."""
        import numpy as np
        val = round(np.float64(3.14159), 2)
        # Before fix: type would be numpy.float64
        result = sanitize_numpy(val)
        assert type(result) is float
        assert result == 3.14

    def test_numpy_comparison_produces_native_bool(self):
        """Verify the pattern: numpy_val > threshold returns numpy.bool_."""
        import numpy as np
        comparison = np.float64(0.95) > 0.5
        result = sanitize_numpy(comparison)
        assert type(result) is bool
        assert result is True

    def test_numpy_exp_produces_native_float(self):
        """np.exp() returns numpy.float64 — verify it gets converted."""
        import numpy as np
        val = np.exp(1.0)
        result = sanitize_numpy(val)
        assert type(result) is float

    def test_numpy_corrcoef_result(self):
        """np.corrcoef returns a numpy array — verify conversion."""
        import numpy as np
        a = np.array([1.0, 2.0, 3.0])
        b = np.array([1.1, 2.1, 3.1])
        corr = np.corrcoef(a, b)[0, 1]
        result = sanitize_numpy(corr)
        assert type(result) is float


class TestSanitizeNumpyNativePython:
    """Tests that native Python types pass through unchanged."""

    def test_native_int(self):
        assert sanitize_numpy(42) == 42
        assert type(sanitize_numpy(42)) is int

    def test_native_float(self):
        assert sanitize_numpy(3.14) == 3.14
        assert type(sanitize_numpy(3.14)) is float

    def test_native_bool(self):
        assert sanitize_numpy(True) is True
        assert type(sanitize_numpy(True)) is bool

    def test_native_string(self):
        assert sanitize_numpy("hello") == "hello"

    def test_none(self):
        assert sanitize_numpy(None) is None

    def test_native_dict(self):
        data = {"a": 1, "b": 2.0, "c": True, "d": "text"}
        assert sanitize_numpy(data) == data

    def test_native_list(self):
        data = [1, 2.0, True, "text", None]
        assert sanitize_numpy(data) == data

    def test_native_nested(self):
        data = {"items": [{"x": 1}, {"x": 2}], "total": 2}
        result = sanitize_numpy(data)
        assert result == data

    def test_does_not_alter_native_types(self):
        """Ensure no unnecessary conversions happen with native types."""
        data = {"count": 5, "ratio": 0.5, "active": True}
        result = sanitize_numpy(data)
        assert result["count"] is data["count"] or result["count"] == data["count"]
        assert type(result["count"]) is int
        assert type(result["ratio"]) is float
        assert type(result["active"]) is bool
