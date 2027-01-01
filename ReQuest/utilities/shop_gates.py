from ReQuest.utilities.constants import (
    CartFields, CharacterFields, CommonFields, DatabaseCollections, ShopFields
)
from ReQuest.utilities.db_cache import get_cached_data
from ReQuest.utilities.discord_utils import escape_markdown
from ReQuest.utilities.exceptions import UserFeedbackError
from ReQuest.utilities.localizer import t
from ReQuest.utilities.requirements import (
    check_character, clean_requirements, failure_lines, unmet_requirements
)


def shop_has_requirements(shop_data) -> bool:
    if (shop_data or {}).get(ShopFields.REQUIREMENTS):
        return True
    return any(item.get(ShopFields.REQUIREMENTS) for item in (shop_data or {}).get(ShopFields.SHOP_STOCK) or [])


async def get_active_character(bot, guild_id: int, user_id: int, session=None):
    """
    Read a player's active character for a server. Returns None when they have none.
    """
    query = await get_cached_data(
        bot=bot,
        mongo_database=bot.mdb,
        collection_name=DatabaseCollections.CHARACTERS,
        query={CommonFields.ID: user_id},
        session=session
    )
    character_id = ((query or {}).get(CharacterFields.ACTIVE_CHARACTERS) or {}).get(str(guild_id))
    return ((query or {}).get(CharacterFields.CHARACTERS) or {}).get(character_id)


def find_stock_item(shop_data, item_name):
    for item in (shop_data or {}).get(ShopFields.SHOP_STOCK) or []:
        if item.get(CommonFields.NAME) == item_name:
            return item
    return None


def check_shop_access(locale, config, shop_data, character, guild_id):
    """
    Raise the failure message when a shop has requirements and the character does not meet them, or when
    there is no active character to check.
    """
    requirements = (shop_data or {}).get(ShopFields.REQUIREMENTS)
    if not clean_requirements(requirements):
        return
    if character is None:
        raise UserFeedbackError(message_id='progression-requirements-shop-no-character')
    check_character(
        locale,
        t(locale, 'progression-requirements-shop-failed',
          characterName=escape_markdown(character.get(CharacterFields.NAME, '')),
          shopName=escape_markdown(shop_data.get(ShopFields.SHOP_NAME, ''))),
        config, character, guild_id, requirements, 'progression-requirements-shop-failed-hidden'
    )


def check_item_access(locale, config, item, character, guild_id):
    requirements = (item or {}).get(ShopFields.REQUIREMENTS)
    if not clean_requirements(requirements):
        return
    if character is None:
        raise UserFeedbackError(message_id='progression-requirements-shop-no-character')
    check_character(
        locale,
        t(locale, 'progression-requirements-item-failed',
          characterName=escape_markdown(character.get(CharacterFields.NAME, '')),
          itemName=escape_markdown(item.get(CommonFields.NAME, ''))),
        config, character, guild_id, requirements, 'progression-requirements-item-failed-hidden'
    )


def item_is_locked(config, item, character, guild_id) -> bool:
    requirements = clean_requirements((item or {}).get(ShopFields.REQUIREMENTS))
    if not requirements:
        return False
    if character is None:
        return True
    unmet, _ = unmet_requirements(config, character, guild_id, requirements)
    return bool(unmet)


def check_cart_access(locale, config, shop_data, cart_items: dict, character, guild_id):
    """
    Re-check a cart at checkout against the shop's current requirements. Raises a message naming every item the
    character does not qualify for.
    """
    check_shop_access(locale, config, shop_data, character, guild_id)
    failures = []
    seen = set()
    for data in (cart_items or {}).values():
        name = (data.get(CartFields.ITEM) or {}).get(CommonFields.NAME)
        if name in seen:
            continue
        seen.add(name)
        requirements = clean_requirements((find_stock_item(shop_data, name) or {}).get(ShopFields.REQUIREMENTS))
        if not requirements:
            continue
        unmet, values = unmet_requirements(config, character, guild_id, requirements)
        if unmet:
            failures.append(t(
                locale, 'progression-requirements-checkout-item', itemName=escape_markdown(name),
                reasons='; '.join(failure_lines(locale, config, values, unmet))
            ))
    if failures:
        heading = t(locale, 'progression-requirements-checkout-failed',
                    characterName=escape_markdown(character.get(CharacterFields.NAME, '')))
        raise UserFeedbackError('\n'.join([heading, *(f'- {line}' for line in failures)]))
