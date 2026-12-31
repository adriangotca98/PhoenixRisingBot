import os
import logging
import unittest
from unittest.mock import patch

os.environ.setdefault("PYTHON_TESTING", "1")

import commands


class CommandStartupTests(unittest.TestCase):
    def test_discord_library_logging_is_disabled(self):
        self.assertTrue(logging.getLogger("discord.client").disabled)
        self.assertTrue(logging.getLogger("discord.gateway").disabled)

    def test_main_uses_pycord_run_lifecycle(self):
        with patch.object(commands.constants, "discord_bot_token", "test-token"), patch.object(
            commands.bot, "run"
        ) as bot_run:
            commands.main()
        bot_run.assert_called_once_with("test-token")

    def test_main_fails_clearly_without_bot_token(self):
        with patch.object(commands.constants, "discord_bot_token", None), patch.object(
            commands.bot, "run"
        ) as bot_run:
            with self.assertRaisesRegex(RuntimeError, "Discord bot token missing"):
                commands.main()
        bot_run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
