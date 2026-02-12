"""Unit tests for calibration tracker."""

from __future__ import annotations

import pytest

from polybot.models.calibration import CalibrationTracker


class TestCalibrationTracker:
    """Test suite for CalibrationTracker."""

    @pytest.fixture
    def tracker(self):
        """Create a calibration tracker instance."""
        return CalibrationTracker()

    def test_initialization(self, tracker):
        """Test tracker initialization."""
        assert len(tracker.predictions) == 0

    def test_record_prediction(self, tracker):
        """Test recording a single prediction."""
        tracker.record(0.70, True)

        assert len(tracker.predictions) == 1
        assert tracker.predictions[0].predicted == 0.70
        assert tracker.predictions[0].actual is True

    def test_record_multiple_predictions(self, tracker):
        """Test recording multiple predictions."""
        tracker.record(0.70, True)
        tracker.record(0.30, False)
        tracker.record(0.50, True)

        assert len(tracker.predictions) == 3

    def test_brier_score_empty(self, tracker):
        """Test Brier score with no predictions."""
        score = tracker.brier_score()
        assert score == 0.0

    def test_brier_score_perfect(self, tracker):
        """Test Brier score with perfect predictions."""
        tracker.record(1.0, True)
        tracker.record(0.0, False)
        tracker.record(1.0, True)
        tracker.record(0.0, False)

        score = tracker.brier_score()

        # Perfect predictions: score = 0
        assert score == pytest.approx(0.0)

    def test_brier_score_worst(self, tracker):
        """Test Brier score with worst predictions."""
        tracker.record(0.0, True)
        tracker.record(1.0, False)

        score = tracker.brier_score()

        # Worst predictions: (0-1)^2 + (1-0)^2 = 2, avg = 1
        assert score == pytest.approx(1.0)

    def test_brier_score_mixed(self, tracker):
        """Test Brier score with mixed predictions."""
        tracker.record(0.70, True)  # Error = (0.70 - 1)^2 = 0.09
        tracker.record(0.30, False)  # Error = (0.30 - 0)^2 = 0.09

        score = tracker.brier_score()

        # Average error = (0.09 + 0.09) / 2 = 0.09
        assert score == pytest.approx(0.09)

    def test_brier_score_fifty_fifty(self, tracker):
        """Test Brier score with 50/50 predictions."""
        tracker.record(0.50, True)  # Error = 0.25
        tracker.record(0.50, False)  # Error = 0.25

        score = tracker.brier_score()

        assert score == pytest.approx(0.25)

    def test_brier_by_band_empty(self, tracker):
        """Test Brier by band with no predictions."""
        results = tracker.brier_by_band(n_bands=10)
        assert results == {}

    def test_brier_by_band(self, tracker):
        """Test Brier score by probability bands."""
        # Add predictions in different bands
        tracker.record(0.15, True)  # Band 0.1-0.2
        tracker.record(0.18, False)  # Band 0.1-0.2
        tracker.record(0.75, True)  # Band 0.7-0.8
        tracker.record(0.72, True)  # Band 0.7-0.8

        results = tracker.brier_by_band(n_bands=10)

        # Should have 10 bands
        assert len(results) == 10

        # Band 0.1-0.2 should have Brier score
        band_1 = results.get("0.1-0.2")
        assert band_1 is not None
        assert band_1 > 0

        # Band 0.7-0.8 should have Brier score
        band_7 = results.get("0.7-0.8")
        assert band_7 is not None

    def test_brier_by_band_empty_bands(self, tracker):
        """Test that empty bands return 0.0."""
        tracker.record(0.15, True)

        results = tracker.brier_by_band(n_bands=10)

        # Most bands should be 0.0
        empty_band = results.get("0.5-0.6")
        assert empty_band == 0.0

    def test_calibration_offset_positive(self, tracker):
        """Test calibration offset when model under-predicts."""
        # Model says 0.60-0.70 but outcomes are mostly True
        tracker.record(0.65, True)
        tracker.record(0.68, True)
        tracker.record(0.62, True)
        tracker.record(0.69, False)

        offset = tracker.calibration_offset("0.6-0.7")

        # Avg predicted ≈ 0.66, avg actual = 0.75
        # Offset should be positive (need to increase predictions)
        assert offset > 0

    def test_calibration_offset_negative(self, tracker):
        """Test calibration offset when model over-predicts."""
        # Model says 0.60-0.70 but outcomes are mostly False
        tracker.record(0.65, False)
        tracker.record(0.68, False)
        tracker.record(0.62, False)
        tracker.record(0.69, True)

        offset = tracker.calibration_offset("0.6-0.7")

        # Avg predicted ≈ 0.66, avg actual = 0.25
        # Offset should be negative (need to decrease predictions)
        assert offset < 0

    def test_calibration_offset_perfect(self, tracker):
        """Test calibration offset with perfect calibration."""
        # Add predictions where predicted = actual rate
        # E.g., if we predict 0.70, we should be right 70% of the time
        for i in range(10):
            tracker.record(0.65, i < 7)  # 7 True out of 10 ≈ 0.65 predicted

        offset = tracker.calibration_offset("0.6-0.7")

        # Should be close to 0
        assert abs(offset) < 0.1

    def test_calibration_offset_invalid_band(self, tracker):
        """Test calibration offset with invalid band."""
        tracker.record(0.50, True)

        offset = tracker.calibration_offset("invalid")

        assert offset == 0.0

    def test_calibration_offset_empty_band(self, tracker):
        """Test calibration offset with no predictions in band."""
        tracker.record(0.20, True)

        offset = tracker.calibration_offset("0.6-0.7")

        assert offset == 0.0

    def test_clear(self, tracker):
        """Test clearing predictions."""
        tracker.record(0.70, True)
        tracker.record(0.30, False)

        assert len(tracker.predictions) == 2

        tracker.clear()

        assert len(tracker.predictions) == 0

    def test_get_stats_empty(self, tracker):
        """Test stats with no predictions."""
        stats = tracker.get_stats()

        assert stats["count"] == 0
        assert stats["brier_score"] == 0.0

    def test_get_stats(self, tracker):
        """Test stats computation."""
        tracker.record(0.70, True)
        tracker.record(0.30, False)
        tracker.record(0.80, True)
        tracker.record(0.40, False)

        stats = tracker.get_stats()

        assert stats["count"] == 4
        assert stats["brier_score"] > 0
        assert 0 <= stats["avg_predicted"] <= 1
        assert 0 <= stats["avg_actual"] <= 1

    def test_get_stats_all_true(self, tracker):
        """Test stats with all True outcomes."""
        tracker.record(0.70, True)
        tracker.record(0.80, True)
        tracker.record(0.90, True)

        stats = tracker.get_stats()

        assert stats["avg_actual"] == 1.0

    def test_get_stats_all_false(self, tracker):
        """Test stats with all False outcomes."""
        tracker.record(0.30, False)
        tracker.record(0.20, False)
        tracker.record(0.10, False)

        stats = tracker.get_stats()

        assert stats["avg_actual"] == 0.0

    def test_brier_score_decreases_with_accuracy(self):
        """Test that better predictions have lower Brier score."""
        # Good predictions
        tracker_good = CalibrationTracker()
        tracker_good.record(0.90, True)
        tracker_good.record(0.10, False)
        tracker_good.record(0.85, True)
        tracker_good.record(0.15, False)

        # Bad predictions
        tracker_bad = CalibrationTracker()
        tracker_bad.record(0.20, True)
        tracker_bad.record(0.80, False)
        tracker_bad.record(0.30, True)
        tracker_bad.record(0.70, False)

        score_good = tracker_good.brier_score()
        score_bad = tracker_bad.brier_score()

        assert score_good < score_bad

    def test_multiple_bands(self, tracker):
        """Test with different number of bands."""
        # Add predictions across range
        for i in range(100):
            prob = i / 100.0
            outcome = i >= 50  # True for upper half
            tracker.record(prob, outcome)

        results_5 = tracker.brier_by_band(n_bands=5)
        results_10 = tracker.brier_by_band(n_bands=10)

        # Check that we get results (exact count may vary with rounding edge cases)
        assert len(results_5) == 5
        assert len(results_10) == 10

        # All results should have valid Brier scores
        for score in results_5.values():
            assert 0.0 <= score <= 1.0
        for score in results_10.values():
            assert 0.0 <= score <= 1.0

    def test_edge_case_probability_zero(self, tracker):
        """Test with probability 0.0."""
        tracker.record(0.0, False)

        score = tracker.brier_score()
        assert score == 0.0

    def test_edge_case_probability_one(self, tracker):
        """Test with probability 1.0."""
        tracker.record(1.0, True)

        score = tracker.brier_score()
        assert score == 0.0

    def test_realistic_calibration_scenario(self, tracker):
        """Test with realistic trading scenario."""
        # Simulate a model that's slightly overconfident
        # When it says 0.70, outcomes are really 0.65
        predictions = [
            (0.65, True),
            (0.70, True),
            (0.68, False),  # Miss
            (0.72, True),
            (0.66, True),
            (0.69, False),  # Miss
            (0.71, True),
            (0.67, True),
        ]

        for pred, actual in predictions:
            tracker.record(pred, actual)

        # Check overall Brier score
        score = tracker.brier_score()
        assert 0.0 <= score <= 0.5  # Should be reasonable

        # Check calibration offset
        offset = tracker.calibration_offset("0.6-0.7")
        # Avg predicted ≈ 0.685, actual = 6/8 = 0.75
        # Should suggest slight positive offset
        assert -0.2 <= offset <= 0.2
