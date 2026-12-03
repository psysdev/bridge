
import os
from dotenv import load_dotenv

load_dotenv()


def fetch_id(var):
    val = os.getenv(var)

    if not val:
        raise RuntimeError(
            f"Environment Variable {var} not found!"
        )

    try:
        return int(val)

    except ValueError:
        raise RuntimeError(
            f"{var} must contain valid integer!"
        )


def fetch_id_set(var):
    raw = os.getenv(var, "").strip()

    if not raw:
        return set()

    try:
        return {
            int(item.strip())
            for item in raw.split(",")
            if item.strip()
        }

    except ValueError:
        raise RuntimeError(
            f"{var} must contain valid comma-separated integer IDs!"
        )


def fetch_reaction_role_map(var):
    """
    Read emoji-to-role mappings.

    Format:
    emoji:role_id,emoji:role_id
    """

    raw = os.getenv(var, "").strip()

    if not raw:
        return {}

    mapping = {}

    for item in raw.split(","):

        emoji, separator, role_id = item.rpartition(":")

        if not separator or not emoji.strip():
            raise RuntimeError(
                f"Invalid reaction role mapping: {item}"
            )

        try:
            role_id = int(role_id.strip())

        except ValueError:
            raise RuntimeError(
                f"Invalid role ID in mapping: {item}"
            )

        emoji = emoji.strip()

        if emoji in mapping:
            raise RuntimeError(
                f"Duplicate reaction emoji: {emoji}"
            )

        if role_id in mapping.values():
            raise RuntimeError(
                f"Role ID {role_id} is mapped to multiple emojis!"
            )

        mapping[emoji] = role_id

    if len(mapping) > 20:
        raise RuntimeError(
            "A maximum of 20 reaction roles is supported."
        )

    return mapping


token = os.getenv("bot_token")

if not token:
    raise RuntimeError("Bot token not found!")


gc_id = fetch_id("general_channel_id")
wc_id = fetch_id("welcome_channel_id")
rc_id = fetch_id("rules_channel_id")
hnfc_id = fetch_id("hnf_channel_id")
guild_id = fetch_id("guild_id")
pfc_id = fetch_id("project_forum_id")

reaction_role_map = fetch_reaction_role_map(
    "reaction_role_map"
)

auto_ban_role_ids = fetch_id_set(
    "auto_ban_role_ids"
)
