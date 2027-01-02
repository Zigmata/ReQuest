import json
import logging
import math
from datetime import datetime, timezone, timedelta

import discord
import discord.ui
import jsonschema
import shortuuid
from discord.ui import (
    Label,
    LayoutView,
    Container,
    Section,
    TextDisplay,
    Separator,
    Thumbnail
)
from jsonschema import validate
from titlecase import titlecase

from ReQuest.ui.common.enums import ShopChannelType, RestockMode, ScheduleType
from ReQuest.ui.common.modals import LocaleModal, RetryableModal, RewardFieldsModal
from ReQuest.utilities.constants import (
    CharacterFields, ConfigFields, CurrencyFields, QuestFields, ShopFields,
    RestockFields, RoleplayFields, CommonFields, DatabaseCollections,
    DiscordLimits, DisplayLimits, RP_NOTIFICATION_DEFAULT_TIMEOUT_SECONDS, RequirementLimits
)
from ReQuest.utilities.localizer import t, DEFAULT_LOCALE
from ReQuest.utilities.currency import (
    currency_key, find_currency_or_denomination, get_denomination_map, parse_decimal, split_base_amount
)
from ReQuest.utilities.db_cache import (
    get_cached_data, update_cached_data, delete_cached_data, encode_mongo_key, decode_mongo_key
)
from ReQuest.utilities.discord_utils import setup_view, strip_id, truncate_text
from ReQuest.utilities.exceptions import log_exception, UserFeedbackError
from ReQuest.utilities.constants import AwardSource, ProgressDisplay, ProgressionFields, ProgressionLimits
from ReQuest.utilities.rewards import (
    format_currency_field, format_items_field, format_progression_field, parse_reward_input, payload_from_document,
    reward_placeholders
)
from ReQuest.utilities.progression import (
    awardable_tracks, find_track, get_tracks, is_derived, require_valid_config, track_default, track_max, track_min,
    validate_config
)
from ReQuest.utilities.progression_config import (
    TABLE_MODE_PER_STEP, TABLE_MODE_TOTALS, add_track, add_tracks, build_preset_tracks, build_track,
    count_characters_with_track, diff_configs, format_labels, format_table, get_progression_config, parse_integer,
    parse_labels, parse_table, prepare_import, preset_default_names, save_progression_tracks, set_derivation,
    track_keys, update_track
)
from ReQuest.utilities.shop import initialize_item_stock, get_item_stock, rename_item_stock

logger = logging.getLogger(__name__)

REQUIREMENTS_SCHEMA = {
    "type": "array",
    "maxItems": RequirementLimits.PER_TARGET,
    "items": {
        "type": "object",
        "properties": {
            "track": {"type": "string"},
            "min": {"type": "integer"},
            "max": {"type": "integer"}
        },
        "required": ["track"],
        "anyOf": [{"required": ["min"]}, {"required": ["max"]}],
        "additionalProperties": False
    }
}

SHOP_SCHEMA = {
    "type": "object",
    "properties": {
        "shopName": {"type": "string"},
        "requirements": REQUIREMENTS_SCHEMA,
        "shopKeeper": {"type": "string"},
        "shopDescription": {"type": "string"},
        "shopImage": {"type": "string", "format": "uri"},
        "restockConfig": {
            "type": "object",
            "properties": {
                "enabled": {"type": "boolean"},
                "schedule": {"type": "string", "enum": ["hourly", "daily", "weekly"]},
                "dayOfWeek": {"type": "integer", "minimum": 0, "maximum": 6},
                "hour": {"type": "integer", "minimum": 0, "maximum": 23},
                "minute": {"type": "integer", "minimum": 0, "maximum": 59},
                "mode": {"type": "string", "enum": ["full", "incremental"]}
            }
        },
        "shopStock": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "description": {"type": "string"},
                    "quantity": {"type": "integer", "minimum": 1},
                    "maxStock": {"type": "integer", "minimum": 1},
                    "restockIncrement": {"type": "integer", "minimum": 1},
                    "requirements": REQUIREMENTS_SCHEMA,
                    "costs": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "patternProperties": {
                                "^.*$": {"type": "number"}
                            }
                        }
                    }
                },
                "required": ["name", "costs"]
            }
        }
    },
    "required": ["shopName", "shopStock"]
}

NEW_CHARACTER_SHOP_SCHEMA = {
    "type": "object",
    "properties": {
        "shopStock": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "description": {"type": "string"},
                    "quantity": {"type": "integer", "minimum": 1},
                    "costs": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "patternProperties": {
                                "^.*$": {"type": "number"}
                            }
                        }
                    }
                },
                "required": ["name", "costs"]
            }
        }
    },
    "required": ["shopStock"]
}


async def validate_shop_costs(bot, guild_id, shop_stock):
    """
    Checks that every cost in an uploaded shop uses a currency or denomination configured on the server, and that no
    amount is negative. An amount of zero is allowed, and makes the item free.

    :param bot: The discord bot instance
    :param guild_id: The ID of the server the shop belongs to
    :param shop_stock: The shop's list of items

    :raises UserFeedbackError: If any currency is not configured, naming up to 10 of them, or if an amount is negative
        or not a finite number
    """
    currency_config = await get_cached_data(
        bot=bot,
        mongo_database=bot.gdb,
        collection_name=DatabaseCollections.CURRENCY,
        query={CommonFields.ID: guild_id}
    )
    names = dict.fromkeys(name for item in shop_stock for option in item[ShopFields.COSTS] for name in option)
    unknown = [name for name in names if not find_currency_or_denomination(currency_config, name)[0]]
    if unknown:
        listed = '`, `'.join(truncate_text(name, 100) for name in unknown[:10])
        if len(unknown) > 10:
            listed += '`, `...'
        raise UserFeedbackError(message_id='config-error-unknown-currency', currency=listed)

    for item in shop_stock:
        for option in item[ShopFields.COSTS]:
            for name, amount in option.items():
                if not 0 <= amount < math.inf:
                    raise UserFeedbackError(
                        message_id='config-error-amount-invalid-short',
                        amount=truncate_text(str(amount), 100),
                        currency=name
                    )


class AddCurrencyTextModal(LocaleModal):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'config-modal-title-add-currency')[:DiscordLimits.MODAL_TITLE],
            timeout=180
        )
        self.calling_view = calling_view
        self.text_input = discord.ui.TextInput(
            required=True,
            custom_id='new_currency_name_text_input')
        self.text_label = discord.ui.Label(
            text=t(locale, 'config-modal-label-currency-name')[:DiscordLimits.LABEL_LABEL],
            component=self.text_input
        )
        self.add_item(self.text_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            locale = self._locale
            bot = interaction.client
            guild_id = interaction.guild_id
            view = self.calling_view
            query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.CURRENCY,
                query={CommonFields.ID: guild_id}
            )
            if find_currency_or_denomination(query, self.text_input.value)[0]:
                await interaction.response.defer(ephemeral=True, thinking=True)
                await interaction.followup.send(
                    t(locale, 'config-error-currency-already-exists', name=self.text_input.value)
                )
            else:
                await update_cached_data(
                    bot=bot,
                    mongo_database=bot.gdb,
                    collection_name=DatabaseCollections.CURRENCY,
                    query={CommonFields.ID: guild_id},
                    update_data={'$push': {CurrencyFields.CURRENCIES: {
                        CommonFields.NAME: self.text_input.value,
                        CurrencyFields.IS_DOUBLE: False,
                        CurrencyFields.DENOMINATIONS: []}}}
                )
                await setup_view(view, interaction)
                await interaction.response.edit_message(view=view)
        except Exception as e:
            await log_exception(e, interaction)


class RenameCurrencyModal(LocaleModal):
    def __init__(self, calling_view, old_currency_name):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'config-modal-title-rename-currency')[:DiscordLimits.MODAL_TITLE],
            timeout=180
        )
        self.calling_view = calling_view
        self.old_currency_name = old_currency_name
        self.text_input = discord.ui.TextInput(
            required=True,
            default=old_currency_name,
            custom_id='rename_currency_text_input'
        )
        self.text_label = discord.ui.Label(
            text=t(locale, 'config-modal-label-new-currency-name')[:DiscordLimits.LABEL_LABEL],
            component=self.text_input
        )
        self.add_item(self.text_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            bot = interaction.client
            guild_id = interaction.guild_id
            new_name = self.text_input.value.strip()

            if new_name.lower() == self.old_currency_name.lower():
                await setup_view(self.calling_view, interaction)
                await interaction.response.edit_message(view=self.calling_view)
                return

            query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.CURRENCY,
                query={CommonFields.ID: guild_id}
            )

            if query:
                for currency in query.get(CurrencyFields.CURRENCIES, []):
                    if (currency[CommonFields.NAME] != self.old_currency_name
                            and currency_key(currency[CommonFields.NAME]) == currency_key(new_name)):
                        raise UserFeedbackError(
                            message_id='config-error-currency-name-exists',
                            name=new_name
                        )
                    for denomination in currency.get(CurrencyFields.DENOMINATIONS, []):
                        if currency_key(denomination[CommonFields.NAME]) == currency_key(new_name):
                            raise UserFeedbackError(
                                message_id='config-error-denomination-name-exists',
                                name=new_name
                            )

            await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.CURRENCY,
                query={CommonFields.ID: guild_id,
                       f'{CurrencyFields.CURRENCIES}.{CommonFields.NAME}': self.old_currency_name},
                update_data={'$set': {f'{CurrencyFields.CURRENCIES}.$.{CommonFields.NAME}': new_name}}
            )

            self.calling_view.currency_name = new_name
            await setup_view(self.calling_view, interaction)
            await interaction.response.edit_message(view=self.calling_view)
        except Exception as e:
            await log_exception(e, interaction)


class RenameDenominationModal(LocaleModal):
    def __init__(self, calling_view, currency_name, old_denomination_name):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'config-modal-title-rename-denomination')[:DiscordLimits.MODAL_TITLE],
            timeout=180
        )
        self.calling_view = calling_view
        self.currency_name = currency_name
        self.old_denomination_name = old_denomination_name
        self.text_input = discord.ui.TextInput(
            required=True,
            default=old_denomination_name,
            custom_id='rename_denomination_text_input'
        )
        self.text_label = discord.ui.Label(
            text=t(locale, 'config-modal-label-new-denomination-name')[:DiscordLimits.LABEL_LABEL],
            component=self.text_input
        )
        self.add_item(self.text_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            bot = interaction.client
            guild_id = interaction.guild_id
            new_name = self.text_input.value.strip()

            if new_name.lower() == self.old_denomination_name.lower():
                await setup_view(self.calling_view, interaction)
                await interaction.response.edit_message(view=self.calling_view)
                return

            query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.CURRENCY,
                query={CommonFields.ID: guild_id}
            )

            if query:
                for currency in query.get(CurrencyFields.CURRENCIES, []):
                    if currency_key(currency[CommonFields.NAME]) == currency_key(new_name):
                        raise UserFeedbackError(
                            message_id='config-error-currency-name-exists',
                            name=new_name
                        )
                    for denomination in currency.get(CurrencyFields.DENOMINATIONS, []):
                        if (denomination[CommonFields.NAME] != self.old_denomination_name
                                and currency_key(denomination[CommonFields.NAME]) == currency_key(new_name)):
                            raise UserFeedbackError(
                                message_id='config-error-denomination-name-exists',
                                name=new_name
                            )

            collection = bot.gdb[DatabaseCollections.CURRENCY]
            await collection.update_one(
                {CommonFields.ID: guild_id, f'{CurrencyFields.CURRENCIES}.{CommonFields.NAME}': self.currency_name},
                {'$set': {
                    f'{CurrencyFields.CURRENCIES}.$.{CurrencyFields.DENOMINATIONS}'
                    f'.$[denom].{CommonFields.NAME}': new_name
                }},
                array_filters=[{f'denom.{CommonFields.NAME}': self.old_denomination_name}]
            )

            from ReQuest.utilities.db_cache import build_cache_key
            cache_key = build_cache_key(bot.gdb.name, guild_id, DatabaseCollections.CURRENCY)
            await bot.rdb.delete(cache_key)

            await setup_view(self.calling_view, interaction)
            await interaction.response.edit_message(view=self.calling_view)
        except Exception as e:
            await log_exception(e, interaction)


class AddCurrencyDenominationModal(LocaleModal):
    def __init__(self, calling_view, base_currency_name):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(
                locale, 'config-modal-title-add-denomination',
                currencyName=base_currency_name
            )[:DiscordLimits.MODAL_TITLE],
            timeout=300
        )
        self.calling_view = calling_view
        self.base_currency_name = base_currency_name

        self.denomination_name_text_input = discord.ui.TextInput(
            placeholder=t(
                locale, 'config-modal-placeholder-denomination-name'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            custom_id='denomination_name_text_input'
        )
        self.denomination_name_label = discord.ui.Label(
            text=t(locale, 'config-modal-label-denomination-name')[:DiscordLimits.LABEL_LABEL],
            component=self.denomination_name_text_input
        )
        self.denomination_value_text_input = discord.ui.TextInput(
            placeholder=t(
                locale, 'config-modal-placeholder-denomination-value'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            custom_id='denomination_value_text_input'
        )
        self.denomination_value_label = discord.ui.Label(
            text=t(locale, 'config-modal-label-denomination-value')[:DiscordLimits.LABEL_LABEL],
            component=self.denomination_value_text_input
        )
        self.add_item(self.denomination_name_label)
        self.add_item(self.denomination_value_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            bot = interaction.client
            guild_id = interaction.guild_id
            new_name = self.denomination_name_text_input.value
            try:
                value = parse_decimal(self.denomination_value_text_input.value)
                if value <= 0:
                    raise ValueError
            except ValueError:
                raise UserFeedbackError(message_id='player-error-enter-valid-number')

            query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.CURRENCY,
                query={CommonFields.ID: guild_id}
            )
            for currency in query[CurrencyFields.CURRENCIES]:
                if currency_key(new_name) == currency_key(currency[CommonFields.NAME]):
                    raise UserFeedbackError(
                        message_id='config-error-denomination-matches-currency',
                        existingName=currency[CommonFields.NAME]
                    )
                for denomination in currency[CurrencyFields.DENOMINATIONS]:
                    if currency_key(new_name) == currency_key(denomination[CommonFields.NAME]):
                        raise UserFeedbackError(
                            message_id='config-error-denomination-matches-denomination',
                            denominationName=denomination[CommonFields.NAME],
                            currencyName=currency[CommonFields.NAME]
                        )
            base_currency = next(
                (item for item in query[CurrencyFields.CURRENCIES]
                 if item[CommonFields.NAME] == self.base_currency_name),
                None)
            if base_currency:
                for denomination in base_currency[CurrencyFields.DENOMINATIONS]:
                    if value == denomination[CurrencyFields.VALUE]:
                        using_name = denomination[CommonFields.NAME]
                        raise UserFeedbackError(
                            message_id='config-error-denomination-value-exists',
                            denominationName=using_name
                        )

                await update_cached_data(
                    bot=bot,
                    mongo_database=bot.gdb,
                    collection_name=DatabaseCollections.CURRENCY,
                    query={CommonFields.ID: guild_id,
                           f'{CurrencyFields.CURRENCIES}.{CommonFields.NAME}': self.base_currency_name},
                    update_data={
                        '$push': {f'{CurrencyFields.CURRENCIES}.$.{CurrencyFields.DENOMINATIONS}': {
                            CommonFields.NAME: new_name,
                            CurrencyFields.VALUE: value}
                        }
                    }
                )
            await setup_view(self.calling_view, interaction)
            await interaction.response.edit_message(view=self.calling_view)
        except Exception as e:
            await log_exception(e, interaction)


class ForbiddenRolesModal(LocaleModal):
    def __init__(self, current_list, locale=None):
        locale = locale or DEFAULT_LOCALE
        self._locale = locale
        super().__init__(
            title=t(locale, 'config-modal-title-forbidden-roles')[:DiscordLimits.MODAL_TITLE],
            timeout=600
        )
        self.names_text_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            placeholder=t(
                locale, 'config-modal-placeholder-names'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=', '.join(current_list),
            custom_id='names_text_input',
            required=False
        )
        self.names_label = discord.ui.Label(
            text=t(locale, 'config-modal-label-names')[:DiscordLimits.LABEL_LABEL],
            component=self.names_text_input
        )
        self.add_item(self.names_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            locale = self._locale
            bot = interaction.client
            names = []
            for name in self.names_text_input.value.strip().split(','):
                names.append(name.lower().strip())

            await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.FORBIDDEN_ROLES,
                query={CommonFields.ID: interaction.guild_id},
                update_data={'$set': {ConfigFields.FORBIDDEN_ROLES: names}}
            )
            await interaction.response.send_message(
                t(locale, 'config-msg-forbidden-roles-updated'), ephemeral=True
            )
        except Exception as e:
            await log_exception(e, interaction)


class PlayerBoardPurgeModal(LocaleModal):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'config-modal-title-purge-player-board')[:DiscordLimits.MODAL_TITLE],
            timeout=600
        )
        self.calling_view = calling_view
        self.age_text_input = discord.ui.TextInput(
            custom_id='age_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-age'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER]
        )
        self.age_label = discord.ui.Label(
            text=t(locale, 'config-modal-label-age')[:DiscordLimits.LABEL_LABEL],
            component=self.age_text_input
        )
        self.add_item(self.age_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            locale = self._locale
            bot = interaction.client
            age = int(self.age_text_input.value)

            current_datetime = datetime.now(timezone.utc)
            cutoff_date = current_datetime - timedelta(days=age)

            await delete_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.PLAYER_BOARD,
                search_filter={QuestFields.GUILD_ID: interaction.guild_id, 'timestamp': {'$lt': cutoff_date}},
                is_single=False,
                cache_id=interaction.guild_id
            )

            config_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.PLAYER_BOARD_CHANNEL,
                query={CommonFields.ID: interaction.guild_id}
            )
            channel_id = strip_id(config_query[ConfigFields.PLAYER_BOARD_CHANNEL])
            channel = interaction.guild.get_channel(channel_id)
            await channel.purge(before=cutoff_date)

            await interaction.response.send_message(
                t(locale, 'config-msg-posts-purged', days=str(age)),
                ephemeral=True,
                delete_after=10
            )
        except Exception as e:
            await log_exception(e, interaction)


class SavedRewardsModal(RewardFieldsModal):
    """
    Base for the forms that edit a reward the server pays automatically. The calling view supplies the server's
    progression and currency configuration; subclasses say where the reward is stored.
    """

    TITLE_ID = None
    SOURCE = None

    def __init__(self, calling_view, values=None):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        super().__init__(title=t(locale, self.TITLE_ID)[:DiscordLimits.MODAL_TITLE], timeout=900)
        self._locale = locale
        self.calling_view = calling_view

        config = getattr(calling_view, 'progression_config', None) or {}
        currency_config = getattr(calling_view, 'currency_config', None)
        if values is None:
            payload = payload_from_document(self.saved_rewards())
            values = {
                self.FIELD_PROGRESSION: format_progression_field(config, self.SOURCE, payload.tracks),
                self.FIELD_CURRENCY: format_currency_field(payload.currency, currency_config),
                self.FIELD_ITEMS: format_items_field(payload.items)
            }
        self.build_reward_fields(
            locale, values,
            show_progression=bool(awardable_tracks(config, self.SOURCE)),
            show_currency=bool((currency_config or {}).get(CurrencyFields.CURRENCIES)),
            placeholders=reward_placeholders(locale, config, currency_config, self.SOURCE)
        )

    def saved_rewards(self):
        raise NotImplementedError

    async def save_rewards(self, bot, guild_id, document):
        raise NotImplementedError

    def copy_with_input(self):
        return type(self)(self.calling_view, values=self.reward_values())

    async def handle(self, interaction: discord.Interaction):
        bot = interaction.client
        guild_id = interaction.guild_id
        config = await get_progression_config(bot, guild_id)
        currency_config = await get_cached_data(
            bot=bot, mongo_database=bot.gdb, collection_name=DatabaseCollections.CURRENCY,
            query={CommonFields.ID: guild_id}
        )
        values = self.reward_values()
        payload = parse_reward_input(
            values.get(self.FIELD_PROGRESSION), values.get(self.FIELD_CURRENCY), values.get(self.FIELD_ITEMS),
            config, currency_config, self.SOURCE
        )
        await self.save_rewards(bot, guild_id, payload.to_document())
        await self.announce_moved(interaction, payload.moved)
        await setup_view(self.calling_view, interaction)
        return self.calling_view


class GMRewardsModal(SavedRewardsModal):
    TITLE_ID = 'config-modal-title-gm-rewards'
    SOURCE = AwardSource.QUEST

    def saved_rewards(self):
        return self.calling_view.current_rewards

    async def save_rewards(self, bot, guild_id, document):
        await update_cached_data(
            bot=bot,
            mongo_database=bot.gdb,
            collection_name=DatabaseCollections.GM_REWARDS,
            query={CommonFields.ID: guild_id},
            update_data={'$set': document}
        )


class ConfigShopDetailsModal(LocaleModal):
    def __init__(self, calling_view, existing_shop_data=None, existing_channel_id=None,
                 channel_type='text', parent_forum_id=None, preselected_channel=None):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'config-modal-title-shop-details')[:DiscordLimits.MODAL_TITLE],
            timeout=600
        )
        self.calling_view = calling_view
        self.existing_channel_id = existing_channel_id
        self.channel_type = channel_type
        self.parent_forum_id = parent_forum_id
        self.preselected_channel = preselected_channel

        self.shop_channel_select = None

        name_default = existing_shop_data.get(ShopFields.SHOP_NAME, '') if existing_shop_data else ''
        keeper_default = existing_shop_data.get(ShopFields.SHOP_KEEPER, '') if existing_shop_data else ''
        description_default = existing_shop_data.get(ShopFields.SHOP_DESCRIPTION, '') if existing_shop_data else ''
        image_default = existing_shop_data.get(ShopFields.SHOP_IMAGE, '') if existing_shop_data else ''

        if not self.existing_channel_id and not self.preselected_channel:
            self.shop_channel_select = discord.ui.ChannelSelect(
                channel_types=[discord.ChannelType.text],
                placeholder=t(
                    locale, 'config-modal-placeholder-shop-channel'
                )[:DiscordLimits.SELECT_PLACEHOLDER],
                custom_id='shop_channel_select',
                required=True
            )
            self.channel_label = Label(
                text=t(
                    locale, 'config-modal-label-shop-channel'
                )[:DiscordLimits.LABEL_LABEL],
                component=self.shop_channel_select
            )
            self.add_item(self.channel_label)
        self.shop_name_text_input = discord.ui.TextInput(
            custom_id='shop_name_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-shop-name'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=name_default,
            required=True,
            max_length=DisplayLimits.SHOP_NAME
        )
        self.shop_name_label = discord.ui.Label(
            text=t(
                locale, 'config-modal-label-shop-name'
            )[:DiscordLimits.LABEL_LABEL],
            component=self.shop_name_text_input
        )
        self.shop_keeper_text_input = discord.ui.TextInput(
            custom_id='shop_keeper_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-shopkeeper-name'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=keeper_default,
            required=False,
            max_length=DisplayLimits.SHOPKEEPER_NAME
        )
        self.shop_keeper_label = discord.ui.Label(
            text=t(
                locale, 'config-modal-label-shopkeeper-name'
            )[:DiscordLimits.LABEL_LABEL],
            component=self.shop_keeper_text_input
        )
        self.shop_description_text_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            custom_id='shop_description_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-shop-description'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=description_default,
            required=False
        )
        self.shop_description_label = discord.ui.Label(
            text=t(
                locale, 'config-modal-label-shop-description'
            )[:DiscordLimits.LABEL_LABEL],
            component=self.shop_description_text_input
        )
        self.shop_image_text_input = discord.ui.TextInput(
            custom_id='shop_image_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-shop-image-url'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=image_default,
            required=False
        )
        self.shop_image_label = discord.ui.Label(
            text=t(
                locale, 'config-modal-label-shop-image-url'
            )[:DiscordLimits.LABEL_LABEL],
            component=self.shop_image_text_input
        )
        self.add_item(self.shop_name_label)
        self.add_item(self.shop_keeper_label)
        self.add_item(self.shop_description_label)
        self.add_item(self.shop_image_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            locale = self._locale
            bot = interaction.client
            guild_id = interaction.guild_id

            if self.existing_channel_id:
                channel_id = self.existing_channel_id
            elif self.preselected_channel:
                channel_id = str(self.preselected_channel.id)
            else:
                if not self.shop_channel_select or not self.shop_channel_select.values:
                    raise UserFeedbackError(
                        t(locale, 'config-error-no-channel-selected'),
                        message_id='config-error-no-channel-selected'
                    )
                channel_id = str(self.shop_channel_select.values[0].id)

            if not self.existing_channel_id:
                query = await get_cached_data(
                    bot=bot,
                    mongo_database=bot.gdb,
                    collection_name=DatabaseCollections.SHOPS,
                    query={CommonFields.ID: guild_id}
                )
                if query and channel_id in query.get(ShopFields.SHOP_CHANNELS, {}):
                    raise UserFeedbackError(
                        t(locale, 'config-error-shop-already-in-channel'),
                        message_id='config-error-shop-already-in-channel'
                    )

            details = {
                ShopFields.SHOP_NAME: self.shop_name_text_input.value,
                ShopFields.SHOP_KEEPER: self.shop_keeper_text_input.value,
                ShopFields.SHOP_DESCRIPTION: self.shop_description_text_input.value,
                ShopFields.SHOP_IMAGE: self.shop_image_text_input.value
            }

            if self.existing_channel_id:
                existing_query = await get_cached_data(
                    bot=bot,
                    mongo_database=bot.gdb,
                    collection_name=DatabaseCollections.SHOPS,
                    query={CommonFields.ID: guild_id}
                )
                existing_shop_data = (existing_query or {}).get(ShopFields.SHOP_CHANNELS, {}).get(channel_id)
                if not existing_shop_data:
                    raise UserFeedbackError(message_id='config-error-shop-data-not-found')
                shop_data = {**existing_shop_data, **details}
                shop_data.setdefault(ShopFields.SHOP_STOCK, [])
            else:
                shop_data = {**details, ShopFields.SHOP_STOCK: [], ShopFields.CHANNEL_TYPE: self.channel_type}
                if self.channel_type == ShopChannelType.FORUM_THREAD.value and self.parent_forum_id:
                    shop_data[ShopFields.PARENT_FORUM_ID] = self.parent_forum_id

            await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.SHOPS,
                query={CommonFields.ID: guild_id},
                update_data={'$set': {f'{ShopFields.SHOP_CHANNELS}.{channel_id}': shop_data}}
            )

            if hasattr(self.calling_view, 'update_details'):
                self.calling_view.update_details(shop_data)
                self.calling_view.build_view()
                await interaction.response.edit_message(view=self.calling_view)
            else:
                from ReQuest.ui.config.views import ConfigShopsView
                shops_view = ConfigShopsView()
                await setup_view(shops_view, interaction)
                await interaction.response.edit_message(view=shops_view)
        except Exception as e:
            await log_exception(e, interaction)


def build_shop_header_view(shop_data: dict, locale=None) -> LayoutView:
    """
    Builds a static LayoutView displaying shop header information.

    :param shop_data: The shop configuration data
    :param locale: The locale to use for translations
    :return: A LayoutView with the shop header
    """
    locale = locale or DEFAULT_LOCALE
    view = LayoutView(timeout=None)
    container = Container()
    header_items = []

    if shop_name := shop_data.get(ShopFields.SHOP_NAME):
        header_items.append(TextDisplay(f'# {shop_name}'))
    if shop_keeper := shop_data.get(ShopFields.SHOP_KEEPER):
        header_items.append(TextDisplay(t(locale, 'config-label-shopkeeper', name=shop_keeper)))
    if shop_description := shop_data.get(ShopFields.SHOP_DESCRIPTION):
        header_items.append(TextDisplay(f'*{shop_description}*'))

    if shop_image := shop_data.get(ShopFields.SHOP_IMAGE):
        thumbnail = Thumbnail(media=shop_image)
        shop_header = Section(accessory=thumbnail)
        for item in header_items:
            shop_header.add_item(item)
        container.add_item(shop_header)
    else:
        for item in header_items:
            container.add_item(item)

    container.add_item(Separator())
    container.add_item(TextDisplay(t(locale, 'config-msg-use-shop-command')))

    view.add_item(container)
    return view


class ForumThreadShopModal(LocaleModal):
    """Modal for creating a shop in a new forum thread."""
    def __init__(self, calling_view, forum_channel):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'config-modal-title-forum-thread-shop')[:DiscordLimits.MODAL_TITLE],
            timeout=600
        )
        self.calling_view = calling_view
        self.forum_channel = forum_channel

        self.thread_name_input = discord.ui.TextInput(
            custom_id='thread_name_input',
            placeholder=t(
                locale, 'config-modal-placeholder-thread-name'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            required=True
        )
        self.thread_name_label = discord.ui.Label(
            text=t(
                locale, 'config-modal-label-thread-name'
            )[:DiscordLimits.LABEL_LABEL],
            component=self.thread_name_input
        )
        self.shop_name_input = discord.ui.TextInput(
            custom_id='shop_name_input',
            placeholder=t(
                locale, 'config-modal-placeholder-shop-name'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            required=True,
            max_length=DisplayLimits.SHOP_NAME
        )
        self.shop_name_label = discord.ui.Label(
            text=t(
                locale, 'config-modal-label-shop-name'
            )[:DiscordLimits.LABEL_LABEL],
            component=self.shop_name_input
        )
        self.shop_keeper_input = discord.ui.TextInput(
            custom_id='shop_keeper_input',
            placeholder=t(
                locale, 'config-modal-placeholder-shopkeeper-name'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            required=False,
            max_length=DisplayLimits.SHOPKEEPER_NAME
        )
        self.shop_keeper_label = discord.ui.Label(
            text=t(
                locale, 'config-modal-label-shopkeeper-name'
            )[:DiscordLimits.LABEL_LABEL],
            component=self.shop_keeper_input
        )
        self.shop_description_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            custom_id='shop_description_input',
            placeholder=t(
                locale, 'config-modal-placeholder-shop-description'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            required=False
        )
        self.shop_description_label = discord.ui.Label(
            text=t(
                locale, 'config-modal-label-shop-description'
            )[:DiscordLimits.LABEL_LABEL],
            component=self.shop_description_input
        )
        self.shop_image_input = discord.ui.TextInput(
            custom_id='shop_image_input',
            placeholder=t(
                locale, 'config-modal-placeholder-shop-image-url'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            required=False
        )
        self.shop_image_label = discord.ui.Label(
            text=t(
                locale, 'config-modal-label-shop-image-url'
            )[:DiscordLimits.LABEL_LABEL],
            component=self.shop_image_input
        )

        self.add_item(self.thread_name_label)
        self.add_item(self.shop_name_label)
        self.add_item(self.shop_keeper_label)
        self.add_item(self.shop_description_label)
        self.add_item(self.shop_image_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            locale = self._locale
            bot = interaction.client
            guild_id = interaction.guild_id

            forum = interaction.guild.get_channel(self.forum_channel.id)
            if not forum:
                raise UserFeedbackError(
                    t(locale, 'config-error-forum-not-found'),
                    message_id='config-error-forum-not-found'
                )

            thread_name = self.thread_name_input.value
            shop_data = {
                ShopFields.SHOP_NAME: self.shop_name_input.value,
                ShopFields.SHOP_KEEPER: self.shop_keeper_input.value,
                ShopFields.SHOP_DESCRIPTION: self.shop_description_input.value,
                ShopFields.SHOP_IMAGE: self.shop_image_input.value,
                ShopFields.SHOP_STOCK: [],
                ShopFields.CHANNEL_TYPE: ShopChannelType.FORUM_THREAD.value,
                ShopFields.PARENT_FORUM_ID: str(self.forum_channel.id)
            }

            header_view = build_shop_header_view(shop_data, locale=locale)

            thread_with_message = await forum.create_thread(
                name=thread_name,
                view=header_view
            )

            thread = thread_with_message.thread
            channel_id = str(thread.id)

            query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.SHOPS,
                query={CommonFields.ID: guild_id}
            )
            if query and channel_id in query.get(ShopFields.SHOP_CHANNELS, {}):
                raise UserFeedbackError(
                    t(locale, 'config-error-shop-already-in-thread'),
                    message_id='config-error-shop-already-in-thread'
                )

            await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.SHOPS,
                query={CommonFields.ID: guild_id},
                update_data={'$set': {f'{ShopFields.SHOP_CHANNELS}.{channel_id}': shop_data}}
            )

            from ReQuest.ui.config.views import ConfigShopsView
            new_view = ConfigShopsView()
            await setup_view(new_view, interaction)
            await interaction.response.edit_message(view=new_view)

        except Exception as e:
            await log_exception(e, interaction)


class ConfigShopJSONModal(LocaleModal):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'config-modal-title-add-shop-json')[:DiscordLimits.MODAL_TITLE],
            timeout=600
        )
        self.calling_view = calling_view

        self.shop_channel_select = discord.ui.ChannelSelect(
            channel_types=[discord.ChannelType.text],
            placeholder=t(
                locale, 'config-modal-placeholder-shop-channel'
            )[:DiscordLimits.SELECT_PLACEHOLDER],
            custom_id='shop_channel_select'
        )
        self.shop_json_file_upload = discord.ui.FileUpload(
            custom_id='shop_json_file_upload'
        )
        self.select_label = Label(
            text=t(locale, 'config-modal-label-shop-channel')[:DiscordLimits.LABEL_LABEL],
            component=self.shop_channel_select
        )
        self.upload_label = Label(
            text=t(locale, 'config-modal-label-upload-json')[:DiscordLimits.LABEL_LABEL],
            component=self.shop_json_file_upload
        )
        self.add_item(self.select_label)
        self.add_item(self.upload_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            locale = self._locale
            bot = interaction.client
            guild_id = interaction.guild_id
            channel_id = str(self.shop_channel_select.values[0].id)

            query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.SHOPS,
                query={CommonFields.ID: guild_id}
            )
            if query and channel_id in query.get(ShopFields.SHOP_CHANNELS, {}):
                raise UserFeedbackError(
                    t(locale, 'config-error-shop-already-in-channel'),
                    message_id='config-error-shop-already-in-channel'
                )

            if not self.shop_json_file_upload.values:
                raise UserFeedbackError(
                    t(locale, 'config-error-no-json-uploaded'),
                    message_id='config-error-no-json-uploaded'
                )

            uploaded_file = self.shop_json_file_upload.values[0]
            if not uploaded_file.filename.endswith('.json'):
                raise UserFeedbackError(
                    t(locale, 'config-error-file-must-be-json'),
                    message_id='config-error-file-must-be-json'
                )

            file_bytes = await uploaded_file.read()

            file_content = file_bytes.decode('utf-8')

            try:
                shop_data = json.loads(file_content)
            except json.JSONDecodeError as jde:
                raise UserFeedbackError(
                    message_id='config-error-invalid-json',
                    error=str(jde)
                )

            try:
                validate(instance=shop_data, schema=SHOP_SCHEMA)
            except jsonschema.exceptions.ValidationError as ve:
                raise UserFeedbackError(
                    message_id='config-error-json-validation-failed',
                    error=str(ve)
                )

            await validate_shop_costs(bot, guild_id, shop_data[ShopFields.SHOP_STOCK])

            await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.SHOPS,
                query={CommonFields.ID: guild_id},
                update_data={'$set': {f'{ShopFields.SHOP_CHANNELS}.{channel_id}': shop_data}}
            )

            shop_stock = shop_data.get(ShopFields.SHOP_STOCK, [])
            for item in shop_stock:
                max_stock = item.get(ShopFields.MAX_STOCK)
                if max_stock is not None:
                    item_name = item.get(CommonFields.NAME)
                    await initialize_item_stock(bot, guild_id, channel_id, item_name, max_stock, max_stock)

            await setup_view(self.calling_view, interaction)
            await interaction.response.edit_message(view=self.calling_view)
        except Exception as e:
            await log_exception(e, interaction)


class ShopItemModal(LocaleModal):
    def __init__(self, calling_view, existing_item=None):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'config-modal-title-shop-item')[:DiscordLimits.MODAL_TITLE],
            timeout=600
        )
        self.calling_view = calling_view
        self.existing_item_name = existing_item.get(CommonFields.NAME) if existing_item else None

        name_default = existing_item.get(CommonFields.NAME, '') if existing_item else ''
        description_default = existing_item.get('description', '') if existing_item else ''
        quantity_default = str(existing_item.get(CommonFields.QUANTITY, '1')) if existing_item else '1'

        costs_default = ''
        if existing_item and ShopFields.COSTS in existing_item:
            lines = []
            for option in existing_item[ShopFields.COSTS]:
                components = [f'{amount} {currency}' for currency, amount in option.items()]
                lines.append(' + '.join(components))
            costs_default = '\n'.join(lines)

        self.item_name_text_input = discord.ui.TextInput(
            custom_id='item_name_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-item-name'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=name_default,
            max_length=DisplayLimits.ITEM_NAME
        )
        self.item_name_label = discord.ui.Label(
            text=t(
                locale, 'config-modal-label-item-name'
            )[:DiscordLimits.LABEL_LABEL],
            component=self.item_name_text_input
        )
        self.item_description_text_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            custom_id='item_description_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-item-description'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=description_default,
            required=False
        )
        self.item_description_label = discord.ui.Label(
            text=t(
                locale, 'config-modal-label-item-description'
            )[:DiscordLimits.LABEL_LABEL],
            component=self.item_description_text_input
        )
        self.item_quantity_text_input = discord.ui.TextInput(
            custom_id='item_quantity_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-item-quantity'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=quantity_default,
            required=False
        )
        self.item_quantity_label = discord.ui.Label(
            text=t(
                locale, 'config-modal-label-item-quantity'
            )[:DiscordLimits.LABEL_LABEL],
            component=self.item_quantity_text_input
        )
        self.item_cost_text_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            custom_id='item_cost_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-item-costs'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=costs_default,
            required=False
        )
        self.item_cost_label = discord.ui.Label(
            text=t(
                locale, 'config-modal-label-item-costs'
            )[:DiscordLimits.LABEL_LABEL],
            component=self.item_cost_text_input
        )
        self.add_item(self.item_name_label)
        self.add_item(self.item_description_label)
        self.add_item(self.item_quantity_label)
        self.add_item(self.item_cost_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            locale = self._locale
            bot = interaction.client
            guild_id = interaction.guild_id
            view = self.calling_view
            channel_id = view.channel_id

            quantity_str = self.item_quantity_text_input.value.strip()
            try:
                quantity = int(quantity_str)
                if quantity < 1:
                    raise ValueError
            except ValueError:
                raise UserFeedbackError(
                    t(locale, 'config-error-item-quantity-positive'),
                    message_id='config-error-item-quantity-positive'
                )

            cost_string = self.item_cost_text_input.value
            parsed_costs = []

            if cost_string.strip():
                options = cost_string.strip().split('\n')
                for option in options:
                    if not option.strip():
                        continue
                    current_options = {}
                    components = option.split('+')
                    for component in components:
                        parts = component.strip().split(' ', 1)
                        if len(parts) < 2:
                            raise UserFeedbackError(
                                message_id='config-error-cost-format-invalid',
                                option=option
                            )

                        amount_string = parts[0]
                        currency_name = parts[1]

                        try:
                            amount = parse_decimal(amount_string)
                            if amount <= 0:
                                raise ValueError
                        except ValueError:
                            raise UserFeedbackError(
                                message_id='config-error-cost-amount-invalid',
                                amount=amount_string,
                                currency=currency_name
                            )
                        if amount > DisplayLimits.MAX_CURRENCY_AMOUNT:
                            raise UserFeedbackError(
                                message_id='config-error-amount-exceeds-maximum',
                                max=str(DisplayLimits.MAX_CURRENCY_AMOUNT)
                            )

                        currency_config = await get_cached_data(
                            bot=bot,
                            mongo_database=bot.gdb,
                            collection_name=DatabaseCollections.CURRENCY,
                            query={CommonFields.ID: guild_id}
                        )
                        found_name, _ = find_currency_or_denomination(currency_config, currency_name)

                        if not found_name:
                            raise UserFeedbackError(
                                message_id='config-error-unknown-currency',
                                currency=currency_name
                            )

                        current_options[found_name.lower()] = amount

                    if current_options:
                        parsed_costs.append(current_options)

            new_item = {
                CommonFields.NAME: self.item_name_text_input.value,
                'description': self.item_description_text_input.value,
                CommonFields.QUANTITY: int(self.item_quantity_text_input.value),
                ShopFields.COSTS: parsed_costs
            }

            shop_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.SHOPS,
                query={CommonFields.ID: guild_id}
            )
            shop_data = (shop_query or {}).get(ShopFields.SHOP_CHANNELS, {}).get(channel_id)
            if not shop_data:
                raise UserFeedbackError(message_id='config-error-shop-data-not-found')
            shop_stock = shop_data.setdefault(ShopFields.SHOP_STOCK, [])

            if self.existing_item_name:
                new_stock = []
                found = False
                for item in shop_stock:
                    if item.get(CommonFields.NAME) == self.existing_item_name:
                        new_item = {**item, **new_item}
                        new_stock.append(new_item)
                        found = True
                    else:
                        if item.get(CommonFields.NAME, '').lower() == new_item[CommonFields.NAME].lower():
                            raise UserFeedbackError(
                                message_id='config-error-item-already-exists',
                                itemName=new_item[CommonFields.NAME]
                            )
                        new_stock.append(item)
                if not found:
                    raise UserFeedbackError(message_id='config-error-item-not-found-in-stock')
                shop_data[ShopFields.SHOP_STOCK] = new_stock
            else:
                for item in shop_stock:
                    if item.get(CommonFields.NAME).lower() == new_item[CommonFields.NAME].lower():
                        raise UserFeedbackError(
                            message_id='config-error-item-already-exists',
                            itemName=new_item[CommonFields.NAME]
                        )
                shop_data[ShopFields.SHOP_STOCK].append(new_item)

            await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.SHOPS,
                query={CommonFields.ID: guild_id},
                update_data={'$set': {f'{ShopFields.SHOP_CHANNELS}.{channel_id}': shop_data}}
            )

            if self.existing_item_name and self.existing_item_name != new_item[CommonFields.NAME]:
                await rename_item_stock(bot, guild_id, channel_id, self.existing_item_name, new_item[CommonFields.NAME])

            self.calling_view.update_stock(shop_data[ShopFields.SHOP_STOCK])
            self.calling_view.build_view()
            await interaction.response.edit_message(view=self.calling_view)
        except Exception as e:
            await log_exception(e, interaction)


class ConfigUpdateShopJSONModal(LocaleModal):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'config-modal-title-update-shop-json')[:DiscordLimits.MODAL_TITLE],
            timeout=600
        )
        self.calling_view = calling_view

        self.shop_json_file_upload = discord.ui.FileUpload(
            max_values=1,
            custom_id='shop_json_file_upload',
            required=True
        )
        self.upload_label = Label(
            text=t(locale, 'config-modal-label-upload-new-json')[:DiscordLimits.LABEL_LABEL],
            component=self.shop_json_file_upload
        )
        self.add_item(self.upload_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            locale = self._locale
            bot = interaction.client
            guild_id = interaction.guild_id
            channel_id = self.calling_view.selected_channel_id

            if not self.shop_json_file_upload.values:
                raise UserFeedbackError(
                    t(locale, 'config-error-no-file-uploaded'),
                    message_id='config-error-no-file-uploaded'
                )

            uploaded_file = self.shop_json_file_upload.values[0]
            if not uploaded_file.filename.endswith('.json'):
                raise UserFeedbackError(
                    t(locale, 'config-error-file-must-be-json-ext'),
                    message_id='config-error-file-must-be-json-ext'
                )

            file_bytes = await uploaded_file.read()
            file_content = file_bytes.decode('utf-8')

            try:
                shop_data = json.loads(file_content)
            except json.JSONDecodeError as jde:
                raise UserFeedbackError(
                    message_id='config-error-invalid-json',
                    error=str(jde)
                )

            try:
                validate(instance=shop_data, schema=SHOP_SCHEMA)
            except jsonschema.exceptions.ValidationError as err:
                raise UserFeedbackError(
                    message_id='config-error-json-validation-message',
                    error=err.message
                )

            await validate_shop_costs(bot, guild_id, shop_data[ShopFields.SHOP_STOCK])

            await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.SHOPS,
                query={CommonFields.ID: guild_id},
                update_data={'$set': {f'{ShopFields.SHOP_CHANNELS}.{channel_id}': shop_data}}
            )

            shop_stock = shop_data.get(ShopFields.SHOP_STOCK, [])
            for item in shop_stock:
                max_stock = item.get(ShopFields.MAX_STOCK)
                if max_stock is not None:
                    item_name = item.get(CommonFields.NAME)
                    existing_stock = await get_item_stock(bot, guild_id, channel_id, item_name)
                    if existing_stock is None or ShopFields.AVAILABLE not in existing_stock:
                        await initialize_item_stock(bot, guild_id, channel_id, item_name, max_stock, max_stock)

            if hasattr(self.calling_view, 'update_details'):
                self.calling_view.update_details(shop_data)
                self.calling_view.build_view()
                await interaction.response.edit_message(view=self.calling_view)
        except Exception as e:
            await log_exception(e, interaction)


class NewCharacterShopItemModal(LocaleModal):
    def __init__(self, calling_view, inventory_type, existing_item=None):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'config-modal-title-new-char-item')[:DiscordLimits.MODAL_TITLE],
            timeout=600
        )
        self.calling_view = calling_view
        self.inventory_type = inventory_type
        self.existing_item_name = existing_item.get(CommonFields.NAME) if existing_item else None

        name_default = existing_item.get(CommonFields.NAME, '') if existing_item else ''
        description_default = existing_item.get('description', '') if existing_item else ''
        quantity_default = str(existing_item.get(CommonFields.QUANTITY, '1')) if existing_item else '1'

        costs_default = ''
        if existing_item and ShopFields.COSTS in existing_item:
            lines = []
            for option in existing_item[ShopFields.COSTS]:
                components = [f'{amount} {currency}' for currency, amount in option.items()]
                lines.append(' + '.join(components))
            costs_default = '\n'.join(lines)

        self.item_name_text_input = discord.ui.TextInput(
            custom_id='item_name_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-item-name'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=name_default,
            max_length=DisplayLimits.ITEM_NAME
        )
        self.item_name_label = discord.ui.Label(
            text=t(
                locale, 'config-modal-label-item-name'
            )[:DiscordLimits.LABEL_LABEL],
            component=self.item_name_text_input
        )
        self.add_item(self.item_name_label)

        self.item_description_text_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            custom_id='item_description_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-item-description'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=description_default,
            required=False
        )
        self.item_description_label = discord.ui.Label(
            text=t(
                locale, 'config-modal-label-item-description'
            )[:DiscordLimits.LABEL_LABEL],
            component=self.item_description_text_input
        )
        self.add_item(self.item_description_label)

        self.item_quantity_text_input = discord.ui.TextInput(
            custom_id='item_quantity_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-item-quantity-selection'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=quantity_default,
            required=False
        )
        self.item_quantity_label = discord.ui.Label(
            text=t(
                locale, 'config-modal-label-item-quantity'
            )[:DiscordLimits.LABEL_LABEL],
            component=self.item_quantity_text_input
        )
        self.add_item(self.item_quantity_label)

        if inventory_type == 'purchase':
            self.item_cost_text_input = discord.ui.TextInput(
                custom_id='item_cost_text_input',
                placeholder=t(
                    locale, 'config-modal-placeholder-item-costs'
                )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
                style=discord.TextStyle.paragraph,
                default=costs_default,
                required=False
            )
            self.item_cost_label = discord.ui.Label(
                text=t(
                    locale, 'config-modal-label-item-cost'
                )[:DiscordLimits.LABEL_LABEL],
                component=self.item_cost_text_input
            )
            self.add_item(self.item_cost_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            locale = self._locale
            bot = interaction.client
            guild_id = interaction.guild_id

            quantity_string = self.item_quantity_text_input.value
            if not quantity_string.isdigit() or int(quantity_string) < 1:
                raise UserFeedbackError(
                    t(locale, 'config-error-item-quantity-positive'),
                    message_id='config-error-item-quantity-positive'
                )

            parsed_costs = []
            if self.inventory_type == 'purchase':
                cost_string = self.item_cost_text_input.value

                if cost_string.strip():
                    options = cost_string.strip().split('\n')
                    for option in options:
                        if not option.strip():
                            continue
                        current_option_dict = {}
                        components = option.split('+')
                        for component in components:
                            parts = component.strip().split(' ', 1)
                            if len(parts) < 2:
                                raise UserFeedbackError(
                                    message_id='config-error-cost-format-short',
                                    component=component.strip()
                                )

                            amount_str = parts[0]
                            currency_name = parts[1]

                            try:
                                amount = parse_decimal(amount_str)
                                if amount <= 0:
                                    raise ValueError
                            except ValueError:
                                raise UserFeedbackError(
                                    message_id='config-error-amount-invalid-short',
                                    amount=amount_str,
                                    currency=currency_name
                                )
                            if amount > DisplayLimits.MAX_CURRENCY_AMOUNT:
                                raise UserFeedbackError(
                                    message_id='config-error-amount-exceeds-maximum',
                                    max=str(DisplayLimits.MAX_CURRENCY_AMOUNT)
                                )

                            currency_config = await get_cached_data(
                                bot=bot,
                                mongo_database=bot.gdb,
                                collection_name=DatabaseCollections.CURRENCY,
                                query={CommonFields.ID: guild_id}
                            )
                            found_name, _ = find_currency_or_denomination(currency_config, currency_name)

                            if not found_name:
                                raise UserFeedbackError(
                                    message_id='config-error-unknown-currency',
                                    currency=currency_name
                                )

                            current_option_dict[found_name.lower()] = amount

                        if current_option_dict:
                            parsed_costs.append(current_option_dict)

            new_item = {
                CommonFields.NAME: self.item_name_text_input.value,
                'description': self.item_description_text_input.value,
                CommonFields.QUANTITY: int(self.item_quantity_text_input.value),
                ShopFields.COSTS: parsed_costs
            }

            query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.NEW_CHARACTER_SHOP,
                query={CommonFields.ID: guild_id}
            )
            shop_stock = query.get(ShopFields.SHOP_STOCK, []) if query else []

            if self.existing_item_name:
                new_stock = []
                found = False
                for item in shop_stock:
                    if item.get(CommonFields.NAME) == self.existing_item_name:
                        new_stock.append(new_item)
                        found = True
                    else:
                        new_stock.append(item)
                if not found:
                    raise UserFeedbackError(message_id='config-error-item-not-found-in-stock')
                shop_stock = new_stock
            else:
                for item in shop_stock:
                    if item.get(CommonFields.NAME).lower() == new_item[CommonFields.NAME].lower():
                        raise UserFeedbackError(
                            message_id='config-error-item-exists-new-char',
                            itemName=new_item[CommonFields.NAME]
                        )
                shop_stock.append(new_item)

            await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.NEW_CHARACTER_SHOP,
                query={CommonFields.ID: guild_id},
                update_data={'$set': {ShopFields.SHOP_STOCK: shop_stock}}
            )

            self.calling_view.update_stock(shop_stock)
            self.calling_view.build_view()
            await interaction.response.edit_message(view=self.calling_view)
        except Exception as e:
            await log_exception(e, interaction)


class NewCharacterShopJSONModal(LocaleModal):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'config-modal-title-upload-new-char-json')[:DiscordLimits.MODAL_TITLE],
            timeout=600
        )
        self.calling_view = calling_view

        self.shop_json_file_upload = discord.ui.FileUpload(
            custom_id='shop_json_file_upload'
        )
        self.upload_label = Label(
            text=t(locale, 'config-modal-label-upload-json')[:DiscordLimits.LABEL_LABEL],
            component=self.shop_json_file_upload
        )
        self.add_item(self.upload_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            locale = self._locale
            bot = interaction.client
            guild_id = interaction.guild_id

            if not self.shop_json_file_upload.values:
                raise UserFeedbackError(
                    t(locale, 'config-error-no-json-uploaded-short'),
                    message_id='config-error-no-json-uploaded-short'
                )

            uploaded_file = self.shop_json_file_upload.values[0]
            if not uploaded_file.filename.endswith('.json'):
                raise UserFeedbackError(
                    t(locale, 'config-error-file-must-be-json'),
                    message_id='config-error-file-must-be-json'
                )

            file_bytes = await uploaded_file.read()
            file_content = file_bytes.decode('utf-8')

            try:
                shop_data = json.loads(file_content)
            except json.JSONDecodeError as jde:
                raise UserFeedbackError(
                    message_id='config-error-invalid-json',
                    error=str(jde)
                )

            try:
                validate(instance=shop_data, schema=NEW_CHARACTER_SHOP_SCHEMA)
            except jsonschema.exceptions.ValidationError as ve:
                raise UserFeedbackError(
                    message_id='config-error-json-validation-failed',
                    error=str(ve)
                )

            await validate_shop_costs(bot, guild_id, shop_data[ShopFields.SHOP_STOCK])

            await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.NEW_CHARACTER_SHOP,
                query={CommonFields.ID: guild_id},
                update_data={'$set': {ShopFields.SHOP_STOCK: shop_data[ShopFields.SHOP_STOCK]}}
            )

            self.calling_view.update_stock(shop_data[ShopFields.SHOP_STOCK])
            self.calling_view.build_view()
            await interaction.response.edit_message(view=self.calling_view)
        except Exception as e:
            await log_exception(e, interaction)


class ConfigNewCharacterWealthModal(LocaleModal):
    def __init__(self, calling_view, current_amount=None, current_currency=None):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'config-modal-title-set-wealth')[:DiscordLimits.MODAL_TITLE],
            timeout=600
        )
        self.amount_text_input = discord.ui.TextInput(
            custom_id='amount_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-amount'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=current_amount if current_amount is not None else '',
            max_length=13
        )
        self.amount_label = discord.ui.Label(
            text=t(
                locale, 'config-modal-label-amount'
            )[:DiscordLimits.LABEL_LABEL],
            component=self.amount_text_input
        )
        self.currency_name_text_input = discord.ui.TextInput(
            custom_id='currency_name_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-currency-name'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=current_currency or ''
        )
        self.currency_name_label = discord.ui.Label(
            text=t(locale, 'config-modal-label-currency-name')[:DiscordLimits.LABEL_LABEL],
            component=self.currency_name_text_input
        )
        self.calling_view = calling_view
        self.add_item(self.amount_label)
        self.add_item(self.currency_name_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            locale = self._locale
            bot = interaction.client
            guild_id = interaction.guild_id

            try:
                amount = parse_decimal(self.amount_text_input.value)
                if amount < 0:
                    raise ValueError
            except ValueError:
                raise UserFeedbackError(message_id='player-error-enter-valid-number')
            if amount > DisplayLimits.MAX_CURRENCY_AMOUNT:
                raise UserFeedbackError(
                    message_id='config-error-amount-exceeds-maximum',
                    max=str(DisplayLimits.MAX_CURRENCY_AMOUNT)
                )

            if amount <= 0:
                await update_cached_data(
                    bot=bot,
                    mongo_database=bot.gdb,
                    collection_name=DatabaseCollections.INVENTORY_CONFIG,
                    query={CommonFields.ID: guild_id},
                    update_data={'$unset': {ConfigFields.NEW_CHARACTER_WEALTH: ''}}
                )
            else:
                currency_input = self.currency_name_text_input.value.strip()
                currency_config = await get_cached_data(
                    bot=bot,
                    mongo_database=bot.gdb,
                    collection_name=DatabaseCollections.CURRENCY,
                    query={CommonFields.ID: guild_id}
                )

                if not currency_config:
                    raise UserFeedbackError(
                        t(locale, 'config-error-no-currencies-configured'),
                        message_id='config-error-no-currencies-configured'
                    )

                found_name, parent_name = find_currency_or_denomination(currency_config, currency_input)

                if not found_name:
                    raise UserFeedbackError(
                        message_id='config-error-currency-not-found',
                        name=currency_input
                    )

                await update_cached_data(
                    bot=bot,
                    mongo_database=bot.gdb,
                    collection_name=DatabaseCollections.INVENTORY_CONFIG,
                    query={CommonFields.ID: guild_id},
                    update_data={'$set': {ConfigFields.NEW_CHARACTER_WEALTH: {
                        CharacterFields.CURRENCY: found_name, CommonFields.AMOUNT: amount}}}
                )

            await setup_view(self.calling_view, interaction)
            await interaction.response.edit_message(view=self.calling_view)
        except Exception as e:
            await log_exception(e, interaction)


class CreateStaticKitModal(LocaleModal):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'config-modal-title-create-kit')[:DiscordLimits.MODAL_TITLE],
            timeout=600
        )
        self.calling_view = calling_view

        self.kit_name_text_input = discord.ui.TextInput(
            custom_id='kit_name_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-kit-name'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            max_length=50
        )
        self.kit_name_label = discord.ui.Label(
            text=t(locale, 'config-modal-label-kit-name')[:DiscordLimits.LABEL_LABEL],
            component=self.kit_name_text_input
        )
        self.kit_description_text_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            custom_id='kit_description_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-kit-description'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            required=False,
            max_length=200
        )
        self.kit_description_label = discord.ui.Label(
            text=t(locale, 'config-modal-label-description')[:DiscordLimits.LABEL_LABEL],
            component=self.kit_description_text_input
        )
        self.add_item(self.kit_name_label)
        self.add_item(self.kit_description_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            bot = interaction.client
            guild_id = interaction.guild_id
            kit_id = str(shortuuid.uuid()[:8])
            kit_name = self.kit_name_text_input.value.strip()

            kit_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.STATIC_KITS,
                query={CommonFields.ID: guild_id}
            )
            existing_kits = kit_query.get(ConfigFields.KITS, {}) if kit_query else {}
            if existing_kits:
                for kit_data in existing_kits.values():
                    if kit_name.lower() == kit_data[CommonFields.NAME].lower():
                        raise UserFeedbackError(
                            message_id='config-error-kit-name-exists',
                            kitName=titlecase(kit_name)
                        )

            kit_data = {
                CommonFields.NAME: titlecase(kit_name),
                'description': self.kit_description_text_input.value.strip(),
                CommonFields.ITEMS: [],
                CharacterFields.CURRENCY: {}
            }

            await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.STATIC_KITS,
                query={CommonFields.ID: guild_id},
                update_data={'$set': {f'{ConfigFields.KITS}.{kit_id}': kit_data}}
            )

            await setup_view(self.calling_view, interaction)
            await interaction.response.edit_message(view=self.calling_view)
        except Exception as e:
            await log_exception(e, interaction)


def resolve_kit_item_index(items, index, item_name):
    """
    Returns the current position of a kit item that was at ``index`` when the menu was built. Uses ``index`` if the
    item there still has the same name, otherwise the first item with that name.

    :return: The item's index, or None if it is no longer in the kit
    """
    if index is not None and 0 <= index < len(items) and items[index].get(CommonFields.NAME) == item_name:
        return index
    for i, item in enumerate(items):
        if item.get(CommonFields.NAME) == item_name:
            return i
    return None


class StaticKitItemModal(LocaleModal):
    def __init__(self, calling_view, existing_item=None, index=None):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'config-modal-title-kit-item')[:DiscordLimits.MODAL_TITLE],
            timeout=600
        )
        self.calling_view = calling_view
        self.index = index
        self.existing_item_name = existing_item.get(CommonFields.NAME) if existing_item else None

        name_default = existing_item.get(CommonFields.NAME, '') if existing_item else ''
        description_default = existing_item.get('description', '') if existing_item else ''
        quantity_default = str(existing_item.get(CommonFields.QUANTITY, '1')) if existing_item else '1'

        self.item_name_text_input = discord.ui.TextInput(
            custom_id='item_name_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-item-name'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=name_default,
            max_length=DisplayLimits.ITEM_NAME
        )
        self.item_name_label = discord.ui.Label(
            text=t(
                locale, 'config-modal-label-item-name'
            )[:DiscordLimits.LABEL_LABEL],
            component=self.item_name_text_input
        )
        self.description_text_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            custom_id='item_description_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-item-description'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=description_default,
            required=False
        )
        self.description_label = discord.ui.Label(
            text=t(
                locale, 'config-modal-label-item-description'
            )[:DiscordLimits.LABEL_LABEL],
            component=self.description_text_input
        )
        self.item_quantity_text_input = discord.ui.TextInput(
            custom_id='item_quantity_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-kit-item-quantity'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=quantity_default
        )
        self.item_quantity_label = discord.ui.Label(
            text=t(locale, 'config-modal-label-item-quantity')[:DiscordLimits.LABEL_LABEL],
            component=self.item_quantity_text_input
        )
        self.add_item(self.item_name_label)
        self.add_item(self.description_label)
        self.add_item(self.item_quantity_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            if not self.item_quantity_text_input.value.isdigit() or int(self.item_quantity_text_input.value) < 1:
                raise UserFeedbackError(message_id='config-error-item-quantity-positive')

            item_data = {
                CommonFields.NAME: self.item_name_text_input.value,
                'description': self.description_text_input.value,
                CommonFields.QUANTITY: int(self.item_quantity_text_input.value)
            }

            bot = interaction.client
            kit_id = self.calling_view.kit_id

            query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.STATIC_KITS,
                query={CommonFields.ID: interaction.guild_id}
            )
            kits = (query or {}).get(ConfigFields.KITS, {})
            current_kit = kits.get(kit_id)

            if not current_kit:
                raise UserFeedbackError(message_id='config-error-kit-not-found')

            items = current_kit.get(CommonFields.ITEMS, [])

            if self.index is not None:
                edit_index = resolve_kit_item_index(items, self.index, self.existing_item_name)
                if edit_index is None:
                    raise UserFeedbackError(message_id='config-error-kit-item-not-found')
                items[edit_index] = item_data
            else:
                items.append(item_data)

            await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.STATIC_KITS,
                query={CommonFields.ID: interaction.guild_id},
                update_data={'$set': {f'{ConfigFields.KITS}.{kit_id}.{CommonFields.ITEMS}': items}}
            )

            self.calling_view.kit_data[CommonFields.ITEMS] = items
            self.calling_view.items = items
            self.calling_view.build_view()
            await interaction.response.edit_message(view=self.calling_view)
        except Exception as e:
            await log_exception(e, interaction)


def format_kit_currency_input(currency, currency_config):
    """
    Formats a kit's stored currency as editable ``Name: Amount`` lines, one per denomination. Currencies that are no
    longer configured on the server are left out.

    :return: The lines joined into a single string
    """
    lines = []
    for encoded_name, base_amount in currency.items():
        name = decode_mongo_key(encoded_name)
        if not find_currency_or_denomination(currency_config, name)[0]:
            continue
        for denomination, quantity in split_base_amount(base_amount, name, currency_config).items():
            if quantity > 0:
                amount = int(quantity) if quantity % 1 == 0 else round(quantity, 10)
                lines.append(f'{titlecase(denomination)}: {amount}')
    return '\n'.join(lines)


def parse_kit_currency_input(text, currency_config):
    """
    Parses ``Name: Amount`` lines into base currency totals. Lines that share a base currency are added together.

    :return: A dict mapping base currency names to their total amounts
    """
    totals = {}
    for line in text.split('\n'):
        line = line.strip()
        if not line:
            continue
        name, separator, amount_text = line.rpartition(':')
        name = name.strip()
        if not separator or not name:
            raise UserFeedbackError(message_id='config-error-item-format-invalid', item=line)

        denomination_map, base_name = get_denomination_map(currency_config, name)
        if not denomination_map:
            raise UserFeedbackError(message_id='config-error-currency-not-found-short', currency=name)

        try:
            amount = parse_decimal(amount_text)
            if amount <= 0:
                raise ValueError
        except ValueError:
            raise UserFeedbackError(message_id='config-error-currency-amount-positive', currencyName=name)

        totals[base_name] = totals.get(base_name, 0.0) + amount * denomination_map[currency_key(name)]
        if max(amount, totals[base_name]) > DisplayLimits.MAX_CURRENCY_AMOUNT:
            raise UserFeedbackError(
                message_id='config-error-amount-exceeds-maximum',
                max=str(DisplayLimits.MAX_CURRENCY_AMOUNT)
            )

    for base_name, total in totals.items():
        denomination_map, _ = get_denomination_map(currency_config, base_name)
        smallest_name, smallest_value = min(denomination_map.items(), key=lambda x: x[1])
        payable = sum(
            quantity * denomination_map[currency_key(name)]
            for name, quantity in split_base_amount(total, base_name, currency_config).items()
        )
        if not math.isclose(payable, total, rel_tol=1e-12, abs_tol=smallest_value * 1e-6):
            raise UserFeedbackError(
                message_id='config-error-currency-amount-not-payable',
                currencyName=titlecase(base_name),
                denomination=titlecase(smallest_name)
            )

    return totals


class StaticKitCurrencyModal(LocaleModal):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'config-modal-title-kit-currency')[:DiscordLimits.MODAL_TITLE],
            timeout=600
        )
        self.calling_view = calling_view
        self.currency_text_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            custom_id='kit_currency_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-currency-eg'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=format_kit_currency_input(
                calling_view.kit_data.get(CharacterFields.CURRENCY, {}), calling_view.currency_config
            ),
            required=False
        )
        self.currency_label = discord.ui.Label(
            text=t(locale, 'config-modal-label-currency-name-amount')[:DiscordLimits.LABEL_LABEL],
            component=self.currency_text_input
        )
        self.add_item(self.currency_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            bot = interaction.client
            kit_id = self.calling_view.kit_id

            currency_config = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.CURRENCY,
                query={CommonFields.ID: interaction.guild_id}
            )
            if not currency_config:
                raise UserFeedbackError(message_id='config-error-no-currencies-on-server')

            totals = parse_kit_currency_input(self.currency_text_input.value, currency_config)

            query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.STATIC_KITS,
                query={CommonFields.ID: interaction.guild_id}
            )
            current_kit = (query or {}).get(ConfigFields.KITS, {}).get(kit_id)
            if not current_kit:
                raise UserFeedbackError(message_id='config-error-kit-not-found')

            currency = {
                encoded_name: amount
                for encoded_name, amount in current_kit.get(CharacterFields.CURRENCY, {}).items()
                if not find_currency_or_denomination(currency_config, decode_mongo_key(encoded_name))[0]
            }
            currency.update({encode_mongo_key(name): total for name, total in totals.items()})

            await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.STATIC_KITS,
                query={CommonFields.ID: interaction.guild_id},
                update_data={'$set': {f'{ConfigFields.KITS}.{kit_id}.{CharacterFields.CURRENCY}': currency}}
            )

            self.calling_view.kit_data[CharacterFields.CURRENCY] = currency
            self.calling_view.currency_config = currency_config
            self.calling_view.build_view()
            await interaction.response.edit_message(view=self.calling_view)
        except Exception as e:
            await log_exception(e, interaction)


class RoleplaySettingsModal(LocaleModal):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'config-modal-title-rp-settings')[:DiscordLimits.MODAL_TITLE]
        )
        self.calling_view = calling_view
        config = calling_view.config
        mode_config = config.get(RoleplayFields.CONFIG, {})
        self.mode = config.get(RoleplayFields.MODE, 'accrued')

        self.minimum_length_text_input = discord.ui.TextInput(
            placeholder=t(
                locale, 'config-modal-placeholder-min-message-length'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=str(mode_config.get(RoleplayFields.MIN_LENGTH, 0)),
            max_length=4
        )
        self.minimum_length_label = discord.ui.Label(
            text=t(
                locale, 'config-modal-label-min-message-length'
            )[:DiscordLimits.LABEL_LABEL],
            component=self.minimum_length_text_input
        )
        self.add_item(self.minimum_length_label)

        self.cooldown_text_input = discord.ui.TextInput(
            placeholder=t(
                locale, 'config-modal-placeholder-cooldown'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=str(mode_config.get(RoleplayFields.COOLDOWN, 30)),
            max_length=4
        )
        self.cooldown_label = discord.ui.Label(
            text=t(locale, 'config-modal-label-cooldown')[:DiscordLimits.LABEL_LABEL],
            component=self.cooldown_text_input
        )
        self.add_item(self.cooldown_label)

        if self.mode == 'scheduled':
            self.threshold_text_input = discord.ui.TextInput(
                placeholder=t(
                    locale, 'config-modal-placeholder-message-threshold'
                )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
                default=str(mode_config.get(RoleplayFields.THRESHOLD, 20)),
                max_length=4
            )
            self.threshold_label = discord.ui.Label(
                text=t(locale, 'config-modal-label-message-threshold')[:DiscordLimits.LABEL_LABEL],
                component=self.threshold_text_input
            )
            self.add_item(self.threshold_label)

        elif self.mode == 'accrued':
            self.frequency_text_input = discord.ui.TextInput(
                placeholder=t(
                    locale, 'config-modal-placeholder-frequency'
                )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
                default=str(mode_config.get(RoleplayFields.FREQUENCY, 20)),
                max_length=4
            )
            self.frequency_label = discord.ui.Label(
                text=t(locale, 'config-modal-label-frequency')[:DiscordLimits.LABEL_LABEL],
                component=self.frequency_text_input
            )
            self.add_item(self.frequency_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            locale = self._locale
            bot = interaction.client
            new_config = self.calling_view.config.get(RoleplayFields.CONFIG, {})

            try:
                minimum_length = int(self.minimum_length_text_input.value)
                if minimum_length < 0:
                    raise ValueError
            except ValueError:
                raise UserFeedbackError(
                    t(locale, 'config-error-min-length-invalid'),
                    message_id='config-error-min-length-invalid'
                )

            new_config[RoleplayFields.MIN_LENGTH] = minimum_length

            try:
                cooldown_seconds = int(self.cooldown_text_input.value)
                if cooldown_seconds < 0:
                    raise ValueError
            except ValueError:
                raise UserFeedbackError(
                    t(locale, 'config-error-cooldown-invalid'),
                    message_id='config-error-cooldown-invalid'
                )

            new_config[RoleplayFields.COOLDOWN] = cooldown_seconds

            if self.mode == 'scheduled':
                try:
                    threshold = int(self.threshold_text_input.value)
                    if threshold < 1:
                        raise ValueError
                except ValueError:
                    raise UserFeedbackError(
                        t(locale, 'config-error-threshold-invalid'),
                        message_id='config-error-threshold-invalid'
                    )

                new_config[RoleplayFields.THRESHOLD] = threshold

            elif self.mode == 'accrued':
                try:
                    frequency = int(self.frequency_text_input.value)
                    if frequency < 1:
                        raise ValueError
                except ValueError:
                    raise UserFeedbackError(
                        t(locale, 'config-error-frequency-invalid'),
                        message_id='config-error-frequency-invalid'
                    )

                new_config[RoleplayFields.FREQUENCY] = frequency

            await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.ROLEPLAY_CONFIG,
                query={CommonFields.ID: interaction.guild_id},
                update_data={'$set': {RoleplayFields.CONFIG: new_config}}
            )

            await setup_view(self.calling_view, interaction)
            await interaction.response.edit_message(view=self.calling_view)
        except Exception as e:
            await log_exception(e, interaction)


class RoleplayNotificationTimeoutModal(LocaleModal):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'config-modal-title-rp-notification-timeout')[:DiscordLimits.MODAL_TITLE]
        )
        self.calling_view = calling_view
        current_timeout = (calling_view.config or {}).get(
            RoleplayFields.NOTIFICATION_TIMEOUT, RP_NOTIFICATION_DEFAULT_TIMEOUT_SECONDS
        )

        self.timeout_text_input = discord.ui.TextInput(
            placeholder=t(
                locale, 'config-modal-placeholder-rp-notification-timeout'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=str(current_timeout),
            max_length=3
        )
        self.timeout_label = discord.ui.Label(
            text=t(locale, 'config-modal-label-rp-notification-timeout')[:DiscordLimits.LABEL_LABEL],
            component=self.timeout_text_input
        )
        self.add_item(self.timeout_label)

    @staticmethod
    def parse_timeout(value: str) -> int:
        """
        Parses a notification timeout in seconds. Raises ValueError unless the value is an integer from 0 to 999.
        """
        timeout = int(value.strip())
        if not 0 <= timeout <= 999:
            raise ValueError
        return timeout

    async def on_submit(self, interaction: discord.Interaction):
        try:
            locale = self._locale
            bot = interaction.client

            try:
                timeout = self.parse_timeout(self.timeout_text_input.value)
            except ValueError:
                raise UserFeedbackError(
                    t(locale, 'config-error-rp-notification-timeout-invalid'),
                    message_id='config-error-rp-notification-timeout-invalid'
                )

            await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.ROLEPLAY_CONFIG,
                query={CommonFields.ID: interaction.guild_id},
                update_data={'$set': {RoleplayFields.NOTIFICATION_TIMEOUT: timeout}}
            )

            await setup_view(self.calling_view, interaction)
            await interaction.response.edit_message(view=self.calling_view)
        except Exception as e:
            await log_exception(e, interaction)


class RoleplayRewardsModal(SavedRewardsModal):
    TITLE_ID = 'config-modal-title-rp-rewards'
    SOURCE = AwardSource.ROLEPLAY

    def saved_rewards(self):
        return self.calling_view.config.get(RoleplayFields.REWARDS)

    async def save_rewards(self, bot, guild_id, document):
        await update_cached_data(
            bot=bot,
            mongo_database=bot.gdb,
            collection_name=DatabaseCollections.ROLEPLAY_CONFIG,
            query={CommonFields.ID: guild_id},
            update_data={'$set': {RoleplayFields.REWARDS: document}}
        )


class SetItemStockModal(LocaleModal):
    def __init__(self, calling_view, item_name: str, current_max: int | None = None,
                 current_stock: int | None = None, current_increment: int | None = None):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(
                locale, 'config-modal-title-stock-limit', itemName=item_name[:40]
            )[:DiscordLimits.MODAL_TITLE],
            timeout=600
        )
        self.calling_view = calling_view
        self.item_name = item_name

        self.max_stock_text_input = discord.ui.TextInput(
            custom_id='max_stock_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-max-stock'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=str(current_max) if current_max is not None else '',
            required=True
        )
        self.max_stock_label = discord.ui.Label(
            text=t(locale, 'config-modal-label-max-stock')[:DiscordLimits.LABEL_LABEL],
            component=self.max_stock_text_input
        )

        default_current = ''
        if current_stock is not None:
            default_current = str(current_stock)
        elif current_max is not None:
            default_current = str(current_max)

        self.current_stock_text_input = discord.ui.TextInput(
            custom_id='current_stock_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-current-stock'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=default_current,
            required=True
        )
        self.current_stock_label = discord.ui.Label(
            text=t(locale, 'config-modal-label-current-stock')[:DiscordLimits.LABEL_LABEL],
            component=self.current_stock_text_input
        )

        self.increment_text_input = discord.ui.TextInput(
            custom_id='increment_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-restock-increment'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=str(current_increment) if current_increment is not None else '1',
            required=False
        )
        self.increment_label = discord.ui.Label(
            text=t(locale, 'config-modal-label-restock-increment')[:DiscordLimits.LABEL_LABEL],
            component=self.increment_text_input
        )

        self.add_item(self.max_stock_label)
        self.add_item(self.current_stock_label)
        self.add_item(self.increment_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            locale = self._locale
            bot = interaction.client
            guild_id = interaction.guild_id
            channel_id = self.calling_view.channel_id

            max_stock_str = self.max_stock_text_input.value.strip()
            try:
                max_stock = int(max_stock_str)
                if max_stock < 1:
                    raise ValueError
            except ValueError:
                raise UserFeedbackError(
                    t(locale, 'config-error-max-stock-positive'),
                    message_id='config-error-max-stock-positive'
                )

            current_stock_str = self.current_stock_text_input.value.strip()
            try:
                current_stock = int(current_stock_str)
                if current_stock < 0:
                    raise ValueError
            except ValueError:
                raise UserFeedbackError(
                    t(locale, 'config-error-current-stock-non-negative'),
                    message_id='config-error-current-stock-non-negative'
                )

            if current_stock > max_stock:
                raise UserFeedbackError(
                    t(locale, 'config-error-current-exceeds-max'),
                    message_id='config-error-current-exceeds-max'
                )

            increment_amount = 1
            increment_str = self.increment_text_input.value.strip()
            if increment_str:
                try:
                    increment_amount = int(increment_str)
                    if increment_amount < 1:
                        raise ValueError
                except ValueError:
                    raise UserFeedbackError(
                        t(locale, 'config-error-increment-positive'),
                        message_id='config-error-increment-positive'
                    )

            shop_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.SHOPS,
                query={CommonFields.ID: guild_id}
            )
            shop_data = shop_query.get(ShopFields.SHOP_CHANNELS, {}).get(channel_id, {})
            shop_stock = shop_data.get(ShopFields.SHOP_STOCK, [])

            item_found = False
            for item in shop_stock:
                if item.get(CommonFields.NAME) == self.item_name:
                    item[ShopFields.MAX_STOCK] = max_stock
                    item[ShopFields.RESTOCK_INCREMENT] = increment_amount
                    item_found = True
                    break

            if not item_found:
                raise UserFeedbackError(
                    message_id='config-error-item-not-in-shop',
                    itemName=self.item_name
                )

            await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.SHOPS,
                query={CommonFields.ID: guild_id},
                update_data={'$set': {f'{ShopFields.SHOP_CHANNELS}.{channel_id}': shop_data}}
            )

            await initialize_item_stock(bot, guild_id, channel_id, self.item_name, max_stock, current_stock)

            await setup_view(self.calling_view, interaction)
            await interaction.response.edit_message(view=self.calling_view)
        except Exception as e:
            await log_exception(e, interaction)


class RestockScheduleModal(LocaleModal):
    def __init__(self, calling_view, current_config: dict | None = None):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'config-modal-title-restock-schedule')[:DiscordLimits.MODAL_TITLE],
            timeout=600
        )
        self.calling_view = calling_view

        now = datetime.now(timezone.utc)
        utc_time_str = now.strftime('%Y-%m-%d %H:%M UTC')

        current_config = current_config or {}
        schedule = current_config.get(RestockFields.SCHEDULE, '')
        hour = current_config.get(RestockFields.HOUR, 0)
        minute = current_config.get(RestockFields.MINUTE, 0)
        day = current_config.get(RestockFields.DAY_OF_WEEK, 0)
        mode = current_config.get(RestockFields.MODE, RestockMode.FULL.value)

        current_schedule = schedule if schedule else 'none'
        self.schedule_radio_group = discord.ui.RadioGroup(
            custom_id='schedule_radio_group',
            options=[
                discord.RadioGroupOption(
                    label=t(
                        locale, 'config-modal-restock-schedule-none'
                    )[:DiscordLimits.RADIO_GROUP_OPTION_LABEL],
                    value='none',
                    default=current_schedule == 'none'
                ),
                discord.RadioGroupOption(
                    label=t(
                        locale, 'config-modal-restock-schedule-hourly'
                    )[:DiscordLimits.RADIO_GROUP_OPTION_LABEL],
                    value=ScheduleType.HOURLY.value,
                    default=current_schedule == ScheduleType.HOURLY.value
                ),
                discord.RadioGroupOption(
                    label=t(
                        locale, 'config-modal-restock-schedule-daily'
                    )[:DiscordLimits.RADIO_GROUP_OPTION_LABEL],
                    value=ScheduleType.DAILY.value,
                    default=current_schedule == ScheduleType.DAILY.value
                ),
                discord.RadioGroupOption(
                    label=t(
                        locale, 'config-modal-restock-schedule-weekly'
                    )[:DiscordLimits.RADIO_GROUP_OPTION_LABEL],
                    value=ScheduleType.WEEKLY.value,
                    default=current_schedule == ScheduleType.WEEKLY.value
                ),
            ]
        )
        self.schedule_label = Label(
            text=t(locale, 'config-modal-restock-schedule-label')[:DiscordLimits.LABEL_LABEL],
            component=self.schedule_radio_group
        )

        self.time_text_input = discord.ui.TextInput(
            custom_id='time_text_input',
            placeholder=t(
                locale, 'config-modal-placeholder-time'
            )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=f'{hour:02d}:{minute:02d}',
            required=False
        )
        self.time_label = Label(
            text=t(locale, 'config-modal-label-time')[:DiscordLimits.LABEL_LABEL],
            description=t(
                locale, 'config-modal-desc-current-time', utcTime=utc_time_str
            )[:DiscordLimits.LABEL_DESCRIPTION],
            component=self.time_text_input
        )

        current_day = str(day)
        self.day_radio_group = discord.ui.RadioGroup(
            custom_id='day_radio_group',
            options=[
                discord.RadioGroupOption(
                    label=t(
                        locale, 'common-day-monday'
                    )[:DiscordLimits.RADIO_GROUP_OPTION_LABEL],
                    value='0', default=current_day == '0'
                ),
                discord.RadioGroupOption(
                    label=t(
                        locale, 'common-day-tuesday'
                    )[:DiscordLimits.RADIO_GROUP_OPTION_LABEL],
                    value='1', default=current_day == '1'
                ),
                discord.RadioGroupOption(
                    label=t(
                        locale, 'common-day-wednesday'
                    )[:DiscordLimits.RADIO_GROUP_OPTION_LABEL],
                    value='2', default=current_day == '2'
                ),
                discord.RadioGroupOption(
                    label=t(
                        locale, 'common-day-thursday'
                    )[:DiscordLimits.RADIO_GROUP_OPTION_LABEL],
                    value='3', default=current_day == '3'
                ),
                discord.RadioGroupOption(
                    label=t(
                        locale, 'common-day-friday'
                    )[:DiscordLimits.RADIO_GROUP_OPTION_LABEL],
                    value='4', default=current_day == '4'
                ),
                discord.RadioGroupOption(
                    label=t(
                        locale, 'common-day-saturday'
                    )[:DiscordLimits.RADIO_GROUP_OPTION_LABEL],
                    value='5', default=current_day == '5'
                ),
                discord.RadioGroupOption(
                    label=t(
                        locale, 'common-day-sunday'
                    )[:DiscordLimits.RADIO_GROUP_OPTION_LABEL],
                    value='6', default=current_day == '6'
                ),
            ]
        )
        self.day_label = Label(
            text=t(locale, 'config-modal-restock-day-label')[:DiscordLimits.LABEL_LABEL],
            component=self.day_radio_group
        )

        self.mode_radio_group = discord.ui.RadioGroup(
            custom_id='mode_radio_group',
            options=[
                discord.RadioGroupOption(
                    label=t(
                        locale, 'config-modal-restock-mode-full'
                    )[:DiscordLimits.RADIO_GROUP_OPTION_LABEL],
                    value=RestockMode.FULL.value,
                    default=mode == RestockMode.FULL.value
                ),
                discord.RadioGroupOption(
                    label=t(
                        locale, 'config-modal-restock-mode-incremental'
                    )[:DiscordLimits.RADIO_GROUP_OPTION_LABEL],
                    value=RestockMode.INCREMENTAL.value,
                    default=mode == RestockMode.INCREMENTAL.value
                ),
            ]
        )
        self.mode_label = Label(
            text=t(locale, 'config-modal-restock-mode-label')[:DiscordLimits.LABEL_LABEL],
            component=self.mode_radio_group
        )

        self.add_item(self.schedule_label)
        self.add_item(self.time_label)
        self.add_item(self.day_label)
        self.add_item(self.mode_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            locale = self._locale
            bot = interaction.client
            guild_id = interaction.guild_id
            channel_id = self.calling_view.channel_id

            schedule = self.schedule_radio_group.value

            hour, minute = 0, 0
            time_str = self.time_text_input.value.strip()
            if time_str and schedule != 'none':
                try:
                    parts = time_str.split(':')
                    hour = int(parts[0])
                    minute = int(parts[1]) if len(parts) > 1 else 0
                    if not (0 <= hour <= 23 and 0 <= minute <= 59):
                        raise ValueError
                except (ValueError, IndexError):
                    raise UserFeedbackError(
                        t(locale, 'config-error-time-format-invalid'),
                        message_id='config-error-time-format-invalid'
                    )

            day = int(self.day_radio_group.value)

            mode = self.mode_radio_group.value

            if schedule == 'none':
                restock_config = {RestockFields.ENABLED: False}
            else:
                restock_config = {
                    RestockFields.ENABLED: True,
                    RestockFields.SCHEDULE: schedule,
                    RestockFields.HOUR: hour,
                    RestockFields.MINUTE: minute,
                    RestockFields.DAY_OF_WEEK: day,
                    RestockFields.MODE: mode,
                }

            shop_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.SHOPS,
                query={CommonFields.ID: guild_id}
            )
            shop_data = shop_query.get(ShopFields.SHOP_CHANNELS, {}).get(channel_id, {})
            shop_data[ShopFields.RESTOCK_CONFIG] = restock_config

            await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.SHOPS,
                query={CommonFields.ID: guild_id},
                update_data={'$set': {f'{ShopFields.SHOP_CHANNELS}.{channel_id}': shop_data}}
            )

            await setup_view(self.calling_view, interaction)
            await interaction.response.edit_message(view=self.calling_view)
        except Exception as e:
            await log_exception(e, interaction)


def _progression_text_input(locale, label_id, custom_id, default='', required=True, paragraph=False,
                            max_length=None, placeholder_id=None, **variables):
    text_input = discord.ui.TextInput(
        custom_id=custom_id,
        default=default or None,
        required=required,
        style=discord.TextStyle.paragraph if paragraph else discord.TextStyle.short,
        max_length=max_length,
        placeholder=(
            t(locale, placeholder_id, **variables)[:DiscordLimits.TEXT_INPUT_PLACEHOLDER]
            if placeholder_id else None
        )
    )
    label = Label(text=t(locale, label_id, **variables)[:DiscordLimits.LABEL_LABEL], component=text_input)
    return text_input, label


class ProgressionTrackModal(RetryableModal):
    """
    Adds a track, or edits the details of an existing one when a track is passed.
    """

    def __init__(self, calling_view, track=None, values=None):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        title_id = 'progression-modal-title-edit-track' if track else 'progression-modal-title-add-track'
        super().__init__(title=t(locale, title_id)[:DiscordLimits.MODAL_TITLE], timeout=900)
        self.calling_view = calling_view
        self.track = track
        self.derived = bool(track) and is_derived(track)
        self.has_max = not self.derived or bool(
            track[ProgressionFields.DERIVED_FROM].get(ProgressionFields.THEN_EVERY)
        )

        if values is None and track:
            high = track_max(track)
            values = {
                'name': track.get(ProgressionFields.NAME, ''),
                'abbr': track.get(ProgressionFields.ABBR) or '',
                'min': str(track_min(track)),
                'max': '' if high is None else str(high),
                'default': '' if self.derived else str(track_default(track))
            }
        values = values or {'min': '0'}

        self.name_input, name_label = _progression_text_input(
            locale, 'progression-modal-label-name', 'track_name_input', values.get('name'),
            max_length=ProgressionLimits.NAME_LENGTH
        )
        self.abbr_input, abbr_label = _progression_text_input(
            locale, 'progression-modal-label-abbr', 'track_abbr_input', values.get('abbr'), required=False,
            max_length=ProgressionLimits.ABBR_LENGTH
        )
        self.min_input, min_label = _progression_text_input(
            locale, 'progression-modal-label-min', 'track_min_input', values.get('min'), max_length=12
        )
        self.max_input, max_label = _progression_text_input(
            locale, 'progression-modal-label-max', 'track_max_input', values.get('max'), required=False,
            max_length=12, placeholder_id='progression-modal-placeholder-max'
        )
        self.default_input, default_label = _progression_text_input(
            locale, 'progression-modal-label-default', 'track_default_input', values.get('default'),
            required=False, max_length=12, placeholder_id='progression-modal-placeholder-default'
        )
        self.add_item(name_label)
        self.add_item(abbr_label)
        self.add_item(min_label)
        if self.has_max:
            self.add_item(max_label)
        if not self.derived:
            self.add_item(default_label)

    def _values(self) -> dict:
        return {
            'name': self.name_input.value, 'abbr': self.abbr_input.value, 'min': self.min_input.value,
            'max': self.max_input.value if self.has_max else '',
            'default': '' if self.derived else self.default_input.value
        }

    def copy_with_input(self):
        return ProgressionTrackModal(self.calling_view, track=self.track, values=self._values())

    async def handle(self, interaction: discord.Interaction):
        from ReQuest.ui.config.views import ConfigManageTrackView

        bot = interaction.client
        guild_id = interaction.guild_id
        values = self._values()
        name = values['name'].strip()
        abbr = values['abbr'].strip() or None
        low = parse_integer(values['min'], 'minimum')
        high = parse_integer(values['max'], 'maximum', allow_blank=True)
        default = parse_integer(values['default'], 'default', allow_blank=True)
        config = await get_progression_config(bot, guild_id)

        if self.track is None:
            track = build_track(name, abbr, low, high, default, track_keys(config))
            updated = add_track(config, track)
            require_valid_config(updated)
            await save_progression_tracks(bot, guild_id, get_tracks(updated))
            view = ConfigManageTrackView(track[ProgressionFields.KEY])
            leftover = await count_characters_with_track(bot, guild_id, track[ProgressionFields.KEY])
            if leftover:
                view.set_prompt(ConfigManageTrackView.PROMPT_LEFTOVER, leftover)
            await setup_view(view, interaction)
            return view

        key = self.track[ProgressionFields.KEY]
        current = find_track(config, key)
        if current is None:
            raise UserFeedbackError(message_id='progression-error-track-missing')
        changes = {ProgressionFields.NAME: name, ProgressionFields.ABBR: abbr, ProgressionFields.MIN: low}
        if is_derived(current):
            derivation = current[ProgressionFields.DERIVED_FROM]
            if derivation.get(ProgressionFields.THEN_EVERY):
                changes[ProgressionFields.MAX] = high
            else:
                changes[ProgressionFields.MAX] = low + len(derivation.get(ProgressionFields.THRESHOLDS) or []) - 1
        else:
            changes[ProgressionFields.MAX] = high
            changes[ProgressionFields.DEFAULT] = low if default is None else default
        updated = update_track(config, key, changes)
        require_valid_config(updated)
        await save_progression_tracks(bot, guild_id, get_tracks(updated))
        await setup_view(self.calling_view, interaction)
        return self.calling_view


class ProgressionLabelsModal(RetryableModal):
    def __init__(self, calling_view, track, text=None):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'progression-modal-title-value-names')[:DiscordLimits.MODAL_TITLE], timeout=900
        )
        self.calling_view = calling_view
        self.track = track
        self.labels_input, labels_label = _progression_text_input(
            locale, 'progression-modal-label-value-names', 'track_labels_input',
            format_labels(track) if text is None else text, required=False, paragraph=True,
            max_length=DiscordLimits.TEXT_INPUT_VALUE, placeholder_id='progression-modal-placeholder-value-names',
            value=str(track.get(ProgressionFields.MIN, 0))
        )
        self.add_item(labels_label)

    def copy_with_input(self):
        return ProgressionLabelsModal(self.calling_view, self.track, text=self.labels_input.value)

    async def handle(self, interaction: discord.Interaction):
        bot = interaction.client
        key = self.track[ProgressionFields.KEY]
        config = await get_progression_config(bot, interaction.guild_id)
        current = find_track(config, key)
        if current is None:
            raise UserFeedbackError(message_id='progression-error-track-missing')
        labels = parse_labels(self.labels_input.value, current)
        updated = update_track(config, key, {ProgressionFields.LABELS: labels})
        require_valid_config(updated)
        await save_progression_tracks(bot, interaction.guild_id, get_tracks(updated))
        await setup_view(self.calling_view, interaction)
        return self.calling_view


class ProgressionTableModal(RetryableModal):
    """
    Sets or edits the table a calculated track uses, along with its optional repeating interval.
    """

    def __init__(self, calling_view, track, source_key, values=None):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(title=t(locale, 'progression-modal-title-table')[:DiscordLimits.MODAL_TITLE], timeout=900)
        self.calling_view = calling_view
        self.track = track
        self.source_key = source_key

        derivation = track.get(ProgressionFields.DERIVED_FROM) or {}
        if values is None:
            per_step = derivation.get(ProgressionFields.PROGRESS_DISPLAY) == ProgressDisplay.PER_STEP
            mode = TABLE_MODE_PER_STEP if per_step else TABLE_MODE_TOTALS
            then_every = derivation.get(ProgressionFields.THEN_EVERY)
            values = {
                'table': format_table(track, mode), 'thenEvery': '' if then_every is None else str(then_every),
                'mode': mode
            }

        self.table_input, table_label = _progression_text_input(
            locale, 'progression-modal-label-table', 'track_table_input', values.get('table'), paragraph=True,
            max_length=DiscordLimits.TEXT_INPUT_VALUE, placeholder_id='progression-modal-placeholder-table',
            value=str(track.get(ProgressionFields.MIN, 0))
        )
        self.then_every_input, then_every_label = _progression_text_input(
            locale, 'progression-modal-label-then-every', 'track_then_every_input', values.get('thenEvery'),
            required=False, max_length=12, placeholder_id='progression-modal-placeholder-then-every'
        )
        self.mode_radio_group = discord.ui.RadioGroup(
            custom_id='track_table_mode_radio_group',
            options=[
                discord.RadioGroupOption(
                    label=t(locale, f'progression-modal-table-mode-{mode}')[:DiscordLimits.RADIO_GROUP_OPTION_LABEL],
                    value=mode,
                    default=values.get('mode') == mode
                )
                for mode in (TABLE_MODE_TOTALS, TABLE_MODE_PER_STEP)
            ]
        )
        mode_label = Label(
            text=t(locale, 'progression-modal-label-table-mode')[:DiscordLimits.LABEL_LABEL],
            component=self.mode_radio_group
        )
        self.add_item(table_label)
        self.add_item(then_every_label)
        self.add_item(mode_label)

    def _values(self) -> dict:
        return {
            'table': self.table_input.value, 'thenEvery': self.then_every_input.value,
            'mode': self.mode_radio_group.value or TABLE_MODE_TOTALS
        }

    def copy_with_input(self):
        return ProgressionTableModal(self.calling_view, self.track, self.source_key, values=self._values())

    async def handle(self, interaction: discord.Interaction):
        bot = interaction.client
        guild_id = interaction.guild_id
        key = self.track[ProgressionFields.KEY]
        values = self._values()
        config = await get_progression_config(bot, guild_id)
        current = find_track(config, key)
        if current is None:
            raise UserFeedbackError(message_id='progression-error-track-missing')

        thresholds = parse_table(values['table'], current, values['mode'])
        then_every = parse_integer(values['thenEvery'], 'then-every', allow_blank=True)
        display = ProgressDisplay.PER_STEP if values['mode'] == TABLE_MODE_PER_STEP else ProgressDisplay.TOTAL
        was_derived = is_derived(current)
        updated = set_derivation(config, key, self.source_key, thresholds, then_every, display)
        require_valid_config(updated)
        await save_progression_tracks(bot, guild_id, get_tracks(updated))

        self.calling_view.set_prompt(None)
        if not was_derived:
            holders = await count_characters_with_track(bot, guild_id, key)
            if holders:
                self.calling_view.set_prompt(self.calling_view.PROMPT_SEED, holders)
        await setup_view(self.calling_view, interaction)
        return self.calling_view


class ProgressionPresetNamesModal(RetryableModal):
    def __init__(self, calling_view, preset_id, names=None):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'progression-modal-title-preset-names')[:DiscordLimits.MODAL_TITLE], timeout=900
        )
        self.calling_view = calling_view
        self.preset_id = preset_id
        self.name_inputs = []
        defaults = preset_default_names(preset_id, locale)
        for index, default_name in enumerate(defaults):
            current = names[index] if names else default_name
            text_input, label = _progression_text_input(
                locale, 'progression-modal-label-preset-name', f'preset_name_input_{index}', current,
                required=False, max_length=ProgressionLimits.NAME_LENGTH,
                name=truncate_text(default_name, 24)
            )
            self.name_inputs.append(text_input)
            self.add_item(label)

    def copy_with_input(self):
        return ProgressionPresetNamesModal(
            self.calling_view, self.preset_id, names=[text_input.value for text_input in self.name_inputs]
        )

    async def handle(self, interaction: discord.Interaction):
        names = [text_input.value for text_input in self.name_inputs]
        tracks = build_preset_tracks(self.preset_id, self._locale, names)
        config = await get_progression_config(interaction.client, interaction.guild_id)
        require_valid_config(add_tracks(config, tracks))
        self.calling_view.show_preview(self.preset_id, tracks)
        return self.calling_view


class ProgressionRenameLegacyModal(RetryableModal):
    def __init__(self, calling_view, track, values=None):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'progression-modal-title-rename-legacy')[:DiscordLimits.MODAL_TITLE], timeout=900
        )
        self.calling_view = calling_view
        self.track = track
        values = values or {
            'name': track.get(ProgressionFields.NAME, ''), 'abbr': track.get(ProgressionFields.ABBR) or ''
        }
        self.name_input, name_label = _progression_text_input(
            locale, 'progression-modal-label-name', 'legacy_name_input', values['name'],
            max_length=ProgressionLimits.NAME_LENGTH
        )
        self.abbr_input, abbr_label = _progression_text_input(
            locale, 'progression-modal-label-abbr', 'legacy_abbr_input', values['abbr'], required=False,
            max_length=ProgressionLimits.ABBR_LENGTH
        )
        self.add_item(name_label)
        self.add_item(abbr_label)

    def copy_with_input(self):
        return ProgressionRenameLegacyModal(
            self.calling_view, self.track, values={'name': self.name_input.value, 'abbr': self.abbr_input.value}
        )

    async def handle(self, interaction: discord.Interaction):
        bot = interaction.client
        key = self.track[ProgressionFields.KEY]
        config = await get_progression_config(bot, interaction.guild_id)
        if find_track(config, key) is None:
            raise UserFeedbackError(message_id='progression-error-track-missing')
        updated = update_track(config, key, {
            ProgressionFields.NAME: self.name_input.value.strip(),
            ProgressionFields.ABBR: self.abbr_input.value.strip() or None
        })
        require_valid_config(updated)
        await save_progression_tracks(
            bot, interaction.guild_id, get_tracks(updated), unset_fields=[ProgressionFields.LEGACY_XP_REVIEW]
        )
        await setup_view(self.calling_view, interaction)
        return self.calling_view


class ProgressionImportModal(LocaleModal):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(title=t(locale, 'progression-modal-title-import')[:DiscordLimits.MODAL_TITLE], timeout=600)
        self.calling_view = calling_view
        self.file_upload = discord.ui.FileUpload(custom_id='progression_json_file_upload')
        self.add_item(Label(
            text=t(locale, 'config-modal-label-upload-json')[:DiscordLimits.LABEL_LABEL],
            component=self.file_upload
        ))

    async def on_submit(self, interaction: discord.Interaction):
        try:
            from ReQuest.ui.config.views import ConfigProgressionImportView

            locale = self._locale
            await interaction.response.defer()
            if not self.file_upload.values:
                raise UserFeedbackError(message_id='config-error-no-json-uploaded-short')
            uploaded_file = self.file_upload.values[0]
            if not uploaded_file.filename.endswith('.json'):
                raise UserFeedbackError(message_id='config-error-file-must-be-json')
            try:
                data = json.loads((await uploaded_file.read()).decode('utf-8'))
            except (json.JSONDecodeError, UnicodeDecodeError) as error:
                raise UserFeedbackError(message_id='config-error-invalid-json', error=str(error))

            new_config = prepare_import(data)
            issues = validate_config(new_config)
            if issues:
                listing = '\n'.join(issue.render(locale) for issue in issues)
                raise UserFeedbackError(
                    message_id='progression-error-import-invalid', count=len(issues),
                    errors=truncate_text(listing, 3500)
                )

            config = await get_progression_config(interaction.client, interaction.guild_id)
            view = ConfigProgressionImportView(new_config, diff_configs(config, new_config))
            view.locale = locale
            view.build_view()
            await interaction.edit_original_response(view=view)
        except Exception as e:
            await log_exception(e, interaction)
