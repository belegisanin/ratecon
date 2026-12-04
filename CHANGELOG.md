# Changelog

## [1.0.0] - 2026-12-04

First stable release of ratecon.

- Publish the stable 1.0 response schema and versioned `/v1/extract` API.
- Provide text-first extraction with Gemini vision fallback.
- Return structured extraction warnings and RFC 9457 problem details for errors.
- Include a hardened Docker image and continuous integration checks.

### Fixed

- Malformed and unreadable PDFs return HTTP 400 instead of HTTP 500.
- Preserve stated three-letter currency codes rather than relabeling them as USD.
- Prevent console logs from exposing exception text and tracebacks.
- Keep request IDs on unexpected-error logs for correlation.
