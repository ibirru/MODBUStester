import re
import tempfile
import unittest
from datetime import date
from pathlib import Path

from gui_app import ACTIVATION_CODE, EXPIRATION_DATE, TSSProbeApp, activation_status


class PdfExportTests(unittest.TestCase):
    def test_pdf_page_and_content_object_references_are_valid(self):
        rows = [
            ("Holding", 40000 + index, f"Description {index}", index)
            for index in range(60)
        ]
        app = type(
            "PdfExportApp",
            (),
            {
                "_details_rows": lambda self: rows,
                "_pdf_text": staticmethod(TSSProbeApp._pdf_text),
            },
        )()

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "details.pdf"
            TSSProbeApp._write_details_pdf(app, str(path))
            pdf = path.read_bytes()

        objects = {
            int(number): body
            for number, body in re.findall(
                rb"(?m)^(\d+) 0 obj\n(.*?)\nendobj$", pdf, re.DOTALL
            )
        }
        self.assertIn(b"/Type /Pages /Kids [4 0 R 6 0 R]", objects[3])
        self.assertIn(b"/Type /Page /Parent 3 0 R", objects[4])
        self.assertIn(b"/Contents 5 0 R", objects[4])
        self.assertIn(b"/Type /Page /Parent 3 0 R", objects[6])
        self.assertIn(b"/Contents 7 0 R", objects[6])


class ActivationTests(unittest.TestCase):
    def test_valid_code_is_accepted_on_expiration_date(self):
        self.assertIsNone(
            activation_status(ACTIVATION_CODE, EXPIRATION_DATE)
        )

    def test_invalid_code_is_rejected(self):
        self.assertEqual(
            activation_status("0000", EXPIRATION_DATE),
            "Invalid activation code.",
        )

    def test_software_is_rejected_after_expiration_date(self):
        self.assertEqual(
            activation_status(ACTIVATION_CODE, date(2027, 10, 3)),
            "This software expired on 2 October 2027.",
        )


if __name__ == "__main__":
    unittest.main()
