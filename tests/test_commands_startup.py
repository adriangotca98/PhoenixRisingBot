import os
import logging
import unittest
from unittest.mock import AsyncMock, patch

os.environ.setdefault("PYTHON_TESTING", "1")

import commands


class CommandStartupTests(unittest.IsolatedAsyncioTestCase):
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

    async def test_current_season_sends_fresh_message(self):
        ctx = AsyncMock()
        message = "# Current Season\nWe are currently in season 170"
        with patch("utils.getCurrentSeason", return_value=170):
            await commands.current_season.callback(ctx)
        ctx.send_response.assert_awaited_once_with(
            message, ephemeral=True, delete_after=60
        )
        self.assertIsInstance(commands.constants.commandsMessages["current_season"], str)

    async def test_transfer_sends_fresh_message(self):
        ctx = AsyncMock()
        message = (
            "# Player Transfer\n"
            "Complete the below fields to register an upcoming player transfer "
            "(please note that current season is 170):"
        )
        with patch("utils.getCurrentSeason", return_value=170), patch(
            "commands.TransferView", return_value="transfer view"
        ):
            await commands.transfer.callback(ctx)
        ctx.send_response.assert_awaited_once_with(
            message, view="transfer view", ephemeral=True, delete_after=600
        )


if __name__ == "__main__":
    unittest.main()
