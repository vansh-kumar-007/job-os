"""Public ATS connector registry and factory."""

from __future__ import annotations

from app.core.exceptions import BadRequestError
from app.services.ats.ashby import AshbyConnector
from app.services.ats.base import (
    ATSBoardFetchResult,
    ATSProvider,
    ATSProviderConnector,
    ATSRegion,
    ExtractedBoardIdentifier,
    NormalizedATSPosting,
    extract_board_identifier,
    html_to_clean_text,
)
from app.services.ats.greenhouse import GreenhouseConnector
from app.services.ats.http_client import ATSFetchError, SleepFn
from app.services.ats.lever import LeverConnector

_CONNECTORS: dict[ATSProvider, ATSProviderConnector] = {
    "greenhouse": GreenhouseConnector(),
    "lever": LeverConnector(),
    "ashby": AshbyConnector(),
}


def get_connector(provider: ATSProvider) -> ATSProviderConnector:
    connector = _CONNECTORS.get(provider)
    if connector is None:
        raise BadRequestError(f"Unsupported ATS provider: {provider!r}")
    return connector


def list_supported_providers() -> list[ATSProvider]:
    return ["greenhouse", "lever", "ashby"]


__all__ = [
    "ATSBoardFetchResult",
    "ATSFetchError",
    "ATSProvider",
    "ATSProviderConnector",
    "ATSRegion",
    "ExtractedBoardIdentifier",
    "NormalizedATSPosting",
    "SleepFn",
    "extract_board_identifier",
    "get_connector",
    "html_to_clean_text",
    "list_supported_providers",
]
