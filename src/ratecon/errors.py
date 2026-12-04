"""Domain errors.

Every error documents the HTTP status the API maps it to.
"""


class RateconError(Exception):
    """Base class for all domain errors (HTTP 500)."""


class NotAPdf(RateconError):
    """The upload is empty, lacks the ``%PDF-`` magic bytes, or cannot be parsed.

    Maps to HTTP 400.
    """


class PdfTooLarge(RateconError):
    """The upload exceeds the configured size cap (HTTP 413)."""


class TooManyPages(RateconError):
    """The document has more pages than the configured cap (HTTP 422)."""


class EncryptedPdf(RateconError):
    """The document is encrypted or its text is not extractable (HTTP 422)."""


class ProviderError(RateconError):
    """The extraction provider failed or returned unusable output (HTTP 502)."""


class ProviderRateLimited(RateconError):
    """The extraction provider rate-limited the request (HTTP 429)."""
