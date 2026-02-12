"""Polymarket dynamic fee curve and expected value calculator."""

from __future__ import annotations

from polybot.utils.logging import get_logger

logger = get_logger(__name__)


class FeeCalculator:
    """
    Calculates fees and expected values for Polymarket binary markets.

    Polymarket uses a dynamic taker fee: fee = p * (1 - p) * fee_rate
    Maker rebates are flat: rebate = size * maker_rebate_rate
    """

    def __init__(self, fee_rate: float, maker_rebate_rate: float):
        """
        Initialize fee calculator.

        Args:
            fee_rate: Base taker fee rate (e.g., 0.0625 for 6.25%)
            maker_rebate_rate: Maker rebate rate (e.g., 0.001 for 0.1%)
        """
        self.fee_rate = fee_rate
        self.maker_rebate_rate = maker_rebate_rate

        logger.info(
            "fee_calculator_initialized",
            fee_rate=fee_rate,
            maker_rebate_rate=maker_rebate_rate,
        )

    def taker_fee(self, p: float) -> float:
        """
        Calculate taker fee for a market at price p.

        Fee is highest at p=0.50 (maximum uncertainty) and lowest near 0 or 1.

        Args:
            p: Market price in [0, 1]

        Returns:
            Fee amount as fraction of $1 payout
        """
        fee = p * (1 - p) * self.fee_rate
        return fee

    def maker_rebate(self, size: float) -> float:
        """
        Calculate maker rebate for an order of given size.

        Args:
            size: Order size in USDC

        Returns:
            Rebate amount in USDC
        """
        rebate = size * self.maker_rebate_rate
        return rebate

    def breakeven_edge(self, p: float) -> float:
        """
        Minimum edge needed to overcome fees and break even.

        For a binary market with $1 payout, the edge must exceed the taker fee.

        Args:
            p: Market price

        Returns:
            Minimum edge (true_prob - market_price) needed to break even
        """
        fee = self.taker_fee(p)
        # Since payout is $1, breakeven edge equals the fee
        return fee

    def effective_cost(self, p: float, half_spread: float) -> float:
        """
        Total cost of entering a position: fee + half spread.

        Args:
            p: Market price
            half_spread: Half of the bid-ask spread

        Returns:
            Total cost as fraction of $1
        """
        fee = self.taker_fee(p)
        cost = fee + half_spread
        return cost

    def net_ev(self, pi_true: float, market_price: float) -> float:
        """
        Expected value after fees for buying at market_price when true prob is pi_true.

        EV = (true_prob * payout) - cost - fee
           = pi_true * $1 - market_price - fee(market_price)
           = pi_true - market_price - fee(market_price)

        Args:
            pi_true: True probability estimate
            market_price: Market price in [0, 1]

        Returns:
            Net expected value per share
        """
        fee = self.taker_fee(market_price)
        ev = pi_true - market_price - fee

        logger.debug(
            "net_ev_computed",
            pi_true=pi_true,
            market_price=market_price,
            fee=fee,
            net_ev=ev,
        )

        return ev
