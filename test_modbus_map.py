import unittest

from modbus_map import (
    HOLDING_REGISTER_DESCRIPTIONS,
    INPUT_REGISTER_DESCRIPTIONS,
    decode_ascii,
    expand_year,
    format_calibration_status,
    format_modbus_version,
    holding_address,
    input_address,
    scaled_value,
)


class RegisterMapTests(unittest.TestCase):
    def test_register_labels_convert_to_zero_based_addresses(self):
        self.assertEqual(input_address(30001), 0)
        self.assertEqual(input_address(30101), 100)
        self.assertEqual(holding_address(40001), 0)
        self.assertEqual(holding_address(40025), 24)

    def test_rejects_register_from_wrong_table(self):
        with self.assertRaises(ValueError):
            input_address(40001)
        with self.assertRaises(ValueError):
            holding_address(30001)

    def test_scaled_value_uses_decimal_point_exponent(self):
        self.assertEqual(scaled_value(1234, 2), 12.34)

    def test_two_digit_year_expands_to_2000s(self):
        self.assertEqual(expand_year(0), 2000)
        self.assertEqual(expand_year(26), 2026)
        self.assertEqual(expand_year(99), 2099)
        self.assertEqual(expand_year(2026), 2026)

    def test_register_details_cover_the_polled_blocks(self):
        self.assertEqual(
            set(INPUT_REGISTER_DESCRIPTIONS),
            set(range(30001, 30039)) | set(range(30101, 30149)),
        )
        self.assertEqual(
            set(HOLDING_REGISTER_DESCRIPTIONS), set(range(40001, 40026))
        )

    def test_ascii_decoding_trims_padding(self):
        self.assertEqual(decode_ascii([84, 83, 83, 0, 0]), "TSS")

    def test_status_and_version_fallbacks(self):
        self.assertEqual(format_calibration_status(12), "Gas 1 zero calibration complete")
        self.assertEqual(format_calibration_status(99), "Unknown calibration status (99)")
        self.assertEqual(format_modbus_version(220), "2.2.0")


if __name__ == "__main__":
    unittest.main()
