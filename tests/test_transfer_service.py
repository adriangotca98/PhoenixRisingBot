import unittest

from models import Move
from transfer_service import (
    calculate_available_accounts,
    validate_destination,
    validate_history,
)


class TransferServiceTests(unittest.TestCase):
    def test_destination_rejects_new_to_out_of_family(self):
        result = validate_destination(
            "New to family", "Out of family", 1, 170, 170, False
        )
        self.assertIsNotNone(result)
        if result is None:
            self.fail("Expected validation result")
        self.assertFalse(result.success)

    def test_destination_rejects_past_season(self):
        result = validate_destination("ice", "fire", 1, 169, 170, False)
        self.assertIsNotNone(result)
        if result is None:
            self.fail("Expected validation result")
        self.assertIn("future", result.message)

    def test_destination_accepts_current_season(self):
        result = validate_destination("ice", "fire", 1, 170, 170, False)
        self.assertIsNone(result)

    def test_history_accepts_matching_destination(self):
        history = [
            Move(123, "New to family", "ice", 1, 168),
        ]
        self.assertIsNone(validate_history(history, "ice"))

    def test_history_rejects_wrong_destination(self):
        history = [
            Move(123, "New to family", "ice", 1, 168),
        ]
        result = validate_history(history, "fire")
        self.assertIsNotNone(result)
        if result is None:
            self.fail("Expected validation result")
        self.assertFalse(result.success)

    def test_available_accounts_subtract_existing_moves(self):
        moves = [
            Move(123, "ice", "fire", 2, 170),
            Move(123, "ice", "out", 1, 171),
        ]
        available = calculate_available_accounts(5, moves)
        self.assertEqual(2, available)


if __name__ == "__main__":
    unittest.main()
