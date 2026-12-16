import logging

import discord
from discord.ui import Select

from ReQuest.utilities.constants import QuestFields, DiscordLimits
from ReQuest.utilities.localizer import t, DEFAULT_LOCALE
from ReQuest.utilities.character import find_member_and_character_id_in_lists
from ReQuest.utilities.exceptions import log_exception
from ReQuest.utilities.discord_utils import setup_view
from ReQuest.ui.common import modals as common_modals
from ReQuest.ui.gm import modals

logger = logging.getLogger(__name__)


class QuestBoardSelect(Select):
    def __init__(self, calling_view, boards, selected_board=None):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        super().__init__(
            placeholder=t(locale, 'gm-select-placeholder-quest-board')[:DiscordLimits.SELECT_PLACEHOLDER],
            options=[
                discord.SelectOption(
                    label=f'#{board.name}'[:DiscordLimits.STRING_SELECT_OPTION_LABEL],
                    value=str(board.id),
                    description=(
                        board.category.name[:DiscordLimits.STRING_SELECT_OPTION_DESCRIPTION]
                        if board.category else None
                    ),
                    default=board == selected_board
                )
                for board in boards
            ],
            custom_id='quest_board_select'
        )
        self.calling_view = calling_view

    async def callback(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            bot = interaction.client
            view = self.calling_view
            live_quest = await modals.get_live_quest(bot, view.quest)
            view.quest = await modals.save_quest_edits(
                bot, live_quest, {QuestFields.CHANNEL_ID: int(self.values[0])}
            )
            await setup_view(view, interaction)
            await interaction.edit_original_response(view=view)
        except Exception as e:
            await log_exception(e, interaction)


class QuestRewardCharacterSelect(Select):
    def __init__(self, calling_view, options):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        super().__init__(
            placeholder=t(locale, 'gm-select-placeholder-party-member')[:DiscordLimits.SELECT_PLACEHOLDER],
            options=options,
            custom_id='quest_reward_character_select'
        )
        self.calling_view = calling_view

    async def callback(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            view = self.calling_view
            view.selected_character_id = self.values[0]
            await setup_view(view, interaction)
            await interaction.edit_original_response(view=view)
        except Exception as e:
            await log_exception(e, interaction)


class RemovePlayerSelect(Select):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        super().__init__(
            placeholder=t(locale, 'gm-select-placeholder-party-member')[:DiscordLimits.SELECT_PLACEHOLDER],
            options=[],
            custom_id='remove_player_select'
        )
        self.calling_view = calling_view

    async def callback(self, interaction: discord.Interaction):
        try:
            view = self.calling_view
            party = view.quest[QuestFields.PARTY]
            wait_list = view.quest[QuestFields.WAIT_LIST]
            member_id, character_id = find_member_and_character_id_in_lists([party, wait_list], self.values[0])
            view.selected_character_id = character_id
            view.selected_member_id = member_id
            locale = getattr(self.calling_view, 'locale', DEFAULT_LOCALE)
            confirm_modal = common_modals.ConfirmModal(
                title=t(locale, 'gm-modal-title-remove-from-quest')[:DiscordLimits.MODAL_TITLE],
                prompt_label=t(locale, 'gm-modal-label-remove-from-quest')[:DiscordLimits.LABEL_LABEL],
                confirm_callback=view.confirm_callback,
                locale=locale
            )
            await interaction.response.send_modal(confirm_modal)
        except Exception as e:
            await log_exception(e, interaction)
