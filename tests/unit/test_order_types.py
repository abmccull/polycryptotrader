"""Unit tests for order type selection."""

from __future__ import annotations

from polybot.execution.order_types import OrderType, select_order_type


class TestSelectOrderType:
    def test_latency_edge_uses_fok(self) -> None:
        assert select_order_type("latency_edge", time_to_expiry_s=400) == OrderType.FOK

    def test_near_expiry_uses_gtd(self) -> None:
        assert select_order_type("threshold", time_to_expiry_s=90) == OrderType.GTD

    def test_default_is_gtc(self) -> None:
        assert select_order_type("threshold", time_to_expiry_s=400) == OrderType.GTC
        assert select_order_type("relative_value", time_to_expiry_s=200) == OrderType.GTC
        assert select_order_type("vol_regime", time_to_expiry_s=180) == OrderType.GTC
