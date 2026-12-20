from models import Move, OperationResult


def validate_destination(
    crew_from: str,
    crew_to: str,
    number_of_accounts: int,
    season: int,
    current_season: int,
    should_kick: bool | None,
) -> OperationResult | None:
    if crew_from == "New to family" and crew_to == "Out of family":
        return OperationResult(
            False,
            "A player cannot be new to the family and going out of the family at the same time.",
        )
    if crew_from == crew_to:
        return OperationResult(False, "A move cannot take place within the same crew.")
    if crew_to == "Out of family" and should_kick is None:
        return OperationResult(
            False, "Set should_kick for this kind of move."
        )
    if number_of_accounts < 1:
        return OperationResult(
            False, "Number of accounts must be at least 1."
        )
    if season < current_season:
        return OperationResult(
            False,
            "Transfers can only happen in the future or in the current season.",
        )
    return None


def validate_history(
    history: list[Move],
    crew_name: str,
) -> OperationResult | None:
    if not history:
        return None
    last_move = history[-1]
    if last_move.crew_to != crew_name:
        return OperationResult(
            False,
            "The player's history does not place them in "
            f"**{crew_name}** at the requested transfer date.",
        )
    return None


def calculate_available_accounts(
    registered_accounts: int,
    existing_moves: list[Move],
) -> int:
    available = registered_accounts
    for move in existing_moves:
        available -= move.number_of_accounts
    return available
