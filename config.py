import json
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
CONFIG_FILE = PROJECT_DIR / "config.json"


def get_default_player():
    if not CONFIG_FILE.exists():
        raise FileNotFoundError(
            "config.json not found. Copy config.example.json to config.json "
            "and set the default_player value."
        )

    try:
        with open(CONFIG_FILE, encoding="utf-8") as file:
            config = json.load(file)
    except json.JSONDecodeError as error:
        raise ValueError(
            f"Could not parse config.json: {error}"
        ) from error

    if not isinstance(config, dict):
        raise ValueError("config.json must contain a JSON object")

    player = config.get("default_player")
    if not isinstance(player, str) or not player.strip():
        raise ValueError(
            "default_player must be a non-empty player tag in config.json"
        )

    return player.strip()


def add_player_argument(parser):
    parser.add_argument(
        "--player",
        type=str,
        default=None,
        help="Player tag to analyse (defaults to config.json)",
    )


def resolve_player(args):
    if args.player is not None:
        player = args.player.strip()
        if not player:
            raise ValueError("--player must be a non-empty player tag")
        return player

    return get_default_player()
