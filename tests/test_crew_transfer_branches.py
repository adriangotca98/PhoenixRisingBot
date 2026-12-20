import os
import unittest
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, Mock, patch

os.environ.setdefault("PYTHON_TESTING", "1")

import constants
from crew import logic as crew_logic
from models import Move
from transfers import logic as transfer_logic


class FakeRole:
    def __init__(self, role_id=1, permissions=None, position=1):
        self.id = role_id
        self.permissions = permissions or object()
        self.position = position
        self.edit = AsyncMock(return_value=self)
        self.delete = AsyncMock()
        self.members = []


class FakeTextChannel:
    def __init__(self, channel_id=1, name="channel", position=5):
        self.id = channel_id
        self.name = name
        self.position = position
        self.overwrites = {}
        self.channels = []
        self.delete = AsyncMock()
        self.edit = AsyncMock()
        self.send = AsyncMock(return_value=SimpleNamespace(id=99))
        self.fetch_message = AsyncMock()
        self.move = AsyncMock()


class FakeCategory:
    def __init__(self, channel_id=1, channels=None, overwrites=None, position=5):
        self.id = channel_id
        self.channels = channels or []
        self.overwrites = overwrites or {}
        self.position = position
        self.delete = AsyncMock()


class CollectionSpy:
    def __init__(self, *, find_one=None, find_values=None):
        self.find_one_value = find_one
        self.find_values = find_values or []
        self.calls = []

    def find_one(self, *args, **kwargs):
        self.calls.append(("find_one", args, kwargs))
        return self.find_one_value

    def find(self, *args, **kwargs):
        self.calls.append(("find", args, kwargs))
        return list(self.find_values)

    def insert_one(self, *args, **kwargs):
        self.calls.append(("insert_one", args, kwargs))

    def update_one(self, *args, **kwargs):
        self.calls.append(("update_one", args, kwargs))

    def update_many(self, *args, **kwargs):
        self.calls.append(("update_many", args, kwargs))

    def delete_one(self, *args, **kwargs):
        self.calls.append(("delete_one", args, kwargs))

    def delete_many(self, *args, **kwargs):
        self.calls.append(("delete_many", args, kwargs))


class CrewLogicTests(unittest.IsolatedAsyncioTestCase):
    def test_add_crew_constructor_rejects_spaces_and_duplicates(self):
        ctx = SimpleNamespace(guild=object())
        with patch.object(constants.crewCollection, "find_one", return_value=None):
            with self.assertRaisesRegex(ValueError, "cannot contain spaces"):
                crew_logic.AddCrewLogic(ctx, "EU", "ice crew", "Ice")

        with patch.object(
            constants.crewCollection, "find_one", return_value={"key": "ice"}
        ):
            with self.assertRaisesRegex(ValueError, "already exists"):
                crew_logic.AddCrewLogic(ctx, "EU", "ice", "Ice")

    def test_add_crew_constructor_requires_guild(self):
        with patch.object(constants.crewCollection, "find_one", return_value=None):
            with self.assertRaisesRegex(ValueError, "getting the guild"):
                crew_logic.AddCrewLogic(
                    SimpleNamespace(guild=None), "EU", "ice", "Ice"
                )

    def test_add_crew_permissions_require_existing_roles(self):
        ctx = SimpleNamespace(guild=object())
        add_logic = crew_logic.AddCrewLogic.__new__(crew_logic.AddCrewLogic)
        add_logic.ctx = ctx
        with patch.object(
            constants.crewCollection,
            "find_one",
            return_value={"member": 1, "admin": 2, "leader": 3},
        ), patch("crew.logic.utils.getRole", side_effect=[None, FakeRole(), FakeRole()]):
            with self.assertRaisesRegex(ValueError, "Roles not found"):
                add_logic._AddCrewLogic__getPermissionsAndPositions()

    def test_add_crew_permissions_derive_roles_and_positions(self):
        ctx = SimpleNamespace(guild=object())
        add_logic = crew_logic.AddCrewLogic.__new__(crew_logic.AddCrewLogic)
        add_logic.ctx = ctx
        roles = [FakeRole(1, "member", 4), FakeRole(2, "admin", 5), FakeRole(3, "leader", 6)]
        with patch.object(
            constants.crewCollection,
            "find_one",
            return_value={"member": 1, "admin": 2, "leader": 3},
        ), patch("crew.logic.utils.getRole", side_effect=roles):
            result = add_logic._AddCrewLogic__getPermissionsAndPositions()
        self.assertEqual("member", result["permissions"]["member"])
        self.assertEqual(5, result["positions"]["member"])
        self.assertEqual(7, result["positions"]["leader"])

    def test_add_crew_permissions_reject_missing_crew_document(self):
        add_logic = crew_logic.AddCrewLogic.__new__(crew_logic.AddCrewLogic)
        add_logic.ctx = SimpleNamespace(guild=object())
        with patch.object(constants.crewCollection, "find_one", return_value=None):
            with self.assertRaisesRegex(ValueError, "Crew data not found"):
                add_logic._AddCrewLogic__getPermissionsAndPositions()

    def test_overwrites_copy_dragon_permissions_for_new_role(self):
        dragon_role = FakeRole(1)
        member_role = FakeRole(2)
        category = FakeCategory(
            channels=[
                FakeTextChannel(name="dragon-chat", position=1)
            ],
            overwrites={dragon_role: "category permissions"},
        )
        category.channels[0].overwrites = {dragon_role: "channel permissions"}
        add_logic = crew_logic.AddCrewLogic.__new__(crew_logic.AddCrewLogic)
        add_logic.ctx = SimpleNamespace(guild=object())
        add_logic.guild = SimpleNamespace(get_channel=Mock(return_value=category))
        add_logic.memberRole = member_role

        with patch.object(
            crew_logic.discord, "CategoryChannel", FakeCategory
        ), patch.object(
            constants.crewCollection,
            "find_one",
            return_value={"category_id": 10, "member": 1},
        ), patch(
            "crew.logic.utils.getRole", return_value=dragon_role
        ):
            category_permissions = add_logic._AddCrewLogic__getOverwritesFromDragon()
            channel_permissions = add_logic._AddCrewLogic__getOverwritesFromDragon(
                "CHANNEL"
            )

        self.assertEqual("category permissions", category_permissions[member_role])
        self.assertEqual("channel permissions", channel_permissions[member_role])
        self.assertNotIn(dragon_role, category_permissions)

    def test_overwrites_fall_back_when_dragon_structure_is_missing(self):
        add_logic = crew_logic.AddCrewLogic.__new__(crew_logic.AddCrewLogic)
        add_logic.ctx = SimpleNamespace(guild=object())
        add_logic.guild = SimpleNamespace(get_channel=Mock(return_value=None))
        add_logic.memberRole = FakeRole()
        with patch.object(
            constants.crewCollection, "find_one", return_value={}
        ), patch("crew.logic.utils.getRole", return_value=None):
            self.assertEqual(
                {}, add_logic._AddCrewLogic__getOverwritesFromDragon()
            )

    async def test_add_crew_persists_created_entities_and_config(self):
        add_logic = crew_logic.AddCrewLogic.__new__(crew_logic.AddCrewLogic)
        add_logic.ctx = object()
        add_logic.shortname = "ice"
        add_logic.longname = "Ice Crew"
        add_logic.region = "EU"
        add_logic.adminRole = FakeRole(11)
        add_logic.memberRole = FakeRole(12)
        add_logic.leaderRole = FakeRole(13)
        add_logic.leaderboardChannel = FakeTextChannel(14)
        add_logic.membersChannel = FakeTextChannel(15)
        add_logic.adminChannel = FakeTextChannel(16)
        add_logic.categoryChannel = FakeCategory(17)
        add_logic._AddCrewLogic__addRoles = AsyncMock()
        add_logic._AddCrewLogic__addCategory = AsyncMock()
        add_logic._AddCrewLogic__addChannels = AsyncMock()

        crew_collection = CollectionSpy()
        config_collection = CollectionSpy()
        vacancies_collection = CollectionSpy()
        with patch.object(constants, "crewCollection", crew_collection), patch.object(
            constants, "configCollection", config_collection
        ), patch.object(
            constants, "vacanciesCollection", vacancies_collection
        ), patch(
            "crew.logic.transfers_logic.updateVacancies", new=AsyncMock()
        ) as update_vacancies:
            result = await add_logic.doWork()

        saved = next(call for call in crew_collection.calls if call[0] == "insert_one")
        self.assertEqual("ice", saved[1][0]["key"])
        self.assertEqual(17, saved[1][0]["category_id"])
        self.assertIn("successfully created", result)
        self.assertEqual(2, sum(call[0] == "update_one" for call in config_collection.calls))
        update_vacancies.assert_awaited_once_with(add_logic.ctx, "ice")

    async def test_add_crew_requires_all_entities_before_persisting(self):
        add_logic = crew_logic.AddCrewLogic.__new__(crew_logic.AddCrewLogic)
        add_logic.ctx = object()
        add_logic.shortname = "ice"
        add_logic.longname = "Ice"
        add_logic.adminRole = None
        add_logic.memberRole = FakeRole()
        add_logic.leaderRole = FakeRole()
        add_logic.leaderboardChannel = FakeTextChannel()
        add_logic.membersChannel = FakeTextChannel()
        add_logic.adminChannel = FakeTextChannel()
        add_logic.categoryChannel = FakeCategory()
        add_logic._AddCrewLogic__addRoles = AsyncMock()
        add_logic._AddCrewLogic__addCategory = AsyncMock()
        add_logic._AddCrewLogic__addChannels = AsyncMock()
        with self.assertRaisesRegex(RuntimeError, "not created completely"):
            await add_logic.doWork()

    async def test_create_and_move_role_applies_permissions_and_position(self):
        role = FakeRole(1)
        guild = SimpleNamespace(create_role=AsyncMock(return_value=role))
        add_logic = crew_logic.AddCrewLogic.__new__(crew_logic.AddCrewLogic)
        add_logic.guild = guild
        result = await add_logic._AddCrewLogic__createAndMoveRole(
            {"name": "Ice", "permissions": "permissions", "position": 5}
        )
        guild.create_role.assert_awaited_once_with(
            name="Ice",
            permissions="permissions",
            mentionable=True,
            hoist=True,
        )
        role.edit.assert_awaited_once_with(position=5)
        self.assertIs(role, result)

    async def test_add_roles_creates_all_three_roles_with_existing_permissions(self):
        created_roles = [FakeRole(1), FakeRole(2), FakeRole(3)]
        add_logic = crew_logic.AddCrewLogic.__new__(crew_logic.AddCrewLogic)
        add_logic.guild = object()
        add_logic.shortname = "ice"
        add_logic.longname = "ice crew"
        add_logic._AddCrewLogic__getPermissionsAndPositions = Mock(
            return_value={
                "permissions": {
                    "member": "member-permissions",
                    "admin": "admin-permissions",
                    "leader": "leader-permissions",
                },
                "positions": {"member": 2, "admin": 3, "leader": 4},
            }
        )
        add_logic._AddCrewLogic__createAndMoveRole = AsyncMock(
            side_effect=created_roles
        )

        await add_logic._AddCrewLogic__addRoles()

        calls = add_logic._AddCrewLogic__createAndMoveRole.await_args_list
        self.assertEqual(
            [
                {"name": "Ice crew", "permissions": "member-permissions", "position": 2},
                {"name": "Ice Admin", "permissions": "admin-permissions", "position": 3},
                {"name": "Ice Leader", "permissions": "leader-permissions", "position": 4},
            ],
            [call.args[0] for call in calls],
        )
        self.assertEqual(created_roles, [
            add_logic.memberRole,
            add_logic.adminRole,
            add_logic.leaderRole,
        ])

    async def test_add_category_uses_region_prefix_and_inserts_above_existing(self):
        existing_category = FakeCategory(1, position=8)
        new_category = FakeCategory(2)
        guild = SimpleNamespace(
            get_channel=Mock(return_value=existing_category),
            create_category_channel=AsyncMock(return_value=new_category),
        )
        add_logic = crew_logic.AddCrewLogic.__new__(crew_logic.AddCrewLogic)
        add_logic.guild = guild
        add_logic.region = "EU"
        add_logic.shortname = "ice"
        add_logic.memberRole = FakeRole(3)
        add_logic.ctx = SimpleNamespace(guild=guild)

        with patch.object(constants, "categoryCommon", "Crew "), patch(
            "crew.logic.utils.getDbField",
            return_value={"category": {"EU": "EU-"}},
        ), patch.object(
            add_logic,
            "_AddCrewLogic__getBelowCrewData",
            return_value={"category_id": 1},
        ), patch.object(
            add_logic, "_AddCrewLogic__getOverwritesFromDragon", return_value={}
        ):
            await add_logic._AddCrewLogic__addCategory()

        guild.create_category_channel.assert_awaited_once_with(
            "EU-Crew I C E",
            position=7,
            overwrites={},
        )
        self.assertIs(new_category, add_logic.categoryChannel)

    async def test_add_category_errors_without_existing_category(self):
        guild = SimpleNamespace(
            get_channel=Mock(return_value=None),
            create_category_channel=AsyncMock(),
        )
        add_logic = crew_logic.AddCrewLogic.__new__(crew_logic.AddCrewLogic)
        add_logic.guild = guild
        add_logic.region = "EU"
        add_logic.shortname = "ice"
        add_logic.ctx = SimpleNamespace(guild=guild)
        with patch(
            "crew.logic.utils.getDbField",
            return_value={"category": {"EU": ""}},
        ), patch.object(
            add_logic,
            "_AddCrewLogic__getBelowCrewData",
            return_value={"category_id": 1},
        ), patch.object(
            add_logic, "_AddCrewLogic__getOverwritesFromDragon", return_value={}
        ):
            with self.assertRaisesRegex(RuntimeError, "below category"):
                await add_logic._AddCrewLogic__addCategory()

    async def test_add_category_errors_when_creation_returns_none(self):
        existing_category = FakeCategory(1, position=8)
        guild = SimpleNamespace(
            get_channel=Mock(return_value=existing_category),
            create_category_channel=AsyncMock(return_value=None),
        )
        add_logic = crew_logic.AddCrewLogic.__new__(crew_logic.AddCrewLogic)
        add_logic.guild = guild
        add_logic.region = "EU"
        add_logic.shortname = "ice"
        add_logic.memberRole = FakeRole(3)
        add_logic.ctx = SimpleNamespace(guild=guild)
        with patch(
            "crew.logic.utils.getDbField", return_value={"category": {"EU": ""}}
        ), patch.object(
            add_logic, "_AddCrewLogic__getBelowCrewData", return_value={"category_id": 1}
        ), patch.object(
            add_logic, "_AddCrewLogic__getOverwritesFromDragon", return_value={}
        ):
            with self.assertRaisesRegex(RuntimeError, "creating the category"):
                await add_logic._AddCrewLogic__addCategory()

    async def test_add_channels_creates_regular_and_leadership_channels(self):
        leadership_category = FakeCategory(100)
        leaderboard_category = FakeCategory(200)
        below_admin_channel = FakeTextChannel(300, position=9)
        created_channels = [FakeTextChannel(index, f"created-{index}") for index in range(7)]
        guild = SimpleNamespace(
            get_channel=Mock(
                side_effect=[leadership_category, leaderboard_category, below_admin_channel]
            ),
            create_text_channel=AsyncMock(side_effect=created_channels),
        )
        add_logic = crew_logic.AddCrewLogic.__new__(crew_logic.AddCrewLogic)
        add_logic.guild = guild
        add_logic.region = "EU"
        add_logic.shortname = "ice"
        add_logic.categoryChannel = FakeCategory(400)

        def db_field(_collection, key, subkey):
            if key == "crew_region":
                return {
                    "channel": {"EU": "EU-"},
                    "leaderboard": {"EU": "EU"},
                }
            if subkey == "leadership_category_id":
                return 100
            if subkey == "leaderboards_category_id":
                return 200
            return None

        with patch.object(crew_logic.discord, "CategoryChannel", FakeCategory), patch.object(
            crew_logic.discord, "TextChannel", FakeTextChannel
        ), patch(
            "crew.logic.utils.getDbField", side_effect=db_field
        ), patch.object(
            add_logic,
            "_AddCrewLogic__getBelowCrewData",
            return_value={"admin_channel_id": 300},
        ), patch.object(
            add_logic, "_AddCrewLogic__getOverwritesFromDragon", return_value={}
        ):
            await add_logic._AddCrewLogic__addChannels()

        self.assertEqual(7, guild.create_text_channel.await_count)
        calls = guild.create_text_channel.await_args_list
        self.assertEqual("EU-ice┃leadership", calls[5].args[0])
        self.assertEqual("EU-ice-0", calls[6].args[0])
        self.assertIs(created_channels[1], add_logic.membersChannel)
        self.assertIs(created_channels[5], add_logic.adminChannel)
        self.assertIs(created_channels[6], add_logic.leaderboardChannel)

    async def test_remove_crew_delete_entity_deletes_category_children(self):
        child = FakeTextChannel(2)
        category = FakeCategory(1, channels=[child])
        remove_logic = crew_logic.RemoveCrewLogic.__new__(crew_logic.RemoveCrewLogic)
        remove_logic.crewData = {"category_id": 1}
        with patch.object(crew_logic.discord, "CategoryChannel", FakeCategory):
            await remove_logic._RemoveCrewLogic__deleteEntity(
                "category_id", lambda _entity_id: category
            )
        child.delete.assert_awaited_once()
        category.delete.assert_awaited_once()

    async def test_remove_crew_delete_entity_skips_missing_or_invalid_entity(self):
        remove_logic = crew_logic.RemoveCrewLogic.__new__(crew_logic.RemoveCrewLogic)
        remove_logic.crewData = {"category_id": "bad"}
        getter = Mock()
        await remove_logic._RemoveCrewLogic__deleteEntity("category_id", getter)
        getter.assert_not_called()
        remove_logic.crewData = {"category_id": 1}
        await remove_logic._RemoveCrewLogic__deleteEntity(
            "category_id", lambda _entity_id: None
        )

    async def test_remove_crew_delete_entity_deletes_non_category_entity(self):
        role = FakeRole(3)
        remove_logic = crew_logic.RemoveCrewLogic.__new__(crew_logic.RemoveCrewLogic)
        remove_logic.crewData = {"member": 3}
        with patch.object(crew_logic.discord, "CategoryChannel", FakeCategory):
            await remove_logic._RemoveCrewLogic__deleteEntity(
                "member", lambda _entity_id: role
            )
        role.delete.assert_awaited_once()

    async def test_remove_crew_workflow_removes_database_entries_and_moves(self):
        remove_logic = crew_logic.RemoveCrewLogic.__new__(crew_logic.RemoveCrewLogic)
        remove_logic.ctx = object()
        remove_logic.shortname = "ice"
        remove_logic._RemoveCrewLogic__deleteChannelsAndCategoryAndRoles = AsyncMock()
        remove_logic._RemoveCrewLogic__deleteMoves = AsyncMock()
        vacancies = CollectionSpy()
        multiple = CollectionSpy()
        config = CollectionSpy()
        crew = CollectionSpy()
        with patch.object(constants, "vacanciesCollection", vacancies), patch.object(
            constants, "multipleAccountsCollection", multiple
        ), patch.object(constants, "configCollection", config), patch.object(
            constants, "crewCollection", crew
        ):
            result = await remove_logic.doWork()

        self.assertIn("Crew ice was deleted", result)
        remove_logic._RemoveCrewLogic__deleteChannelsAndCategoryAndRoles.assert_awaited_once()
        remove_logic._RemoveCrewLogic__deleteMoves.assert_awaited_once()
        self.assertEqual({"$unset": {"ice": ""}}, vacancies.calls[0][1][1])
        self.assertEqual({"key": "ice"}, multiple.calls[0][1][0])
        self.assertEqual({"key": "ice"}, crew.calls[0][1][0])

    async def test_remove_crew_deletes_moves_and_refreshes_vacancies(self):
        remove_logic = crew_logic.RemoveCrewLogic.__new__(crew_logic.RemoveCrewLogic)
        remove_logic.ctx = object()
        remove_logic.shortname = "ice"
        moves = CollectionSpy(
            find_values=[
                {"crew_from": "ice", "crew_to": "fire"},
                {"crew_from": "fire", "crew_to": "ice"},
            ]
        )
        with patch.object(constants, "movesCollection", moves), patch(
            "crew.logic.transfers_logic.deleteMovementFromMessage",
            new=AsyncMock(),
        ) as delete_message, patch(
            "crew.logic.transfers_logic.updateVacancies", new=AsyncMock()
        ) as update_vacancies, patch(
            "crew.logic.utils.getCrewNames", return_value=["fire"]
        ):
            await remove_logic._RemoveCrewLogic__deleteMoves()
        self.assertEqual(2, delete_message.await_count)
        self.assertEqual(2, update_vacancies.await_count)

    async def test_remove_crew_with_no_moves_skips_refresh_when_no_crews_remain(self):
        remove_logic = crew_logic.RemoveCrewLogic.__new__(crew_logic.RemoveCrewLogic)
        remove_logic.ctx = object()
        remove_logic.shortname = "ice"
        with patch.object(
            constants.movesCollection, "find", return_value=[]
        ), patch.object(
            constants.movesCollection, "delete_many"
        ) as delete_moves, patch(
            "crew.logic.utils.getCrewNames", return_value=[]
        ), patch(
            "crew.logic.transfers_logic.updateVacancies", new=AsyncMock()
        ) as update_vacancies:
            await remove_logic._RemoveCrewLogic__deleteMoves()
        delete_moves.assert_called_once()
        update_vacancies.assert_not_awaited()

    def test_edit_crew_updates_long_name_link_and_minimum_rp(self):
        collection = CollectionSpy()
        edit_logic = crew_logic.EditCrewLogic.__new__(crew_logic.EditCrewLogic)
        edit_logic.crew = "ice"
        edit_logic.newValue = "Updated"
        with patch.object(constants, "crewCollection", collection):
            edit_logic._EditCrewLogic__editLongName()
            edit_logic._EditCrewLogic__editWildcardScheduleLink()
            edit_logic._EditCrewLogic__editMinRP()
        updates = [call[1][1]["$set"] for call in collection.calls]
        self.assertEqual(
            [{"name": "Updated"}, {"wildcard": "Updated"}, {"min_rp": "Updated"}],
            updates,
        )

    async def test_edit_crew_dispatches_supported_fields(self):
        edit_logic = crew_logic.EditCrewLogic.__new__(crew_logic.EditCrewLogic)
        edit_logic.crew = "ice"
        edit_logic.fieldToEdit = "Wildcard Schedule Link"
        edit_logic.newValue = "https://example.test"
        edit_logic._EditCrewLogic__editWildcardScheduleLink = Mock()
        edit_logic._EditCrewLogic__editMinRP = Mock()
        edit_logic._EditCrewLogic__editLongName = Mock()
        edit_logic._EditCrewLogic__editShortName = AsyncMock()
        await edit_logic.doWork()
        edit_logic._EditCrewLogic__editWildcardScheduleLink.assert_called_once()
        edit_logic._EditCrewLogic__editMinRP.assert_not_called()
        edit_logic._EditCrewLogic__editLongName.assert_not_called()
        edit_logic._EditCrewLogic__editShortName.assert_not_awaited()

    async def test_edit_short_name_rejects_spaces_and_duplicate(self):
        edit_logic = crew_logic.EditCrewLogic.__new__(crew_logic.EditCrewLogic)
        edit_logic.crew = "ice"
        edit_logic.newValue = "new ice"
        with self.assertRaisesRegex(ValueError, "cannot contain spaces"):
            await edit_logic._EditCrewLogic__editShortName()

        edit_logic.newValue = "fire"
        with patch.object(
            constants.crewCollection,
            "find_one",
            return_value={"key": "fire"},
        ):
            with self.assertRaisesRegex(ValueError, "already exists"):
                await edit_logic._EditCrewLogic__editShortName()

    async def test_edit_short_name_updates_related_records(self):
        edit_logic = crew_logic.EditCrewLogic.__new__(crew_logic.EditCrewLogic)
        edit_logic.ctx = object()
        edit_logic.crew = "ice"
        edit_logic.newValue = "frost"
        edit_logic._EditCrewLogic__updateCrewData = Mock()
        edit_logic._EditCrewLogic__updateConfigData = Mock()
        edit_logic._EditCrewLogic__updateMovesAndVacancies = AsyncMock()
        edit_logic._EditCrewLogic__editChannelNames = AsyncMock()
        with patch.object(constants.crewCollection, "find_one", return_value=None), patch(
            "crew.logic.utils.getRegionKey", return_value="EU"
        ):
            await edit_logic._EditCrewLogic__editShortName()
        edit_logic._EditCrewLogic__updateCrewData.assert_called_once()
        edit_logic._EditCrewLogic__updateConfigData.assert_called_once_with(
            "value.EU"
        )
        edit_logic._EditCrewLogic__updateMovesAndVacancies.assert_awaited_once()
        edit_logic._EditCrewLogic__editChannelNames.assert_awaited_once()

    async def test_edit_short_name_renames_transfer_and_vacancy_data(self):
        edit_logic = crew_logic.EditCrewLogic.__new__(crew_logic.EditCrewLogic)
        edit_logic.ctx = object()
        edit_logic.crew = "ice"
        edit_logic.newValue = "frost"
        multiple = CollectionSpy()
        moves = CollectionSpy()
        vacancies = CollectionSpy()
        with patch.object(constants, "multipleAccountsCollection", multiple), patch.object(
            constants, "movesCollection", moves
        ), patch.object(
            constants, "vacanciesCollection", vacancies
        ), patch(
            "crew.logic.utils.getCrewNames", return_value=["frost"]
        ), patch(
            "crew.logic.transfers_logic.updateVacancies", new=AsyncMock()
        ) as update_vacancies, patch(
            "crew.logic.members_logic.getPlayersResponse", new=AsyncMock()
        ) as update_members:
            await edit_logic._EditCrewLogic__updateMovesAndVacancies()
        self.assertEqual(2, sum(call[0] == "update_many" for call in moves.calls))
        self.assertEqual({"$rename": {"ice": "frost"}}, vacancies.calls[0][1][1])
        update_vacancies.assert_awaited_once_with(edit_logic.ctx, "frost")
        update_members.assert_awaited_once_with(edit_logic.ctx, "frost")

    async def test_edit_channel_names_edits_category_and_standalone_channels(self):
        category_child = FakeTextChannel(7, "ice-chat")
        category = FakeCategory(6, channels=[category_child])
        other_channel = FakeTextChannel(8, "ice-leadership")
        guild = SimpleNamespace(
            get_channel=Mock(
                side_effect=lambda entity_id: {
                    6: category,
                    8: other_channel,
                }.get(entity_id)
            )
        )
        edit_logic = crew_logic.EditCrewLogic.__new__(crew_logic.EditCrewLogic)
        edit_logic.guild = guild
        edit_logic.crewData = {
            "category_id": 6,
            "leaderboard_id": None,
            "admin_channel_id": 8,
            "members_channel_id": "invalid",
        }
        edit_logic.crew = "ice"
        edit_logic.newValue = "frost"
        with patch.object(crew_logic.discord, "CategoryChannel", FakeCategory):
            await edit_logic._EditCrewLogic__editChannelNames()
        category_child.edit.assert_awaited_once_with(name="frost-chat")
        other_channel.edit.assert_awaited_once_with(name="frost-leadership")

    def test_get_crew_leader_and_admin_fallbacks(self):
        logic = crew_logic.GetCrewLogic(cast(Any, SimpleNamespace(guild=object())), "ice")
        with patch("crew.logic.utils.getDbField", return_value=None):
            self.assertEqual("-", logic._GetCrewLogic__getLeader())
            self.assertEqual("-", logic._GetCrewLogic__getAdmins())


class TransferLogicTests(unittest.IsolatedAsyncioTestCase):
    async def test_unregister_transfer_removes_matching_move_and_refreshes(self):
        move = {
            "player": 123,
            "crew_from": "ice",
            "crew_to": "fire",
            "season": 170,
            "number_of_accounts": 2,
        }
        moves = CollectionSpy(find_one=move)
        ctx = object()
        player = SimpleNamespace(id=123, name="member")
        with patch.object(constants, "movesCollection", moves), patch(
            "transfers.logic.deleteMovementFromMessage", new=AsyncMock()
        ) as delete_message, patch(
            "transfers.logic.updateVacancies", new=AsyncMock()
        ) as update_vacancies, patch(
            "transfers.logic.sendMessageToAdminChat", new=AsyncMock()
        ) as notify_admin:
            result = await transfer_logic.unregisterTransfer(
                cast(Any, ctx), cast(Any, player), "ice", "fire"
            )
        self.assertIn("Cancelled transfer", result)
        self.assertEqual(1, sum(call[0] == "delete_one" for call in moves.calls))
        self.assertEqual(2, delete_message.await_count)
        self.assertEqual(2, update_vacancies.await_count)
        self.assertEqual(2, notify_admin.await_count)

    async def test_unregister_transfer_selects_single_move_without_crew_arguments(self):
        move = {
            "player": 123,
            "crew_from": "ice",
            "crew_to": "fire",
            "season": 170,
            "number_of_accounts": 1,
        }
        moves = CollectionSpy(find_values=[move])
        player = SimpleNamespace(id=123, name="member")
        with patch.object(constants, "movesCollection", moves), patch(
            "transfers.logic.deleteMovementFromMessage", new=AsyncMock()
        ), patch(
            "transfers.logic.updateVacancies", new=AsyncMock()
        ), patch(
            "transfers.logic.sendMessageToAdminChat", new=AsyncMock()
        ):
            result = await transfer_logic.unregisterTransfer(
                cast(Any, object()), cast(Any, player), None, None
            )
        self.assertIn("from None to None", result)
        self.assertEqual(1, sum(call[0] == "delete_one" for call in moves.calls))

    async def test_unregister_transfer_rejects_same_crew(self):
        result = await transfer_logic.unregisterTransfer(
            cast(Any, object()),
            cast(Any, SimpleNamespace(id=123, name="member")),
            "ice",
            "ice",
        )
        self.assertIn("within the same crew", result)

    async def test_update_movement_message_formats_joiners_and_destination(self):
        move = {
            "player": 123,
            "crew_from": "ice",
            "crew_to": "fire",
            "season": 171,
            "number_of_accounts": 2,
        }
        member = SimpleNamespace(mention="<@123>")
        guild = SimpleNamespace(fetch_member=AsyncMock(return_value=member))
        ctx = SimpleNamespace(guild=guild)
        message = SimpleNamespace(edit=AsyncMock())
        with patch.object(
            constants.movesCollection, "find", return_value=[move]
        ), patch.object(
            constants.crewCollection, "find_one", return_value=None
        ):
            await transfer_logic.updateMovementsMessage(
                cast(Any, ctx), message, "ice", "OUT"
            )
        content = message.edit.await_args.kwargs["content"]
        self.assertIn("Players Leaving", content)
        self.assertIn("<@123>", content)
        self.assertIn("fire in S171", content)

    async def test_update_movement_message_formats_registered_crew_and_role(self):
        move = {
            "player": 123,
            "crew_from": "ice",
            "crew_to": "fire",
            "season": 171,
            "number_of_accounts": 2,
        }
        member = SimpleNamespace(mention="<@123>")
        role = SimpleNamespace(mention="@Fire")
        guild = SimpleNamespace(fetch_member=AsyncMock(return_value=member))
        ctx = SimpleNamespace(guild=guild)
        message = SimpleNamespace(edit=AsyncMock())
        with patch.object(
            constants.movesCollection, "find", return_value=[move]
        ), patch.object(
            constants.crewCollection, "find_one", return_value={"member": 42}
        ), patch(
            "transfers.logic.utils.getRole", return_value=role
        ):
            await transfer_logic.updateMovementsMessage(
                cast(Any, ctx), message, "ice", "OUT"
            )
        content = message.edit.await_args.kwargs["content"]
        self.assertIn("@Fire", content)
        self.assertIn("with 2 accounts", content)
        self.assertIn("in S171", content)

    async def test_update_movement_message_handles_missing_guild_and_registered_crew(self):
        move = {
            "player": 123,
            "crew_from": "ice",
            "crew_to": "fire",
            "season": 171,
            "number_of_accounts": 1,
        }
        role = SimpleNamespace(mention="@Fire")
        ctx = SimpleNamespace(guild=None)
        message = SimpleNamespace(edit=AsyncMock())
        with patch.object(
            constants.movesCollection, "find", return_value=[move]
        ), patch.object(
            constants.crewCollection, "find_one", return_value={"member": 42}
        ), patch(
            "transfers.logic.utils.getRole", return_value=role
        ):
            await transfer_logic.updateMovementsMessage(
                cast(Any, ctx), message, "ice", "IN"
            )
        content = message.edit.await_args.kwargs["content"]
        self.assertNotIn("<@123>", content)
        self.assertIn("from @Fire in S171", content)

    async def test_update_movement_message_removes_unavailable_member_move(self):
        move = {
            "player": 123,
            "crew_from": "ice",
            "crew_to": "fire",
            "season": 171,
            "number_of_accounts": 1,
        }
        guild = SimpleNamespace(fetch_member=AsyncMock(side_effect=Exception("offline")))
        ctx = SimpleNamespace(guild=guild)
        message = SimpleNamespace(edit=AsyncMock())
        with patch.object(
            transfer_logic.discord, "Forbidden", Exception
        ), patch.object(
            constants.movesCollection, "find", return_value=[move]
        ), patch.object(
            constants.movesCollection, "delete_many"
        ) as delete_moves:
            await transfer_logic.updateMovementsMessage(
                cast(Any, ctx), message, "ice", "IN"
            )
        delete_moves.assert_called_once_with({"player": 123})
        self.assertIn("Players Joining", message.edit.await_args.kwargs["content"])

    async def test_send_admin_chat_skips_when_ping_disabled_or_crew_missing(self):
        player = cast(Any, SimpleNamespace(mention="<@123>"))
        with patch.object(constants.crewCollection, "find_one") as find_crew:
            await transfer_logic.sendMessageToAdminChat(
                cast(Any, object()), "ice", player, "confirm", "to", False, 170, 1
            )
            find_crew.assert_not_called()
            find_crew.return_value = None
            await transfer_logic.sendMessageToAdminChat(
                cast(Any, object()), "ice", player, "confirm", "to", True, 170, 1
            )
            find_crew.assert_called_once()

    async def test_send_admin_chat_routes_to_chat_when_no_admin_role(self):
        player = cast(Any, SimpleNamespace(mention="<@123>"))
        ctx = object()
        with patch.object(
            constants.crewCollection,
            "find_one",
            return_value={"admin": None},
        ), patch(
            "transfers.logic.sendMessageInChat", new=AsyncMock()
        ) as send_chat:
            await transfer_logic.sendMessageToAdminChat(
                cast(Any, ctx), "ice", player, "confirm", "from", True, 170, 1
            )
        send_chat.assert_awaited_once()

    async def test_send_admin_chat_mentions_admin_in_channel(self):
        class FakeTextChannel:
            send = AsyncMock()

        channel = FakeTextChannel()
        player = SimpleNamespace(mention="<@123>")
        author = SimpleNamespace(mention="<@456>")
        admin_role = SimpleNamespace(mention="@admins")
        ctx = SimpleNamespace(
            author=author,
            bot=SimpleNamespace(get_channel=Mock(return_value=channel)),
        )
        with patch.object(
            constants.crewCollection,
            "find_one",
            return_value={"admin": 5, "admin_channel_id": 10},
        ), patch(
            "transfers.logic.utils.getRole", return_value=admin_role
        ), patch.object(
            transfer_logic.discord, "TextChannel", FakeTextChannel
        ):
            await transfer_logic.sendMessageToAdminChat(
                cast(Any, ctx),
                "ice",
                cast(Any, player),
                "confirm",
                "from",
                True,
                170,
                2,
            )
        channel.send.assert_awaited_once()
        content = channel.send.await_args.args[0]
        self.assertIn("@admins", content)
        self.assertIn("2 accounts.", content)

    async def test_send_chat_only_sends_for_confirmed_outgoing_transfer(self):
        player = cast(Any, SimpleNamespace(mention="<@123>"))
        channel = FakeTextChannel(20)
        ctx = SimpleNamespace(bot=SimpleNamespace(get_channel=Mock(return_value=channel)))
        with patch.object(
            constants.crewCollection,
            "find_one",
            return_value={"chat_channel_id": 20},
        ), patch.object(transfer_logic.discord, "TextChannel", FakeTextChannel):
            await transfer_logic.sendMessageInChat(
                cast(Any, ctx), "ice", player, "cancel", "from", 1
            )
            await transfer_logic.sendMessageInChat(
                cast(Any, ctx), "ice", player, "confirm", "to", 1
            )
            channel.send.assert_not_awaited()
            await transfer_logic.sendMessageInChat(
                cast(Any, ctx), "ice", player, "confirm", "from", 2
            )
        channel.send.assert_awaited_once()
        self.assertIn("2 accounts", channel.send.await_args.args[0])

    async def test_delete_movement_selects_message_type_and_updates(self):
        ctx = object()
        with patch.object(
            constants.crewCollection,
            "find_one",
            return_value={"key": "ice"},
        ), patch(
            "transfers.logic.utils.getMessage", new=AsyncMock(return_value=object())
        ) as get_message, patch(
            "transfers.logic.updateMovementsMessage", new=AsyncMock()
        ) as update_message:
            await transfer_logic.deleteMovementFromMessage(
                cast(Any, ctx), "ice", "IN"
            )
        self.assertEqual("in_message_id", get_message.await_args.args[2])
        update_message.assert_awaited_once()

    async def test_delete_movement_returns_for_unknown_crew(self):
        with patch.object(constants.crewCollection, "find_one", return_value=None):
            await transfer_logic.deleteMovementFromMessage(
                cast(Any, object()), "missing", "OUT"
            )

    async def test_add_remove_role_returns_for_missing_role_id(self):
        player = SimpleNamespace(id=123)
        with patch("transfers.logic.utils.getDbField", return_value=None):
            await transfer_logic.addOrRemoveRoleAndUpdateMultiple(
                cast(Any, object()),
                cast(Any, player),
                {"number_of_accounts": 1},
                "ice",
                "ADD",
            )

    async def test_remove_role_decrements_remaining_account_count(self):
        player = SimpleNamespace(
            id=123,
            get_role=Mock(return_value=10),
            add_roles=AsyncMock(),
            remove_roles=AsyncMock(),
        )
        multiple = CollectionSpy(find_one={"123": 4})
        with patch("transfers.logic.utils.getDbField", return_value=10), patch(
            "transfers.logic.utils.getRole", return_value=FakeRole(10)
        ), patch.object(constants, "multipleAccountsCollection", multiple):
            await transfer_logic.addOrRemoveRoleAndUpdateMultiple(
                cast(Any, object()),
                cast(Any, player),
                {"number_of_accounts": 2},
                "ice",
                "REMOVE",
            )
        update = next(call for call in multiple.calls if call[0] == "update_one")
        self.assertEqual(2, update[1][1]["$set"]["123"])
        player.remove_roles.assert_not_awaited()

    async def test_make_transfers_processes_move_and_updates_crew(self):
        move = {
            "player": 123,
            "crew_from": "ice",
            "crew_to": "fire",
            "season": 170,
            "number_of_accounts": 1,
            "should_kick": False,
        }
        player = SimpleNamespace()
        guild = SimpleNamespace(fetch_member=AsyncMock(return_value=player))
        ctx = SimpleNamespace(guild=guild)
        moves = CollectionSpy(find_values=[move])
        with patch("transfers.logic.utils.getCurrentSeason", return_value=170), patch.object(
            constants, "movesCollection", moves
        ), patch(
            "transfers.logic.addOrRemoveRoleAndUpdateMultiple", new=AsyncMock()
        ) as apply_role, patch(
            "transfers.logic.deleteMovementFromMessage", new=AsyncMock()
        ), patch(
            "transfers.logic.members_logic.getPlayersResponse", new=AsyncMock()
        ) as refresh_members:
            result = await transfer_logic.makeTransfers(cast(Any, ctx))
        self.assertEqual("All good", result)
        self.assertEqual(2, apply_role.await_count)
        refresh_members.assert_has_awaits(
            [unittest.mock.call(ctx, "ice"), unittest.mock.call(ctx, "fire")],
            any_order=True,
        )
        self.assertTrue(any(call[0] == "delete_one" for call in moves.calls))

    async def test_make_transfers_kicks_when_move_requests_it(self):
        move = {
            "player": 123,
            "crew_from": "ice",
            "crew_to": "Out of family",
            "season": 170,
            "number_of_accounts": 1,
            "should_kick": True,
        }
        player = SimpleNamespace(kick=AsyncMock(), add_roles=AsyncMock())
        guild = SimpleNamespace(fetch_member=AsyncMock(return_value=player))
        ctx = SimpleNamespace(guild=guild)
        moves = CollectionSpy(find_values=[move])
        with patch("transfers.logic.utils.getCurrentSeason", return_value=170), patch.object(
            constants, "movesCollection", moves
        ), patch(
            "transfers.logic.addOrRemoveRoleAndUpdateMultiple", new=AsyncMock()
        ), patch(
            "transfers.logic.deleteMovementFromMessage", new=AsyncMock()
        ), patch(
            "transfers.logic.members_logic.getPlayersResponse", new=AsyncMock()
        ):
            await transfer_logic.makeTransfers(cast(Any, ctx))
        player.kick.assert_awaited_once_with(
            reason="Kicked by Fawkes via transfer"
        )
        player.add_roles.assert_not_awaited()

    async def test_make_transfers_keeps_community_role_when_not_kicking(self):
        move = {
            "player": 123,
            "crew_from": "ice",
            "crew_to": "Out of family",
            "season": 170,
            "number_of_accounts": 1,
            "should_kick": False,
        }
        community_role = FakeRole(99)
        player = SimpleNamespace(
            kick=AsyncMock(), add_roles=AsyncMock(), remove_roles=AsyncMock()
        )
        ctx = SimpleNamespace(
            guild=SimpleNamespace(fetch_member=AsyncMock(return_value=player))
        )
        moves = CollectionSpy(find_values=[move])
        with patch("transfers.logic.utils.getCurrentSeason", return_value=170), patch.object(
            constants, "movesCollection", moves
        ), patch(
            "transfers.logic.addOrRemoveRoleAndUpdateMultiple", new=AsyncMock()
        ), patch(
            "transfers.logic.deleteMovementFromMessage", new=AsyncMock()
        ), patch(
            "transfers.logic.members_logic.getPlayersResponse", new=AsyncMock()
        ), patch(
            "transfers.logic.utils.getRole", return_value=community_role
        ):
            await transfer_logic.makeTransfers(cast(Any, ctx))
        player.add_roles.assert_awaited_once_with(community_role)
        player.kick.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
