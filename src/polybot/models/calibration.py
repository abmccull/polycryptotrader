"""Brier score tracker with feedback for probability calibration."""

from __future__ import annotations

from dataclasses import dataclass

from polybot.utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class Prediction:
    """A single prediction and its eventual outcome."""

    predicted: float
    actual: bool


class CalibrationTracker:
    """
    Tracks probability predictions and actual outcomes to compute calibration metrics.

    Uses Brier score to measure probabilistic forecast quality:
    Brier = (1/N) * sum((predicted - actual)^2)

    Perfect calibration: Brier = 0
    Worst calibration: Brier = 1
    """

    def __init__(self) -> None:
        """Initialize calibration tracker with empty history."""
        self.predictions: list[Prediction] = []

        logger.info("calibration_tracker_initialized")

    def record(self, predicted: float, actual: bool) -> None:
        """
        Record a prediction and its outcome.

        Args:
            predicted: Predicted probability in [0, 1]
            actual: True outcome (True = event occurred, False = did not occur)
        """
        prediction = Prediction(predicted=predicted, actual=actual)
        self.predictions.append(prediction)

        logger.debug(
            "prediction_recorded",
            predicted=predicted,
            actual=actual,
            total_predictions=len(self.predictions),
        )

    def brier_score(self) -> float:
        """
        Calculate overall Brier score.

        Returns:
            Brier score (lower is better, 0 is perfect)
        """
        if not self.predictions:
            return 0.0

        total_error = sum(
            (pred.predicted - float(pred.actual)) ** 2
            for pred in self.predictions
        )

        score = total_error / len(self.predictions)

        logger.debug(
            "brier_score_computed",
            score=score,
            n_predictions=len(self.predictions),
        )

        return score

    def brier_by_band(self, n_bands: int = 10) -> dict[str, float]:
        """
        Calculate Brier score bucketed by probability bands.

        Args:
            n_bands: Number of probability bands (e.g., 10 for deciles)

        Returns:
            Dictionary mapping band label to Brier score
            Example: {"0.0-0.1": 0.05, "0.1-0.2": 0.03, ...}
        """
        if not self.predictions:
            return {}

        # Initialize bands with consistent rounding
        band_width = 1.0 / n_bands
        bands: dict[str, list[Prediction]] = {}

        for i in range(n_bands):
            lower = round(i * band_width, 2)
            upper = round((i + 1) * band_width, 2)
            band_label = f"{lower:.1f}-{upper:.1f}"
            bands[band_label] = []

        # Bucket predictions
        for pred in self.predictions:
            band_idx = min(int(pred.predicted / band_width), n_bands - 1)
            lower = round(band_idx * band_width, 2)
            upper = round((band_idx + 1) * band_width, 2)
            band_label = f"{lower:.1f}-{upper:.1f}"

            if band_label not in bands:
                bands[band_label] = []
            bands[band_label].append(pred)

        # Compute Brier score per band
        results = {}
        for band_label, band_preds in bands.items():
            if band_preds:
                total_error = sum(
                    (p.predicted - float(p.actual)) ** 2
                    for p in band_preds
                )
                results[band_label] = total_error / len(band_preds)
            else:
                results[band_label] = 0.0

        logger.debug(
            "brier_by_band_computed",
            n_bands=n_bands,
            results=results,
        )

        return results

    def calibration_offset(self, band: str) -> float:
        """
        Suggest calibration offset for a probability band.

        If model predicts 0.70 but outcomes average 0.80, offset = +0.10

        Args:
            band: Band label (e.g., "0.6-0.7")

        Returns:
            Suggested offset (positive means model is under-predicting)
        """
        # Parse band
        try:
            parts = band.split("-")
            lower = float(parts[0])
            upper = float(parts[1])
        except (ValueError, IndexError):
            logger.warning("calibration_offset_invalid_band", band=band)
            return 0.0

        # Find predictions in band
        band_preds = [
            pred
            for pred in self.predictions
            if lower <= pred.predicted < upper
        ]

        if not band_preds:
            return 0.0

        # Calculate average predicted and actual
        avg_predicted = sum(p.predicted for p in band_preds) / len(band_preds)
        avg_actual = sum(float(p.actual) for p in band_preds) / len(band_preds)

        offset = avg_actual - avg_predicted

        logger.debug(
            "calibration_offset_computed",
            band=band,
            n_predictions=len(band_preds),
            avg_predicted=avg_predicted,
            avg_actual=avg_actual,
            offset=offset,
        )

        return offset

    def clear(self) -> None:
        """Clear all recorded predictions."""
        self.predictions.clear()
        logger.info("calibration_tracker_cleared")

    def get_stats(self) -> dict[str, float | int]:
        """
        Get summary statistics.

        Returns:
            Dictionary with count, brier_score, and average predicted/actual
        """
        if not self.predictions:
            return {
                "count": 0,
                "brier_score": 0.0,
                "avg_predicted": 0.0,
                "avg_actual": 0.0,
            }

        count = len(self.predictions)
        brier = self.brier_score()
        avg_predicted = sum(p.predicted for p in self.predictions) / count
        avg_actual = sum(float(p.actual) for p in self.predictions) / count

        return {
            "count": count,
            "brier_score": brier,
            "avg_predicted": avg_predicted,
            "avg_actual": avg_actual,
        }
