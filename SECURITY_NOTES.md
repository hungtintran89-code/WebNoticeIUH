# Dependency audit exceptions

Default CI focuses on core functionality and real model loading. A manual dependency audit was also performed while setting up the project; this records the remaining advisory and its scope.

## GHSA-rr9w-vmjp-9cg9 — Pillow ImageMath

- Reviewed: 2026-12-30.
- Dependency: Pillow 13.0.0.
- Upstream reports no patched version at review time.
- Scope: integer division/modulo in Pillow's `ImageMath` on crafted signed integer images can crash the process.
- This application does not import or call `ImageMath`, including its vendored OCR code. The captcha entry point accepts only PNG, JPEG, GIF, BMP and WebP; TIFF is not enabled there. There is no public image-upload endpoint.
- `tools/check_repository.py` rejects introducing `ImageMath` in application/vendor Python source. A unit test verifies the captcha entry point rejects TIFF before model inference.
- A manual `pip-audit` run excluded **only** `GHSA-rr9w-vmjp-9cg9`; it otherwise reported no known vulnerabilities for the pinned runtime requirements. Reassess when an upstream fix is available or image-processing functionality changes.

Source: [GitHub reviewed advisory](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9).

No exception grants permission to upload `.env`, account credentials, bot tokens, cookies, databases or private test artifacts. Repository checks run before publication.
