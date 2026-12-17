import logging

import discord
import discord.ui
import shortuuid
from ReQuest.ui.common.modals import LocaleModal, RewardFieldsModal

from ReQuest.utilities.constants import (
    AwardSource, QuestFields, QuestStatus, ConfigFields, CommonFields, CurrencyFields, DatabaseCollections,
    DiscordLimits
)
from ReQuest.utilities.localizer import t, DEFAULT_LOCALE, resolve_locale
from ReQuest.utilities.character import batch_update_character
from ReQuest.utilities.db_cache import (
    update_cached_data, get_cached_data, build_cache_key, invalidate_quest_list_cache, run_in_transaction
)
from ReQuest.utilities.discord_utils import (
    setup_view, strip_id, escape_markdown, group_lines, is_valid_image_url, merge_pending_quest_edits, truncate_text
)
from ReQuest.utilities.exceptions import log_exception, UserFeedbackError
from ReQuest.utilities.progression import RenderableInputError, awardable_tracks
from ReQuest.utilities.progression_config import get_progression_config
from ReQuest.utilities.rewards import (
    format_change_lines, format_currency_field, format_items_field, format_progression_field, parse_reward_input,
    reward_placeholders
)

logger = logging.getLogger(__name__)


class CreateQuestModal(LocaleModal):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(locale, 'gm-modal-title-create-quest')[:DiscordLimits.MODAL_TITLE],
            timeout=None
        )
        self.calling_view = calling_view

        self.quest_title_text_input = discord.ui.TextInput(
            custom_id='quest_title_text_input',
            placeholder=t(locale, 'gm-modal-placeholder-quest-title')[:DiscordLimits.TEXT_INPUT_PLACEHOLDER]
        )
        self.quest_title_label = discord.ui.Label(
            text=t(locale, 'gm-modal-label-quest-title')[:DiscordLimits.LABEL_LABEL],
            component=self.quest_title_text_input
        )
        self.add_item(self.quest_title_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            title = self.quest_title_text_input.value
            guild_id = interaction.guild_id
            quest_id = str(shortuuid.uuid()[:8])
            bot = interaction.client
            author_id = interaction.user.id

            quest = {
                QuestFields.GUILD_ID: guild_id,
                QuestFields.QUEST_ID: quest_id,
                QuestFields.MESSAGE_ID: 0,
                QuestFields.CHANNEL_ID: None,
                QuestFields.TITLE: title,
                QuestFields.DESCRIPTION: '',
                QuestFields.MAX_PARTY_SIZE: 1,
                QuestFields.RESTRICTIONS: '',
                QuestFields.GM: author_id,
                QuestFields.PARTY: [],
                QuestFields.PARTY_ROLE_ID: None,
                QuestFields.PARTY_ROLE_NAME: None,
                QuestFields.QUEST_ROLE_MODE: 'temporary',
                QuestFields.WAIT_LIST: [],
                QuestFields.MAX_WAIT_LIST_SIZE: 0,
                QuestFields.LOCK_STATE: False,
                QuestFields.REWARDS: {},
                QuestFields.STATUS: QuestStatus.DRAFT,
                QuestFields.IMAGE_URL: None,
                QuestFields.LARGE_IMAGE_URL: None,
            }

            quest_collection = bot.gdb[DatabaseCollections.QUESTS]
            await quest_collection.insert_one(quest)

            admin_key = build_cache_key(bot.gdb.name, f'guild_quests:{guild_id}', 'quests')
            await bot.rdb.delete(admin_key)
            gm_key = build_cache_key(bot.gdb.name, f'gm_quests:{guild_id}:{author_id}', 'quests')
            await bot.rdb.delete(gm_key)

            from ReQuest.ui.gm.views import ManageQuestsView
            view = ManageQuestsView(quest)
            await setup_view(view, interaction)
            await interaction.edit_original_response(view=view)
        except Exception as e:
            await log_exception(e, interaction)


async def get_live_quest(bot, quest) -> dict:
    """Loads the current quest record."""
    guild_id = quest[QuestFields.GUILD_ID]
    quest_id = quest[QuestFields.QUEST_ID]
    live_quest = await get_cached_data(
        bot=bot,
        mongo_database=bot.gdb,
        collection_name=DatabaseCollections.QUESTS,
        query={QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: quest_id},
        cache_id=f'{guild_id}:{quest_id}'
    )
    if not live_quest:
        raise UserFeedbackError(message_id='gm-error-quest-not-found')
    return live_quest


async def save_quest_edits(bot, live_quest, edits) -> dict:
    """
    Saves edits straight to a draft quest, or holds them as pending edits on a published one until
    the GM updates the post. Edits that match the published value are not held.

    :param bot: The bot client
    :param live_quest: The current quest record
    :param edits: A dict of quest fields and their new values

    :return: The quest record as saved
    """
    guild_id = live_quest[QuestFields.GUILD_ID]
    quest_id = live_quest[QuestFields.QUEST_ID]
    saved_quest = dict(live_quest)

    if live_quest.get(QuestFields.STATUS, QuestStatus.PUBLISHED) == QuestStatus.DRAFT:
        update_data = {'$set': edits}
        saved_quest.update(edits)
    else:
        pending_edits = {
            field: value
            for field, value in {**(live_quest.get(QuestFields.PENDING_EDITS) or {}), **edits}.items()
            if (value or None) != (live_quest.get(field) or None)
        }
        if pending_edits:
            update_data = {'$set': {QuestFields.PENDING_EDITS: pending_edits}}
            saved_quest[QuestFields.PENDING_EDITS] = pending_edits
        else:
            update_data = {'$unset': {QuestFields.PENDING_EDITS: ''}}
            saved_quest.pop(QuestFields.PENDING_EDITS, None)

    result = await update_cached_data(
        bot=bot,
        mongo_database=bot.gdb,
        collection_name=DatabaseCollections.QUESTS,
        query={QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: quest_id},
        update_data=update_data,
        cache_id=f'{guild_id}:{quest_id}',
        upsert=False
    )
    if result.matched_count == 0:
        raise UserFeedbackError(message_id='gm-error-quest-not-found')
    await invalidate_quest_list_cache(bot, saved_quest)
    return saved_quest


class EditQuestDetailsComboModal(LocaleModal):
    """Combined modal for editing title, restrictions, party size, description, and party role."""

    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        quest = merge_pending_quest_edits(calling_view.quest)
        quest_role_mode = getattr(calling_view, 'quest_role_mode', 'disabled')
        assigned_roles = getattr(calling_view, 'assigned_roles', [])
        super().__init__(
            title=t(locale, 'gm-modal-title-edit-details')[:DiscordLimits.MODAL_TITLE],
            timeout=None
        )
        self.calling_view = calling_view
        self.quest_role_mode = quest_role_mode
        self.role_label = None
        self.party_role_input = None

        self.title_input = discord.ui.TextInput(
            custom_id='edit_combo_title',
            default=quest.get(QuestFields.TITLE, ''),
            required=True
        )
        self.title_label = discord.ui.Label(
            text=t(locale, 'gm-modal-label-quest-title')[:DiscordLimits.LABEL_LABEL],
            component=self.title_input
        )
        self.restrictions_input = discord.ui.TextInput(
            custom_id='edit_combo_restrictions',
            placeholder=t(locale, 'gm-modal-placeholder-restrictions')[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=quest.get(QuestFields.RESTRICTIONS, ''),
            required=False
        )
        self.restrictions_label = discord.ui.Label(
            text=t(locale, 'gm-modal-label-restrictions')[:DiscordLimits.LABEL_LABEL],
            component=self.restrictions_input
        )
        self.party_size_input = discord.ui.TextInput(
            custom_id='edit_combo_party_size',
            placeholder=t(locale, 'gm-modal-placeholder-max-party')[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=str(quest.get(QuestFields.MAX_PARTY_SIZE, 0) or ''),
            max_length=2,
            required=False
        )
        self.party_size_label = discord.ui.Label(
            text=t(locale, 'gm-modal-label-max-party')[:DiscordLimits.LABEL_LABEL],
            component=self.party_size_input
        )

        self.add_item(self.title_label)
        self.add_item(self.restrictions_label)
        self.add_item(self.party_size_label)

        if quest_role_mode == 'temporary':
            current_name = quest.get(QuestFields.PARTY_ROLE_NAME, '') or ''
            self.party_role_input = discord.ui.TextInput(
                custom_id='edit_combo_party_role',
                placeholder=t(
                    locale, 'gm-modal-placeholder-party-role'
                )[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
                default=current_name,
                max_length=100,
                required=False
            )
            self.party_role_label = discord.ui.Label(
                text=t(locale, 'gm-modal-label-party-role')[:DiscordLimits.LABEL_LABEL],
                component=self.party_role_input
            )
            self.add_item(self.party_role_label)
        elif quest_role_mode == 'static' and assigned_roles:
            options = [discord.SelectOption(
                label=t(locale, 'gm-select-option-no-role')[:DiscordLimits.STRING_SELECT_OPTION_LABEL],
                value='none'
            )]
            for role_assignment in assigned_roles:
                options.append(discord.SelectOption(
                    label=role_assignment['roleName'][:DiscordLimits.STRING_SELECT_OPTION_LABEL],
                    value=str(role_assignment['roleId'])[:DiscordLimits.STRING_SELECT_OPTION_VALUE]
                ))
            role_select = discord.ui.Select(
                placeholder=t(locale, 'gm-select-placeholder-party-role')[:DiscordLimits.SELECT_PLACEHOLDER],
                options=options,
                custom_id='edit_combo_party_role_select'
            )
            self.role_label = discord.ui.Label(
                text=t(locale, 'gm-modal-label-party-role')[:DiscordLimits.LABEL_LABEL],
                component=role_select
            )
            self.add_item(self.role_label)

        self.description_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            custom_id='edit_combo_description',
            placeholder=t(locale, 'gm-modal-placeholder-description')[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=quest.get(QuestFields.DESCRIPTION, ''),
            required=False
        )
        self.description_label = discord.ui.Label(
            text=t(locale, 'gm-modal-label-description')[:DiscordLimits.LABEL_LABEL],
            component=self.description_input
        )
        self.add_item(self.description_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            bot = interaction.client
            locale = getattr(self.calling_view, 'locale', DEFAULT_LOCALE)
            live_quest = await get_live_quest(bot, self.calling_view.quest)

            party_size_value = self.party_size_input.value.strip()
            if party_size_value:
                try:
                    max_party_size = int(party_size_value)
                except ValueError:
                    raise UserFeedbackError(
                        t(locale, 'gm-error-party-size-positive'),
                        message_id='gm-error-party-size-positive'
                    )
                if max_party_size <= 0:
                    raise UserFeedbackError(
                        t(locale, 'gm-error-party-size-positive'),
                        message_id='gm-error-party-size-positive'
                    )
                current_party_size = len(live_quest.get(QuestFields.PARTY) or [])
                if max_party_size < current_party_size:
                    raise UserFeedbackError(
                        message_id='gm-error-party-size-too-small',
                        currentSize=current_party_size
                    )
            else:
                max_party_size = merge_pending_quest_edits(live_quest).get(QuestFields.MAX_PARTY_SIZE, 1)

            updates = {
                QuestFields.TITLE: self.title_input.value,
                QuestFields.RESTRICTIONS: self.restrictions_input.value,
                QuestFields.MAX_PARTY_SIZE: max_party_size,
                QuestFields.DESCRIPTION: self.description_input.value,
            }

            if self.quest_role_mode == 'temporary' and self.party_role_input:
                role_name = self.party_role_input.value.strip() if self.party_role_input.value else ''
                updates[QuestFields.PARTY_ROLE_NAME] = role_name or None
            elif self.quest_role_mode == 'static' and self.role_label:
                selected_value = self.role_label.component.values[0]
                updates[QuestFields.PARTY_ROLE_ID] = int(selected_value) if selected_value != 'none' else None

            self.calling_view.quest = await save_quest_edits(bot, live_quest, updates)

            await setup_view(self.calling_view, interaction)
            await interaction.edit_original_response(view=self.calling_view)
        except Exception as e:
            await log_exception(e, interaction)


class EditQuestImagesComboModal(LocaleModal):
    """Combined modal for editing thumbnail and large image URLs."""

    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        quest = merge_pending_quest_edits(calling_view.quest)
        super().__init__(
            title=t(locale, 'gm-modal-title-edit-images')[:DiscordLimits.MODAL_TITLE],
            timeout=None
        )
        self.calling_view = calling_view

        self.thumbnail_input = discord.ui.TextInput(
            custom_id='edit_combo_thumbnail',
            placeholder=t(locale, 'gm-modal-placeholder-image-url')[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=quest.get(QuestFields.IMAGE_URL) or '',
            required=False
        )
        self.thumbnail_label = discord.ui.Label(
            text=t(locale, 'gm-modal-label-image-url')[:DiscordLimits.LABEL_LABEL],
            component=self.thumbnail_input
        )
        self.image_input = discord.ui.TextInput(
            custom_id='edit_combo_large_image',
            placeholder=t(locale, 'gm-modal-placeholder-image-url')[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            default=quest.get(QuestFields.LARGE_IMAGE_URL) or '',
            required=False
        )
        self.image_label = discord.ui.Label(
            text=t(locale, 'gm-modal-label-large-image-url')[:DiscordLimits.LABEL_LABEL],
            component=self.image_input
        )
        self.add_item(self.thumbnail_label)
        self.add_item(self.image_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            bot = interaction.client

            thumbnail = self.thumbnail_input.value.strip() or None
            large_image = self.image_input.value.strip() or None

            locale = self._locale
            if thumbnail and not is_valid_image_url(thumbnail):
                raise UserFeedbackError(
                    message_id='error-invalid-image-url-field',
                    fieldName=t(locale, 'error-field-thumbnail')
                )
            if large_image and not is_valid_image_url(large_image):
                raise UserFeedbackError(
                    message_id='error-invalid-image-url-field',
                    fieldName=t(locale, 'error-field-large-image')
                )

            updates = {
                QuestFields.IMAGE_URL: thumbnail,
                QuestFields.LARGE_IMAGE_URL: large_image,
            }

            live_quest = await get_live_quest(bot, self.calling_view.quest)
            self.calling_view.quest = await save_quest_edits(bot, live_quest, updates)

            await setup_view(self.calling_view, interaction)
            await interaction.edit_original_response(view=self.calling_view)
        except Exception as e:
            await log_exception(e, interaction)


class QuestRewardsModal(RewardFieldsModal):
    """
    Edits one bucket of a quest's rewards: what each member receives, what is split among the party, or one
    character's bonus.
    """

    def __init__(self, calling_view, bucket, values=None):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        super().__init__(title=t(locale, f'progression-rewards-modal-title-{bucket}')[:DiscordLimits.MODAL_TITLE],
                         timeout=900)
        self._locale = locale
        self.calling_view = calling_view
        self.bucket = bucket

        config = calling_view.progression_config
        currency_config = calling_view.currency_config
        if values is None:
            payload = calling_view.bucket_payload(bucket)
            values = {
                self.FIELD_PROGRESSION: format_progression_field(config, AwardSource.QUEST, payload.tracks),
                self.FIELD_CURRENCY: format_currency_field(payload.currency, currency_config),
                self.FIELD_ITEMS: format_items_field(payload.items)
            }
        self.build_reward_fields(
            locale, values,
            show_progression=bool(awardable_tracks(config, AwardSource.QUEST)),
            show_currency=bool((currency_config or {}).get(CurrencyFields.CURRENCIES)),
            placeholders=reward_placeholders(locale, config, currency_config, AwardSource.QUEST)
        )

    def copy_with_input(self):
        return QuestRewardsModal(self.calling_view, self.bucket, values=self.reward_values())

    async def handle(self, interaction: discord.Interaction):
        bot = interaction.client
        view = self.calling_view
        quest = view.quest
        guild_id = quest[QuestFields.GUILD_ID]
        bucket_key = view.bucket_key(self.bucket)
        if not bucket_key:
            raise UserFeedbackError(message_id='progression-rewards-error-no-character')

        config = await get_progression_config(bot, guild_id)
        currency_config = await get_cached_data(
            bot=bot, mongo_database=bot.gdb, collection_name=DatabaseCollections.CURRENCY,
            query={CommonFields.ID: guild_id}
        )
        values = self.reward_values()
        payload = parse_reward_input(
            values.get(self.FIELD_PROGRESSION), values.get(self.FIELD_CURRENCY), values.get(self.FIELD_ITEMS),
            config, currency_config, AwardSource.QUEST, allow_negative_tracks=True
        )
        document = payload.to_document()

        result = await update_cached_data(
            bot=bot,
            mongo_database=bot.gdb,
            collection_name=DatabaseCollections.QUESTS,
            query={QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: quest[QuestFields.QUEST_ID]},
            update_data={'$set': {f'{QuestFields.REWARDS}.{bucket_key}': document}},
            cache_id=f'{guild_id}:{quest[QuestFields.QUEST_ID]}',
            upsert=False
        )
        if result.matched_count == 0:
            raise UserFeedbackError(message_id='gm-error-quest-not-found')

        quest.setdefault(QuestFields.REWARDS, {})[bucket_key] = document
        await self.announce_moved(interaction, payload.moved)
        await setup_view(view, interaction)
        return view


class QuestSummaryModal(LocaleModal):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        super().__init__(
            title=t(locale, 'gm-modal-title-add-summary')[:DiscordLimits.MODAL_TITLE],
            timeout=None
        )
        self._locale = locale
        self.calling_view = calling_view
        self.summary_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            custom_id='summary_input',
            placeholder=t(locale, 'gm-modal-placeholder-summary')[:DiscordLimits.TEXT_INPUT_PLACEHOLDER]
        )
        self.summary_label = discord.ui.Label(
            text=t(locale, 'gm-modal-label-summary')[:DiscordLimits.LABEL_LABEL],
            component=self.summary_input
        )
        self.add_item(self.summary_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            await self.calling_view.complete_quest(interaction, self.summary_input.value)
        except Exception as e:
            await log_exception(e, interaction)


class ModPlayerModal(RewardFieldsModal):
    """
    Adjusts a player's active character by hand: progression, currency and items in one change that either
    applies completely or not at all.
    """

    def __init__(self, member: discord.Member, character_id, character_data, progression_config=None,
                 currency_config=None, admin_bypass: bool = False, locale=DEFAULT_LOCALE, values=None):
        super().__init__(
            title=t(
                locale, 'gm-modal-title-modifying-player', playerName=member.name
            )[:DiscordLimits.MODAL_TITLE],
            timeout=900
        )
        self._locale = locale
        self.member = member
        self.character_id = character_id
        self.character_data = character_data
        self.progression_config = progression_config or {}
        self.currency_config = currency_config
        self.admin_bypass = admin_bypass

        self.build_reward_fields(
            locale, values or {},
            show_progression=bool(awardable_tracks(self.progression_config, AwardSource.GM, admin_bypass)),
            show_currency=bool((currency_config or {}).get(CurrencyFields.CURRENCIES)),
            placeholders=reward_placeholders(
                locale, self.progression_config, currency_config, AwardSource.GM, admin_bypass
            ),
            help_text=t(locale, 'progression-modify-help')
        )

    def copy_with_input(self):
        return ModPlayerModal(
            self.member, self.character_id, self.character_data, self.progression_config, self.currency_config,
            self.admin_bypass, locale=self._locale, values=self.reward_values()
        )

    async def on_submit(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer(ephemeral=True)
            self.submit_interaction = interaction
            try:
                await self.handle(interaction)
            except RenderableInputError as error:
                await self._show_error(interaction, self._locale, error.render(self._locale))
                return
            except UserFeedbackError as error:
                await self._show_error(interaction, self._locale, error.resolve(self._locale))
                return
            if self.origin_interaction is not None:
                await self.origin_interaction.delete_original_response()
        except Exception as e:
            await log_exception(e, interaction)

    async def handle(self, interaction: discord.Interaction):
        bot = interaction.client
        guild_id = interaction.guild_id
        config = await get_progression_config(bot, guild_id)
        currency_config = await get_cached_data(
            bot=bot,
            mongo_database=bot.gdb,
            collection_name=DatabaseCollections.CURRENCY,
            query={CommonFields.ID: guild_id}
        )
        admin_bypass = bool(getattr(interaction.user.guild_permissions, 'manage_guild', False) is True)

        values = self.reward_values()
        payload = parse_reward_input(
            values.get(self.FIELD_PROGRESSION), values.get(self.FIELD_CURRENCY), values.get(self.FIELD_ITEMS),
            config, currency_config, AwardSource.GM, allow_negative_tracks=True, allow_set=True,
            admin_bypass=admin_bypass, signed=True
        )
        if payload.is_empty:
            raise UserFeedbackError(message_id='progression-modify-error-nothing')

        async def apply_changes(session):
            return await batch_update_character(
                bot, self.member.id, self.character_id,
                items=payload.items or None,
                currency=payload.currency or None,
                tracks=payload.tracks or None,
                currency_config=currency_config,
                progression_config=config,
                guild_id=guild_id,
                source=AwardSource.GM,
                admin_bypass=admin_bypass,
                session=session
            )

        award_result = await run_in_transaction(bot, apply_changes)
        await self.announce_moved(interaction, payload.moved)

        log_channel = None
        log_channel_config = await get_cached_data(
            bot=bot,
            mongo_database=bot.gdb,
            collection_name=DatabaseCollections.GM_TRANSACTION_LOG_CHANNEL,
            query={CommonFields.ID: guild_id}
        )
        if log_channel_config:
            log_channel = bot.get_channel(strip_id(log_channel_config[ConfigFields.GM_TRANSACTION_LOG_CHANNEL]))

        transaction_id = shortuuid.uuid()[:12]
        description = (
            f'Game Master: {interaction.user.mention}\n'
            f'Recipient: {self.member.mention} as `{self.character_data[CommonFields.NAME]}`'
        )

        def build_mod_embeds(loc, for_staff):
            lines = [
                f'- {escape_markdown(truncate_text(line, DiscordLimits.EMBED_FIELD_NAME))}'
                for line in format_change_lines(
                    loc, payload, award_result, config, include_hidden=for_staff, include_skipped=for_staff
                )
            ]
            header = f'{description}\n\n'
            blocks = group_lines(lines, DiscordLimits.EMBED_DESCRIPTION - len(header)) or ['']
            embeds = []
            for block in blocks:
                embed = discord.Embed(
                    title=t(loc, 'gm-embed-title-mod-report'),
                    description=f'{header}{block}'.strip(),
                    type='rich'
                )
                embed.set_footer(
                    text=t(loc, 'common-embed-footer-transaction-id', transactionId=transaction_id)
                )
                embeds.append(embed)
            return embeds

        caller_locale = await resolve_locale(interaction)
        guild_locale = await resolve_locale(bot=bot, guild_id=guild_id)

        for embed in build_mod_embeds(caller_locale, True):
            await interaction.followup.send(embed=embed, ephemeral=True)

        if log_channel:
            for embed in build_mod_embeds(guild_locale, True):
                await log_channel.send(embed=embed)

        try:
            member_locale = await resolve_locale(bot=bot, user_id=self.member.id, guild_id=guild_id)
            if not format_change_lines(member_locale, payload, award_result, config):
                return
            for embed in build_mod_embeds(member_locale, False):
                await self.member.send(embed=embed)
        except discord.errors.Forbidden as e:
            logger.warning(f'Could not send DM to {self.member} regarding GM modification: {e}')
