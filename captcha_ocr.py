"""Conservative local OCR: request a fresh image when models disagree."""

import io
import re

import cv2
import numpy as np
from PIL import Image


_legacy = None


def legacy_engine():
    global _legacy
    if _legacy is None:
        from vendor import ddddocr

        _legacy = ddddocr.DdddOcr(show_ad=False, old=True)
    return _legacy


def recognize(image_bytes, primary, legacy=None):
    """Return an agreed five-character result, or None to refresh the CAPTCHA.

    Repeated reads of the same tensor are deterministic, so use two pretrained
    models and two image resamplings instead of repeating an identical call.
    Agreement is an uncertainty filter, not a calibrated correctness score.
    """
    if legacy is None:
        legacy = legacy_engine()
    # The school serves small raster captchas. Do not enable TIFF/ImageMath or
    # arbitrary document/image plugins for this narrow input path.
    with Image.open(io.BytesIO(image_bytes), formats=("PNG", "JPEG", "GIF", "BMP", "WEBP")) as source:
        image = source.convert("RGB")
    enlarged = image.resize((image.width * 4, image.height * 4), Image.Resampling.BICUBIC)
    views = []
    for variant in (image, enlarged):
        stream = io.BytesIO()
        variant.save(stream, format="PNG")
        views.append(stream.getvalue())

    primary_results = [primary.classification(view).strip() for view in views]
    if len(set(primary_results)) != 1 or not re.fullmatch(r"[A-Za-z0-9]{5}", primary_results[0]):
        return None
    candidate = primary_results[0]
    # Different models can make the same mistake on an interference line.
    # Allow one outlier among geometric/background variants; thresholding can
    # turn a zero into the letter O even when both models agree on the source.
    gray = np.asarray(image.convert("L"))
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    perturbations = [image.rotate(angle, Image.Resampling.BICUBIC, fillcolor="white") for angle in (-3, 3)]
    perturbations.append(Image.fromarray(binary).convert("RGB"))
    if image.width > 4 and image.height > 4:
        perturbations.append(image.crop((1, 1, image.width - 1, image.height - 1)))
    disagreements = 0
    for perturbed in perturbations:
        stream = io.BytesIO()
        perturbed.save(stream, format="PNG")
        result = primary.classification(stream.getvalue()).strip()
        if result != candidate:
            disagreements += 1
    if disagreements > 1:
        return None
    legacy_results = [legacy.classification(view).strip() for view in views]
    return candidate if all(result == candidate for result in legacy_results) else None
