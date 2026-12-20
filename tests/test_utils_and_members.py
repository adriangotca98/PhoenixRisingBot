import os
import threading
import unittest
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, Mock, patch

os.environ.setdefault("PYTHON_TESTING", "1")

import utils
from members.logic import Member, processMultiple, sortFunction
import constants


class UtilityTests(unittest.TestCase):
    def test_compute_score_handles_numbers_and_empty_names(self):
        self.assertEqual(123, utils.computeScoreFromChannelName("crew-123"))
        self.assertEqual(0, utils.computeScoreFromChannelName("crew"))

    def test_score_separator_formats_small_and_large_scores(self):
        self.assertEqual("0", utils.getScoreWithSeparator(0))
        self.assertEqual("123", utils.getScoreWithSeparator(123))
        self.assertEqual("1’234", utils.getScoreWithSeparator(1234))
        with self.assertRaises(ValueError):
            utils.getScoreWithSeparator(-1)

    def test_get_db_field_handles_missing_entry_and_field(self):
        collection = Mock()
        collection.find_one.return_value = None
        self.assertIsNone(utils.getDbField(collection, "key", "field"))
        collection.find_one.return_value = {"key": "key"}
        self.assertIsNone(utils.getDbField(collection, "key", "field"))
        collection.find_one.return_value = {"field": 42}
        self.assertEqual(42, utils.getDbField(collection, "key", "field"))

    def test_get_push_crew_names_filters_keys(self):
        collection = Mock()
        collection.find.return_value = [{"key": "push-a"}, {"name": "no-key"}]
        self.assertEqual(["push-a"], utils.getPushCrewNames(collection))

    def test_get_region_key_handles_missing_regions(self):
        with patch.object(
            constants.configCollection,
            "find_one",
            return_value={"value": {"EU": ["ice"], "US": ["fire"]}},
        ):
            self.assertEqual("EU", utils.getRegionKey("ice"))
            self.assertEqual("US", utils.getRegionKey("fire"))
            self.assertEqual("", utils.getRegionKey("unknown"))
        with patch.object(
            constants.configCollection, "find_one", return_value=None
        ):
            self.assertEqual("", utils.getRegionKey("ice"))

    def test_get_role_returns_none_without_guild(self):
        ctx = SimpleNamespace(guild=None)
        self.assertIsNone(utils.getRole(cast(Any, ctx), 123))

    def test_get_role_delegates_to_guild(self):
        role = object()
        guild = Mock()
        guild.get_role.return_value = role
        ctx = SimpleNamespace(guild=guild)
        self.assertIs(role, utils.getRole(cast(Any, ctx), 123))

    def test_get_crew_configuration_delegates_to_repository(self):
        with patch.object(
            constants.configRepository, "crew_names", return_value=["fire", "ice"]
        ) as crew_names, patch.object(
            constants.configRepository, "crew_regions", return_value={"EU": ["ice"]}
        ) as crew_regions:
            self.assertEqual(["fire", "ice"], utils.getCrewNames(None))
            self.assertEqual({"EU": ["ice"]}, utils.getCrewRegion(None))
        crew_names.assert_called_once_with()
        crew_regions.assert_called_once_with()

    def test_get_region_key_handles_invalid_region_structure(self):
        with patch.object(
            constants.configCollection, "find_one", return_value={"value": []}
        ):
            self.assertEqual("", utils.getRegionKey("ice"))

    def test_get_current_season_calculates_two_week_seasons(self):
        with patch.object(
            constants.configRepository, "season_start_timestamp", return_value=0
        ), patch("utils.time.time", return_value=1209600):
            self.assertEqual(167, utils.getCurrentSeason(None))

    def test_update_select_marks_selected_option(self):
        class FakeSelect:
            def __init__(self):
                self.options = [
                    SimpleNamespace(label="ice", default=True),
                    SimpleNamespace(label="fire", default=False),
                ]
                self.values = ["fire"]

        select = FakeSelect()
        with patch.object(utils.discord.ui, "Select", FakeSelect):
            self.assertIs(select, utils.updateSelect(cast(Any, select)))
        self.assertEqual([False, True], [option.default for option in select.options])

    def test_reset_select_rebuilds_options_for_matching_selects(self):
        class FakeSelect:
            def __init__(self, custom_id):
                self.custom_id = custom_id
                self.options = []

        selected = FakeSelect("crew")
        untouched = FakeSelect("other")
        view = SimpleNamespace(children=[selected, untouched])
        with patch.object(utils.discord.ui, "Select", FakeSelect):
            utils.resetSelect(cast(Any, view), {"crew": ["ice", "fire"]})
        self.assertEqual(
            [("ice", False), ("fire", False)],
            [(option.label, option.default) for option in selected.options],
        )
        self.assertEqual([], untouched.options)


class UtilityAsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_init_bot_reads_leaderboard_data_off_event_loop(self):
        loop_thread = threading.get_ident()
        database_thread = []
        bot = SimpleNamespace(get_channel=Mock())

        def read_database():
            database_thread.append(threading.get_ident())
            return []

        with patch("utils._get_leaderboard_channel_ids", side_effect=read_database):
            await utils.init_bot(cast(Any, bot))

        self.assertEqual(1, len(database_thread))
        self.assertNotEqual(loop_thread, database_thread[0])

    async def test_init_bot_returns_when_no_crew_names_are_configured(self):
        bot = SimpleNamespace(get_channel=Mock())
        with patch("utils.getCrewNames", return_value=None), patch(
            "utils.getDbField"
        ) as get_field:
            await utils.init_bot(cast(Any, bot))
        get_field.assert_not_called()
        bot.get_channel.assert_not_called()

    async def test_init_bot_loads_scores_and_skips_non_text_channels(self):
        class FakeTextChannel:
            def __init__(self, name):
                self.name = name

        bot = SimpleNamespace(
            get_channel=Mock(
                side_effect=[
                    FakeTextChannel("ice-1,234"),
                    object(),
                    FakeTextChannel("fire-no-score"),
                ]
            )
        )
        scores = {}
        with patch("utils.getCrewNames", return_value=["ice", "invalid", "fire"]), patch(
            "utils.getDbField", side_effect=[10, 11, 12]
        ), patch.object(
            utils.discord, "TextChannel", FakeTextChannel
        ), patch.object(constants, "scores", scores):
            await utils.init_bot(cast(Any, bot))
        self.assertEqual({"ice": 1234, "fire": 0}, scores)

    async def test_get_message_creates_when_channel_is_not_text_channel(self):
        ctx = SimpleNamespace(bot=SimpleNamespace(get_channel=Mock(return_value=None)))
        crew_data = {"key": "ice", "members_channel_id": 20}
        message = object()
        with patch("utils.updateMessage", new=AsyncMock(return_value=message)) as update:
            result = await utils.getMessage(
                cast(Any, ctx), crew_data, "members_message_id", "members_channel_id", "initial"
            )
        self.assertIs(message, result)
        update.assert_awaited_once_with(
            ctx, crew_data, "members_message_id", "initial"
        )

    async def test_get_message_creates_when_message_key_is_missing(self):
        ctx = SimpleNamespace(bot=SimpleNamespace(get_channel=Mock()))
        crew_data = {"key": "ice", "members_channel_id": 20}
        message = object()
        with patch("utils.updateMessage", new=AsyncMock(return_value=message)) as update:
            result = await utils.getMessage(
                cast(Any, ctx), crew_data, "members_message_id", "members_channel_id", "initial"
            )
        self.assertIs(message, result)
        update.assert_awaited_once_with(
            ctx, crew_data, "members_message_id", "initial"
        )

    async def test_get_message_fetches_existing_message(self):
        class FakeTextChannel:
            fetch_message = AsyncMock()

        channel = FakeTextChannel()
        expected = object()
        channel.fetch_message.return_value = expected
        ctx = SimpleNamespace(bot=SimpleNamespace(get_channel=Mock(return_value=channel)))
        crew_data = {
            "key": "ice",
            "members_channel_id": 20,
            "members_message_id": 30,
        }
        with patch.object(utils.discord, "TextChannel", FakeTextChannel):
            result = await utils.getMessage(
                cast(Any, ctx), crew_data, "members_message_id", "members_channel_id", "initial"
            )
        self.assertIs(expected, result)
        channel.fetch_message.assert_awaited_once_with(30)

    async def test_get_message_recreates_message_when_fetch_returns_not_found(self):
        class FakeNotFound(Exception):
            pass

        class FakeTextChannel:
            fetch_message = AsyncMock(side_effect=FakeNotFound)

        channel = FakeTextChannel()
        ctx = SimpleNamespace(bot=SimpleNamespace(get_channel=Mock(return_value=channel)))
        crew_data = {
            "key": "ice",
            "members_channel_id": 20,
            "members_message_id": 30,
        }
        replacement = object()
        with patch.object(utils.discord, "TextChannel", FakeTextChannel), patch.object(
            utils.discord.errors, "NotFound", FakeNotFound
        ), patch("utils.updateMessage", new=AsyncMock(return_value=replacement)) as update:
            result = await utils.getMessage(
                cast(Any, ctx), crew_data, "members_message_id", "members_channel_id", "initial"
            )
        self.assertIs(replacement, result)
        update.assert_awaited_once_with(
            ctx, crew_data, "members_message_id", "initial"
        )

    async def test_update_message_sends_and_persists_message_id(self):
        class FakeTextChannel:
            def __init__(self):
                self.send = AsyncMock(return_value=SimpleNamespace(id=30))

        channel = FakeTextChannel()
        ctx = SimpleNamespace(bot=SimpleNamespace(get_channel=Mock(return_value=channel)))
        crew_data = {"key": "ice", "members_channel_id": 20}
        with patch.object(utils.discord, "TextChannel", FakeTextChannel), patch.object(
            constants.crewCollection, "update_one"
        ) as update:
            result = await utils.updateMessage(
                cast(Any, ctx), crew_data, "message_id", "initial"
            )
        self.assertEqual(30, result.id)
        channel.send.assert_awaited_once_with("initial")
        update.assert_called_once_with(
            {"key": "ice"}, {"$set": {"message_id": 30}}
        )

    async def test_update_message_returns_none_when_channel_is_not_text_channel(self):
        ctx = SimpleNamespace(bot=SimpleNamespace(get_channel=Mock(return_value=None)))
        with patch.object(utils.discord, "TextChannel", type):
            result = await utils.updateMessage(
                cast(Any, ctx),
                {"key": "ice", "members_channel_id": 20},
                "message_id",
                "initial",
            )
        self.assertIsNone(result)


class MemberLogicTests(unittest.TestCase):
    def test_sort_function_prioritizes_leader_then_admin(self):
        leader = Member(False, True, 1, "Zed", 1)
        admin = Member(True, False, 2, "Amy", 1)
        regular = Member(False, False, 3, "Bob", 1)
        self.assertEqual("0 Zed", sortFunction(leader))
        self.assertEqual("1 Amy", sortFunction(admin))
        self.assertEqual("2 Bob", sortFunction(regular))

    def test_process_multiple_requires_role_and_crew(self):
        user = Mock()
        with patch.object(constants.crewRepository, "find_by_key", return_value=None):
            self.assertIn("Database error", processMultiple(user, "ice", 2))
        crew = SimpleNamespace(member_role_id=10)
        with patch.object(
            constants.crewRepository, "find_by_key", return_value=crew
        ):
            user.get_role.return_value = None
            self.assertIn("does not have crew role", processMultiple(user, "ice", 2))

    def test_process_multiple_updates_repository(self):
        user = Mock(id=123)
        crew = SimpleNamespace(member_role_id=10)
        user.get_role.return_value = object()
        with patch.object(
            constants.crewRepository, "find_by_key", return_value=crew
        ), patch.object(constants.multipleAccountsRepository, "set_count") as set_count:
            self.assertIn("recorded", processMultiple(user, "ice", 3).lower())
            set_count.assert_called_once_with("ice", 123, 3)


if __name__ == "__main__":
    unittest.main()
