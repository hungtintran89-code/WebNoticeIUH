import io
import unittest
from unittest.mock import Mock

from PIL import Image, UnidentifiedImageError

from captcha_ocr import recognize


class CaptchaConsensusTests(unittest.TestCase):
    def test_tiff_is_rejected_before_model_inference(self):
        stream = io.BytesIO()
        Image.new("RGB", (100, 40), "white").save(stream, "TIFF")
        primary, legacy = Mock(), Mock()
        with self.assertRaises(UnidentifiedImageError):
            recognize(stream.getvalue(), primary, legacy)
        primary.classification.assert_not_called()
        legacy.classification.assert_not_called()

    @staticmethod
    def image_bytes():
        stream = io.BytesIO()
        Image.new("RGB", (100, 40), "white").save(stream, "PNG")
        return stream.getvalue()

    def test_preserves_repeated_characters_when_models_agree(self):
        primary = Mock()
        primary.classification.side_effect = [" 33cdc "] + ["33cdc"] * 5
        legacy = Mock()
        legacy.classification.return_value = "33cdc"
        self.assertEqual(recognize(self.image_bytes(), primary, legacy), "33cdc")

    def test_rejects_the_observed_bad_prediction_when_legacy_cannot_confirm(self):
        primary = Mock()
        primary.classification.return_value = "6ddee"
        legacy = Mock()
        legacy.classification.return_value = "6dde"
        self.assertIsNone(recognize(self.image_bytes(), primary, legacy))

    def test_rejects_conflicting_primary_readings(self):
        primary = Mock()
        primary.classification.side_effect = ["abc12", "abc13"]
        legacy = Mock()
        self.assertIsNone(recognize(self.image_bytes(), primary, legacy))
        legacy.classification.assert_not_called()

    def test_rejects_correlated_model_error_when_rotation_changes_a_character(self):
        primary = Mock()
        primary.classification.side_effect = ["rc369", "rc369", "fc369"]
        legacy = Mock()
        legacy.classification.return_value = "rc369"
        self.assertIsNone(recognize(self.image_bytes(), primary, legacy))
        legacy.classification.assert_not_called()

    def test_rejects_correlated_model_error_when_thresholding_changes_a_character(self):
        primary = Mock()
        primary.classification.side_effect = ["83d82"] * 4 + ["o3d82"]
        legacy = Mock()
        legacy.classification.return_value = "83d82"
        self.assertIsNone(recognize(self.image_bytes(), primary, legacy))
        legacy.classification.assert_not_called()

    def test_rejects_border_sensitive_ambiguous_character(self):
        primary = Mock()
        primary.classification.side_effect = ["46a9a"] * 5 + ["46a90"]
        legacy = Mock()
        legacy.classification.return_value = "46a9a"
        self.assertIsNone(recognize(self.image_bytes(), primary, legacy))
        legacy.classification.assert_not_called()

    def test_rejects_invalid_length_and_non_alphanumeric_results(self):
        for result in ("abcd", "abc123", "ab!12"):
            with self.subTest(result=result):
                primary = Mock()
                primary.classification.return_value = result
                legacy = Mock()
                self.assertIsNone(recognize(self.image_bytes(), primary, legacy))
                legacy.classification.assert_not_called()
