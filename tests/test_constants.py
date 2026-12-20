import os
import unittest
from unittest.mock import patch

os.environ.setdefault("PYTHON_TESTING", "1")

import constants


class ConstantsTests(unittest.TestCase):
    def test_get_db_field_handles_invalid_and_missing_documents(self):
        with patch.object(constants, "configCollection") as collection:
            collection.find_one.return_value = None
            self.assertIsNone(constants._get_db_field("IDs", "rising_server_id"))
            collection.find_one.return_value = ["not", "a", "document"]
            self.assertIsNone(constants._get_db_field("IDs", "rising_server_id"))
            collection.find_one.return_value = {"other": 1}
            self.assertIsNone(constants._get_db_field("IDs", "rising_server_id"))
            collection.find_one.return_value = {"rising_server_id": 123}
            self.assertEqual(
                123, constants._get_db_field("IDs", "rising_server_id")
            )

    def test_dynamic_command_messages_include_current_season(self):
        with patch("utils.getCurrentSeason", return_value=170):
            self.assertIn("season 170", constants.commandsMessages["current_season"]())
            self.assertIn("current season is 170", constants.commandsMessages["transfer"]())


if __name__ == "__main__":
    unittest.main()
