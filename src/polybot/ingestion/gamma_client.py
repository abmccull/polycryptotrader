"""REST client for Polymarket Gamma API."""

import asyncio
from typing import Any

import httpx

from polybot.config import Settings
from polybot.utils.logging import get_logger

logger = get_logger(__name__)


class GammaClient:
    """Async HTTP client for Polymarket Gamma API."""

    DEFAULT_TIMEOUT = 30.0
    MAX_RETRIES = 3
    INITIAL_RETRY_DELAY = 1.0
    MAX_RETRY_DELAY = 10.0

    def __init__(self, settings: Settings):
        """
        Initialize Gamma API client.

        Args:
            settings: Application settings with gamma_host config
        """
        self.base_url = settings.polymarket.gamma_host.rstrip("/")
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(self.DEFAULT_TIMEOUT),
            limits=httpx.Limits(max_keepalive_connections=5, max_connections=10),
        )
        logger.info("gamma_client_initialized", base_url=self.base_url)

    async def _request_with_retry(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        json_data: dict[str, Any] | None = None,
    ) -> dict[str, Any] | list[Any]:
        """
        Make HTTP request with exponential backoff retry.

        Args:
            method: HTTP method (GET, POST, etc.)
            path: API endpoint path
            params: Query parameters
            json_data: JSON request body

        Returns:
            Response data as dict or list

        Raises:
            httpx.HTTPError: If all retries fail
        """
        url = f"{self.base_url}{path}"
        retry_delay = self.INITIAL_RETRY_DELAY

        for attempt in range(1, self.MAX_RETRIES + 1):
            try:
                response = await self._client.request(
                    method=method,
                    url=url,
                    params=params,
                    json=json_data,
                )

                # Handle rate limiting
                if response.status_code == 429:
                    retry_after = response.headers.get("Retry-After")
                    if retry_after:
                        wait_time = float(retry_after)
                    else:
                        wait_time = retry_delay

                    logger.warning(
                        "gamma_api_rate_limited",
                        attempt=attempt,
                        wait_seconds=wait_time,
                    )

                    if attempt < self.MAX_RETRIES:
                        await asyncio.sleep(wait_time)
                        retry_delay = min(retry_delay * 2, self.MAX_RETRY_DELAY)
                        continue

                # Raise for other HTTP errors
                response.raise_for_status()

                # Success
                logger.debug(
                    "gamma_api_request_success",
                    method=method,
                    path=path,
                    status=response.status_code,
                )
                payload: dict[str, Any] | list[Any] = response.json()
                return payload

            except httpx.HTTPStatusError as e:
                logger.error(
                    "gamma_api_http_error",
                    method=method,
                    path=path,
                    status=e.response.status_code,
                    error=str(e),
                )
                if attempt >= self.MAX_RETRIES or e.response.status_code < 500:
                    raise

            except httpx.RequestError as e:
                logger.error(
                    "gamma_api_request_error",
                    method=method,
                    path=path,
                    attempt=attempt,
                    error=str(e),
                )
                if attempt >= self.MAX_RETRIES:
                    raise

            # Wait before retry
            if attempt < self.MAX_RETRIES:
                logger.info(
                    "gamma_api_retrying",
                    attempt=attempt,
                    delay_seconds=retry_delay,
                )
                await asyncio.sleep(retry_delay)
                retry_delay = min(retry_delay * 2, self.MAX_RETRY_DELAY)

        raise httpx.RequestError("Max retries exceeded")

    async def get_markets(
        self,
        query: str = "",
        closed: bool = False,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """
        Get markets from Gamma API.

        Args:
            query: Search query string
            closed: Include closed markets
            limit: Maximum number of results

        Returns:
            List of market dictionaries
        """
        params = {
            "limit": limit,
            "closed": str(closed).lower(),
        }
        if query:
            params["query"] = query

        try:
            result = await self._request_with_retry("GET", "/markets", params=params)

            # Handle both list response and dict with data field
            if isinstance(result, list):
                markets = result
            elif isinstance(result, dict) and "data" in result:
                markets = result["data"]
            else:
                markets = []

            logger.info(
                "gamma_markets_fetched",
                count=len(markets),
                query=query,
                closed=closed,
            )
            return markets

        except Exception as e:
            logger.error("gamma_get_markets_failed", error=str(e), exc_info=True)
            return []

    async def get_market(self, condition_id: str) -> dict[str, Any] | None:
        """
        Get a specific market by condition ID.

        Args:
            condition_id: Market condition ID

        Returns:
            Market dictionary or None if not found
        """
        try:
            result = await self._request_with_retry(
                "GET",
                f"/markets/{condition_id}",
            )
            logger.info("gamma_market_fetched", condition_id=condition_id)
            if isinstance(result, dict):
                return result
            return None

        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                logger.warning("gamma_market_not_found", condition_id=condition_id)
                return None
            raise
        except Exception as e:
            logger.error(
                "gamma_get_market_failed",
                condition_id=condition_id,
                error=str(e),
                exc_info=True,
            )
            return None

    async def find_15min_crypto_markets(self, symbol: str = "BTC") -> list[dict[str, Any]]:
        """
        Find active 15-minute Above/Below crypto markets.

        Args:
            symbol: Crypto symbol to search for (BTC, ETH, etc.)

        Returns:
            List of matching active market dictionaries
        """
        # Search for markets with the symbol and "15" in the query
        query = f"{symbol} 15"

        try:
            all_markets = await self.get_markets(query=query, closed=False, limit=100)

            # Filter for 15-minute markets
            filtered_markets = []
            for market in all_markets:
                # Check if market question/description contains "15-minute" or "15 minute"
                question = market.get("question", "").lower()
                description = market.get("description", "").lower()

                if ("15" in question or "15" in description) and (
                    "minute" in question or "minute" in description
                ):
                    # Also check for Above/Below type markets
                    if "above" in question or "below" in question:
                        filtered_markets.append(market)

            logger.info(
                "gamma_15min_markets_found",
                symbol=symbol,
                count=len(filtered_markets),
                total_searched=len(all_markets),
            )
            return filtered_markets

        except Exception as e:
            logger.error(
                "gamma_find_15min_markets_failed",
                symbol=symbol,
                error=str(e),
                exc_info=True,
            )
            return []

    async def close(self) -> None:
        """Close the HTTP client."""
        await self._client.aclose()
        logger.info("gamma_client_closed")
