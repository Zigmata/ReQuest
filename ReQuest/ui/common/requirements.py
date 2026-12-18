import discord
from discord import ButtonStyle
from discord.ui import ActionRow, Button, Container, Label, Section, Select, Separator, TextDisplay

from ReQuest.ui.common.modals import RetryableModal
from ReQuest.ui.common.views import LocaleLayoutView
from ReQuest.utilities.constants import DiscordLimits, ProgressionFields, RequirementLimits
from ReQuest.utilities.discord_utils import escape_markdown, setup_view, truncate_text
from ReQuest.utilities.exceptions import UserFeedbackError, log_exception
from ReQuest.utilities.localizer import DEFAULT_LOCALE, t
from ReQuest.utilities.progression import find_track, get_tracks, is_hidden
from ReQuest.utilities.progression_config import format_range as format_track_range, get_progression_config
from ReQuest.utilities.requirements import (
    clean_requirements, format_range, out_of_range, parse_requirement, remove_requirement, set_requirement
)

TRACK = ProgressionFields.SOURCE_TRACK


class RequirementsTarget:
    """
    The target for a Requirement (quest, shop, or shop item).
    """

    async def load(self, bot, guild_id) -> list:
        raise NotImplementedError

    async def save(self, bot, guild_id, requirements: list):
        raise NotImplementedError

    def name(self, locale) -> str:
        raise NotImplementedError

    def back_view(self):
        raise NotImplementedError


def _button(locale, label_id, style, custom_id, callback, disabled=False):
    button = Button(label=t(locale, label_id)[:DiscordLimits.BUTTON_LABEL], style=style,
                    custom_id=custom_id[:DiscordLimits.COMPONENT_CUSTOM_ID], disabled=disabled)
    button.callback = callback
    return button


class RequirementTrackSelect(Select):
    def __init__(self, calling_view, tracks):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        super().__init__(
            placeholder=t(locale, 'progression-requirements-select-track')[:DiscordLimits.SELECT_PLACEHOLDER],
            options=[
                discord.SelectOption(
                    label=track.get(ProgressionFields.NAME, '')[:DiscordLimits.STRING_SELECT_OPTION_LABEL],
                    value=track[ProgressionFields.KEY],
                    description=format_track_range(locale, track)[:DiscordLimits.STRING_SELECT_OPTION_DESCRIPTION]
                )
                for track in tracks[:DiscordLimits.SELECT_OPTIONS]
            ],
            custom_id='requirement_track_select'
        )
        self.calling_view = calling_view

    async def callback(self, interaction: discord.Interaction):
        await self.calling_view.open_modal(interaction, self.values[0])


class RequirementModal(RetryableModal):
    def __init__(self, calling_view, track, values=None):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        self._locale = locale
        super().__init__(
            title=truncate_text(
                t(locale, 'progression-requirements-modal-title', name=track.get(ProgressionFields.NAME, '')),
                DiscordLimits.MODAL_TITLE
            ),
            timeout=900
        )
        self.calling_view = calling_view
        self.track = track
        values = values or {}
        placeholder = t(locale, 'progression-requirements-modal-placeholder',
                        range=format_track_range(locale, track))[:DiscordLimits.TEXT_INPUT_PLACEHOLDER]
        self.minimum_input = discord.ui.TextInput(
            custom_id='requirement_minimum_input', default=values.get('min') or None, required=False,
            max_length=12, placeholder=placeholder
        )
        self.maximum_input = discord.ui.TextInput(
            custom_id='requirement_maximum_input', default=values.get('max') or None, required=False,
            max_length=12, placeholder=placeholder
        )
        self.add_item(Label(
            text=t(locale, 'progression-requirements-modal-label-min')[:DiscordLimits.LABEL_LABEL],
            component=self.minimum_input
        ))
        self.add_item(Label(
            text=t(locale, 'progression-requirements-modal-label-max')[:DiscordLimits.LABEL_LABEL],
            component=self.maximum_input
        ))

    def copy_with_input(self):
        return RequirementModal(self.calling_view, self.track,
                                {'min': self.minimum_input.value, 'max': self.maximum_input.value})

    async def handle(self, interaction: discord.Interaction):
        entry = parse_requirement(self.track, self.minimum_input.value, self.maximum_input.value)
        view = self.calling_view
        current = await view.target.load(interaction.client, interaction.guild_id)
        updated = set_requirement(current, entry)
        if len(updated) > RequirementLimits.PER_TARGET:
            raise UserFeedbackError(message_id='progression-requirements-error-limit',
                                    max=RequirementLimits.PER_TARGET)
        await view.target.save(interaction.client, interaction.guild_id, updated)
        view.choosing = False
        await setup_view(view, interaction)
        return view


class RequirementsView(LocaleLayoutView):
    ROWS_PER_PAGE = 6

    def __init__(self, target: RequirementsTarget):
        super().__init__(timeout=None)
        self.target = target
        self.config = {}
        self.requirements = []
        self.choosing = False

        self.current_page = 0
        self.total_pages = 1

    async def setup(self, bot, guild):
        try:
            self.config = await get_progression_config(bot, guild.id)
            self.requirements = clean_requirements(await self.target.load(bot, guild.id))
            self.total_pages = max(1, -(-len(self.requirements) // self.ROWS_PER_PAGE))
            self.current_page = max(0, min(self.current_page, self.total_pages - 1))
            self.build_view()
        except Exception as e:
            await log_exception(e)

    def available_tracks(self) -> list:
        used = {requirement[TRACK] for requirement in self.requirements}
        return [track for track in get_tracks(self.config) if track.get(ProgressionFields.KEY) not in used]

    def _line(self, locale, requirement) -> str:
        track = find_track(self.config, requirement[TRACK])
        if track is None:
            return t(locale, 'progression-requirements-line-deleted', key=escape_markdown(requirement[TRACK]))
        line = escape_markdown(t(locale, 'progression-requirement-line', name=track[ProgressionFields.NAME],
                                 range=format_range(locale, track, requirement)))
        if is_hidden(track):
            line = t(locale, 'progression-line-hidden', line=line)
        if out_of_range(track, requirement):
            line = t(locale, 'progression-requirements-line-out-of-range', line=line,
                     range=format_track_range(locale, track))
        return line

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=_button(locale, 'common-btn-back', ButtonStyle.secondary,
                                                   'requirements_back', self.go_back))
        header_section.add_item(TextDisplay(t(
            locale, 'progression-requirements-title', name=escape_markdown(truncate_text(self.target.name(locale), 200))
        )))
        container.add_item(header_section)
        container.add_item(Separator())

        available = self.available_tracks()
        at_limit = len(self.requirements) >= RequirementLimits.PER_TARGET
        add_section = Section(accessory=_button(
            locale, 'progression-requirements-btn-add', ButtonStyle.success, 'requirements_add', self.ask_track,
            disabled=not available or at_limit or self.choosing
        ))
        if not get_tracks(self.config):
            add_text = t(locale, 'progression-requirements-no-tracks')
        else:
            add_text = t(locale, 'progression-requirements-desc')
        add_section.add_item(TextDisplay(add_text))
        container.add_item(add_section)

        if self.choosing and available:
            container.add_item(ActionRow(RequirementTrackSelect(self, available)))
            container.add_item(ActionRow(_button(locale, 'progression-btn-cancel', ButtonStyle.secondary,
                                                 'requirements_cancel', self.cancel_choice)))
        container.add_item(Separator())

        if not self.requirements:
            container.add_item(TextDisplay(t(locale, 'progression-requirements-none')))
        start = self.current_page * self.ROWS_PER_PAGE
        for requirement in self.requirements[start:start + self.ROWS_PER_PAGE]:
            key = requirement[TRACK]
            container.add_item(TextDisplay(self._line(locale, requirement)))
            row = ActionRow()
            edit = _button(locale, 'common-btn-edit', ButtonStyle.primary, f'requirement_edit_{key}',
                           self._edit_callback(key), disabled=find_track(self.config, key) is None)
            row.add_item(edit)
            row.add_item(_button(locale, 'common-btn-remove', ButtonStyle.danger, f'requirement_remove_{key}',
                                 self._remove_callback(key)))
            container.add_item(row)
        self.add_item(container)

        if self.total_pages > 1:
            self.add_item(ActionRow(
                _button(locale, 'common-btn-previous', ButtonStyle.secondary, 'requirements_prev', self.prev_page,
                        disabled=self.current_page == 0),
                _button(locale, 'common-btn-next', ButtonStyle.secondary, 'requirements_next', self.next_page,
                        disabled=self.current_page >= self.total_pages - 1)
            ))

    def _edit_callback(self, key):
        async def callback(interaction):
            await self.open_modal(interaction, key)
        return callback

    def _remove_callback(self, key):
        async def callback(interaction):
            await self.remove(interaction, key)
        return callback

    async def go_back(self, interaction):
        try:
            await interaction.response.defer()
            view = self.target.back_view()
            await setup_view(view, interaction)
            await interaction.edit_original_response(view=view)
        except Exception as e:
            await log_exception(e, interaction)

    async def ask_track(self, interaction):
        self.choosing = True
        self.build_view()
        await interaction.response.edit_message(view=self)

    async def cancel_choice(self, interaction):
        self.choosing = False
        self.build_view()
        await interaction.response.edit_message(view=self)

    async def open_modal(self, interaction, key):
        try:
            config = await get_progression_config(interaction.client, interaction.guild_id)
            track = find_track(config, key)
            if track is None:
                raise UserFeedbackError(message_id='progression-error-track-missing')
            existing = next((entry for entry in self.requirements if entry[TRACK] == key), None)
            values = None
            if existing:
                values = {name: '' if existing.get(field) is None else str(existing[field])
                          for name, field in (('min', ProgressionFields.MIN), ('max', ProgressionFields.MAX))}
            await interaction.response.send_modal(RequirementModal(self, track, values))
        except Exception as e:
            await log_exception(e, interaction)

    async def remove(self, interaction, key):
        try:
            await interaction.response.defer()
            current = await self.target.load(interaction.client, interaction.guild_id)
            await self.target.save(interaction.client, interaction.guild_id, remove_requirement(current, key))
            await setup_view(self, interaction)
            await interaction.edit_original_response(view=self)
        except Exception as e:
            await log_exception(e, interaction)

    async def prev_page(self, interaction):
        if self.current_page > 0:
            self.current_page -= 1
            self.build_view()
            await interaction.response.edit_message(view=self)

    async def next_page(self, interaction):
        if self.current_page < self.total_pages - 1:
            self.current_page += 1
            self.build_view()
            await interaction.response.edit_message(view=self)
