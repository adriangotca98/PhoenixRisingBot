import os

from pymongo import MongoClient

from repositories import (
    ConfigRepository,
    CrewRepository,
    MoveRepository,
    MultipleAccountsRepository,
)
from settings import Settings


settings = Settings.from_environment()
if os.getenv("PYTHON_TESTING") == "1":
    import mongomock

    client = mongomock.MongoClient()
else:
    client = MongoClient(settings.mongo_connection_uri())
crewCollection = client.get_database("Fawkes").get_collection("crewData")
configCollection = client.get_database("Fawkes").get_collection("configData")
multipleAccountsCollection = client.get_database("Fawkes").get_collection(
    "multipleAccountsData"
)
movesCollection = client.get_database("Fawkes").get_collection("movesData")
vacanciesCollection = client.get_database("Fawkes").get_collection("vacanciesData")

configRepository = ConfigRepository(configCollection)
crewRepository = CrewRepository(crewCollection)
moveRepository = MoveRepository(movesCollection)
multipleAccountsRepository = MultipleAccountsRepository(multipleAccountsCollection)
scores = {}


def _get_db_field(key: str, subkey: str):
    entry = configCollection.find_one({"key": key}, {"_id": 0, subkey: 1})
    if not isinstance(entry, dict):
        return None
    return entry.get(subkey)


risingServerId = _get_db_field("IDs", "rising_server_id") or -1
discord_bot_token = (
    settings.discord_bot_token
    or _get_db_field("discord_token", "value")
    or ""
)
loggingChannelId = _get_db_field("IDs", "logging_channel_id")
loggingChannelId = loggingChannelId if isinstance(loggingChannelId, int) else -1
hallChannelId = _get_db_field("IDs", "hall_channel_id")
hallChannelId = hallChannelId if isinstance(hallChannelId, int) else -1
vacanciesChannelId = _get_db_field("IDs", "vacancies_channel_id")
vacanciesChannelId = vacanciesChannelId if isinstance(vacanciesChannelId, int) else -1
vacanciesMessageId = _get_db_field("IDs", "vacancies_message_id")
vacanciesMessageId = vacanciesMessageId if isinstance(vacanciesMessageId, int) else -1
communityMemberRoleId = _get_db_field("IDs", "community_member_role_id")
communityMemberRoleId = (
    communityMemberRoleId if isinstance(communityMemberRoleId, int) else -1
)
categoryCommon = _get_db_field("IDs", "category_common")
categoryCommon = categoryCommon if isinstance(categoryCommon, str) else ""


def _current_season_message() -> str:
    import utils

    return (
        "# Current Season\n"
        f"We are currently in season {utils.getCurrentSeason(configCollection)}"
    )


def _transfer_message() -> str:
    import utils

    return (
        "# Player Transfer\n"
        "Complete the below fields to register an upcoming player transfer "
        f"(please note that current season is "
        f"{utils.getCurrentSeason(configCollection)}):"
    )


commandsList = [
    "ban",
    "cancel_transfer",
    "current_season",
    "kick",
    "make_transfers",
    "members",
    "multiple",
    "score",
    "transfer",
    "unban",
]
commandsMessages = {
    "add_crew_part_1": "# Add crew, part 1\nAdd category for the channels of the crew and region of the crew.",
    "add_crew_part_2": "Enter the short name of the crew (e.g. ice)",
    "ban": "# Banning Time!\nSelect user to ban from the server below:",
    "cancel_transfer": "# Cancel Transfer?\nIf you wish to cancel an input transfer, complete the following fields and submit:",
    "current_season": _current_season_message(),
    "edit_crew": "# Edit crew\nYou can edit short or long crew names. Effects:\n- editing short crew name edits also the names of the channels of the associated crew\n- editing long names edits all messages where the long name of the crew appears.\n- editing wildcard schedule link will edit the output of `/get_crew` command.\n- editing min RP will edit the output of `/get_crew` command.",
    "edit_crew_part_2": lambda fieldName: f"New value for '{fieldName}'",
    "end_push": "# End push\nEnds and stops tracking for a push crew. Does not delete channels or roles, nor modify people roles.",
    "get_crew": "# Get crew\nGets crew data for all crews or for a specific crew. Data for all crews doesn't contain the leadership team.",
    "kick": "# Booting Time!\nSelect user you would like to kick from the server below:",
    "make_transfers": "# Make Transfers?\nUpon confirming, Fawkes will complete all crew transfers for the current season. Are you sure?",
    "members": "# Member List Update\nChoose a crew from the list below to update its current members count:",
    "multiple": "# Multi-Account Register\nChoose a user below to change how many accounts they have in a given crew:",
    "remove_crew": "# Remove Crew\nChoose the crew to remove from Fawkes. ATTENTION! This will DELETE the channels and roles related to it, and this operation is IRREVERSIBLE!",
    "score": "# Crew Score\nSelect a crew below to update its end of season score:",
    "start_push_part_1": "# Start a push\nStarts tracking for a push crew, with a few arguments needed below:",
    "start_push_part_2": "Give the crew name (Shown name):",
    "transfer": _transfer_message(),
    "unban": "# Undo Ban\nInput the discord name of a user you wish to lift a ban from:",
}
availableFieldsToEditInCrew = [
    "Short crew name",
    "Long crew name",
    "Wildcard Schedule Link",
    "Min RP",
]
editFieldToDbField = {
    "Short crew name": "key",
    "Long crew name": "name",
    "Wildcard Schedule Link": "wildcard",
    "Min RP": "min_rp",
}
