"""Conditional The Muse API v2 adapter — explicitly blocked due to verified HTTP 403 anti-bot gate."""

from __future__ import annotations

import httpx

from app.core.config import Settings
from app.services.ats.http_client import ATSFetchError, SleepFn
from app.services.feeds.base import FeedFetchResult, FeedSearchQuery, JobFeedConnector

THE_MUSE_BLOCK_REASON = (
    "The Muse connector is blocked/disabled: live verification on 2026-12-02 of "
    "https://www.themuse.com/developers/api/v2/terms and https://www.themuse.com/api/public/jobs "
    "returned HTTP 403 Cloudflare anti-bot challenge ('Just a moment...'). JOB OS never scrapes "
    "or bypasses anti-bot protections."
)


class TheMuseConnector(JobFeedConnector):
    """Fail-closed placeholder respecting ToS & anti-bot policy when The Muse is inaccessible."""

    provider = "the_muse"

    def fetch_jobs(
        self,
        query: FeedSearchQuery,
        *,
        settings: Settings | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: SleepFn | None = None,
    ) -> FeedFetchResult:
        raise ATSFetchError(
            THE_MUSE_BLOCK_REASON,
            status_kind="access_denied",
            status_code=403,
            provider=self.provider,
        )
