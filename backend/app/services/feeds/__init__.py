"""Public job feed provider registry."""

from __future__ import annotations

from app.core.exceptions import BadRequestError
from app.services.feeds.adzuna import AdzunaIndiaConnector
from app.services.feeds.base import FeedFetchResult, FeedProvider, FeedSearchQuery, JobFeedConnector
from app.services.feeds.himalayas import HimalayasConnector
from app.services.feeds.jobicy import JobicyConnector
from app.services.feeds.remotive import RemotiveConnector
from app.services.feeds.the_muse import THE_MUSE_BLOCK_REASON, TheMuseConnector

_FEED_CONNECTORS: dict[FeedProvider, JobFeedConnector] = {
    "remotive": RemotiveConnector(),
    "himalayas": HimalayasConnector(),
    "jobicy": JobicyConnector(),
    "the_muse": TheMuseConnector(),
    "adzuna_in": AdzunaIndiaConnector(),
}


def get_feed_connector(provider: FeedProvider) -> JobFeedConnector:
    connector = _FEED_CONNECTORS.get(provider)
    if connector is None:
        raise BadRequestError(f"Unsupported feed provider: {provider!r}")
    return connector


__all__ = [
    "FeedFetchResult",
    "FeedProvider",
    "FeedSearchQuery",
    "JobFeedConnector",
    "THE_MUSE_BLOCK_REASON",
    "get_feed_connector",
]
