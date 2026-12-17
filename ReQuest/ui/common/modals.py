import logging

import discord
import discord.ui
from discord.ui import Modal

from ReQuest.utilities.constants import DiscordLimits
from ReQuest.utilities.localizer import t, DEFAULT_LOCALE
from ReQuest.utilities.discord_utils import truncate_text
from ReQuest.utilities.exceptions import log_exception, UserFeedbackError
from ReQuest.utilities.progression import RenderableInputError

logger = logging.getLogger(__name__)


class LocaleModal(Modal):
    """Modal subclass with locale support."""
    pass


class ConfirmModal(LocaleModal):
    def __init__(self, title: str, prompt_label: str, confirm_callback, locale=None, detail: str = None):
        self._locale = locale or DEFAULT_LOCALE
        self.confirm_word = t(self._locale, 'common-confirm-word')
        prompt_placeholder = t(self._locale, 'common-confirm-placeholder', confirmWord=self.confirm_word)
        super().__init__(title=title[:DiscordLimits.MODAL_TITLE])
        self.confirm_callback = confirm_callback
        self.prompt = discord.ui.TextInput(
            placeholder=prompt_placeholder[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            required=True,
            max_length=len(self.confirm_word)
        )
        self.prompt_label = discord.ui.Label(
            text=prompt_label[:DiscordLimits.LABEL_LABEL],
            component=self.prompt
        )
        if detail:
            self.add_item(discord.ui.TextDisplay(truncate_text(detail, DiscordLimits.TEXT_DISPLAY_CONTENT)))
        self.add_item(self.prompt_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            if self.prompt.value.strip() == self.confirm_word:
                await self.confirm_callback(interaction)
            else:
                raise UserFeedbackError(
                    t(self._locale, 'common-confirm-failed'),
                    message_id='common-confirm-failed'
                )
        except Exception as e:
            await log_exception(e, interaction)


class PageJumpModal(LocaleModal):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=t(self._locale, 'common-page-jump-title')[:DiscordLimits.MODAL_TITLE],
            timeout=180
        )
        self.calling_view = calling_view
        self.page_number_input = discord.ui.TextInput(
            custom_id='page_number_input',
            placeholder=t(self._locale, 'common-page-jump-placeholder',
                         totalPages=str(self.calling_view.total_pages))[:DiscordLimits.TEXT_INPUT_PLACEHOLDER],
            required=True,
            max_length=len(str(self.calling_view.total_pages))
        )
        self.page_number_label = discord.ui.Label(
            text=t(self._locale, 'common-page-jump-label')[:DiscordLimits.LABEL_LABEL],
            component=self.page_number_input
        )
        self.add_item(self.page_number_label)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            input_value = self.page_number_input.value
            if not input_value.isdigit():
                await interaction.response.send_message(f"Input must be a number.", ephemeral=True)
                return

            page_num = int(input_value)

            if not 1 <= page_num <= self.calling_view.total_pages:
                await interaction.response.send_message(
                    f"Page number must be between 1 and {self.calling_view.total_pages}.",
                    ephemeral=True
                )
                return

            self.calling_view.current_page = page_num - 1

            self.calling_view.build_view()

            await interaction.response.edit_message(view=self.calling_view)

        except Exception as e:
            await log_exception(e, interaction)


class ModalRetryView(discord.ui.View):
    """
    Shown with a modal's error message. Its one button reopens the modal with what the user typed.
    """

    def __init__(self, locale, reopen_callback):
        super().__init__(timeout=900)
        self.reopen_callback = reopen_callback
        button = discord.ui.Button(
            label=t(locale, 'progression-btn-fix')[:DiscordLimits.BUTTON_LABEL],
            style=discord.ButtonStyle.primary,
            custom_id='modal_retry_button'
        )
        button.callback = self._reopen
        self.add_item(button)

    async def _reopen(self, interaction: discord.Interaction):
        try:
            await self.reopen_callback(interaction)
        except Exception as e:
            await log_exception(e, interaction)


class RetryableModal(LocaleModal):
    """
    A modal whose input is never lost. When the input is rejected, the user gets the error with a Fix button
    that reopens the modal holding what they typed.

    Subclasses implement handle(), which returns the view to show on success or raises a RenderableInputError
    or UserFeedbackError, and copy_with_input(), which returns a new modal pre-filled with the submitted values.
    """

    origin_interaction = None
    submit_interaction = None

    async def handle(self, interaction: discord.Interaction):
        raise NotImplementedError

    def copy_with_input(self):
        raise NotImplementedError

    async def on_submit(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            self.submit_interaction = interaction
            locale = getattr(self, '_locale', DEFAULT_LOCALE)
            try:
                view = await self.handle(interaction)
            except RenderableInputError as error:
                await self._show_error(interaction, locale, error.render(locale))
                return
            except UserFeedbackError as error:
                await self._show_error(interaction, locale, error.resolve(locale))
                return
            if self.origin_interaction is None:
                if view is not None:
                    await interaction.edit_original_response(view=view)
                return
            if view is not None:
                await self.origin_interaction.edit_original_response(view=view)
            await interaction.delete_original_response()
        except Exception as e:
            await log_exception(e, interaction)

    async def _show_error(self, interaction, locale, text):
        embed = discord.Embed(
            title=t(locale, 'error-oops-title'),
            description=truncate_text(text, DiscordLimits.EMBED_DESCRIPTION),
            color=discord.Color.red()
        )
        retry_view = ModalRetryView(locale, self._reopen)
        if self.origin_interaction is None:
            await interaction.followup.send(embed=embed, view=retry_view, ephemeral=True)
        else:
            await interaction.edit_original_response(embed=embed, view=retry_view)

    async def _reopen(self, interaction: discord.Interaction):
        modal = self.copy_with_input()
        modal.origin_interaction = self.origin_interaction or self.submit_interaction
        await interaction.response.send_modal(modal)


class RewardFieldsModal(RetryableModal):
    """
    Base for every reward form. It shows up to three named fields, always in the order Progression, Currency,
    Items, so the person filling it in can see which kind of reward each line is.

    The Progression field is left out when no track can be awarded through the form, and the Currency field
    when the server has no currencies.
    """

    FIELD_PROGRESSION = 'progression'
    FIELD_CURRENCY = 'currency'
    FIELD_ITEMS = 'items'

    def build_reward_fields(self, locale, defaults: dict, show_progression: bool, show_currency: bool,
                            placeholders: dict = None, help_text: str = None):
        self.reward_inputs = {}
        placeholders = placeholders or {}
        if help_text:
            self.add_item(discord.ui.TextDisplay(truncate_text(help_text, DiscordLimits.TEXT_DISPLAY_CONTENT)))
        shown = [
            (self.FIELD_PROGRESSION, show_progression),
            (self.FIELD_CURRENCY, show_currency),
            (self.FIELD_ITEMS, True)
        ]
        for name, visible in shown:
            if not visible:
                continue
            text_input = discord.ui.TextInput(
                style=discord.TextStyle.paragraph,
                custom_id=f'reward_{name}_text_input',
                placeholder=(placeholders.get(name) or '')[:DiscordLimits.TEXT_INPUT_PLACEHOLDER] or None,
                default=truncate_text(defaults.get(name) or '', DiscordLimits.TEXT_INPUT_VALUE) or None,
                required=False,
                max_length=DiscordLimits.TEXT_INPUT_VALUE
            )
            self.reward_inputs[name] = text_input
            self.add_item(discord.ui.Label(
                text=t(locale, f'progression-reward-label-{name}')[:DiscordLimits.LABEL_LABEL],
                component=text_input
            ))

    def reward_values(self) -> dict:
        return {name: text_input.value for name, text_input in self.reward_inputs.items()}

    async def announce_moved(self, interaction: discord.Interaction, moved: list):
        if not moved:
            return
        locale = getattr(self, '_locale', DEFAULT_LOCALE)
        await interaction.followup.send(
            t(locale, 'progression-reward-moved-to-currency', count=len(moved),
              lines=', '.join(f'`{line}`' for line in moved)),
            ephemeral=True
        )
