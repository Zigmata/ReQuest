from ReQuest.utilities.constants import (
    CharacterFields, CommonFields, DatabaseCollections, ProgressDisplay, ProgressionFields, SheetFields,
    SheetLimits
)
from ReQuest.utilities.db_cache import get_cached_data, update_cached_data
from ReQuest.utilities.discord_utils import escape_markdown, truncate_text
from ReQuest.utilities.localizer import t
from ReQuest.utilities.progression import (
    format_number, format_value, get_tracks, is_derived, is_hidden, required_source_value, resolve_values,
    track_default, track_label, track_max, track_min
)
from ReQuest.utilities.progression_config import paginate_by_length

SAMPLE_GUILD_ID = 0
PAGE_CHARACTERS = 3000
PAGE_BLOCKS = 30


async def get_sheet_config(bot, guild_id) -> dict:
    """
    Fetch a server's character sheet layout.
    """
    document = await get_cached_data(
        bot=bot,
        mongo_database=bot.gdb,
        collection_name=DatabaseCollections.CHARACTER_SHEET,
        query={CommonFields.ID: guild_id}
    )
    return document or {}


async def save_sheet_config(bot, guild_id, set_fields: dict = None, unset_fields=()):
    update = {}
    if set_fields:
        update['$set'] = set_fields
    if unset_fields:
        update['$unset'] = {name: '' for name in unset_fields}
    if not update:
        return
    await update_cached_data(
        bot=bot,
        mongo_database=bot.gdb,
        collection_name=DatabaseCollections.CHARACTER_SHEET,
        query={CommonFields.ID: guild_id},
        update_data=update
    )


def shows_note(sheet) -> bool:
    return (sheet or {}).get(SheetFields.SHOW_NOTE) is not False


def visible_tracks(config) -> list:
    return [track for track in get_tracks(config) if not is_hidden(track)]


def sheet_tracks(config, sheet) -> list:
    """
    The tracks a player's sheet lists.
    """
    excluded = (sheet or {}).get(SheetFields.EXCLUDED_TRACKS) or []
    return [track for track in visible_tracks(config) if track.get(ProgressionFields.KEY) not in excluded]


def summary_tracks(config, sheet) -> list:
    """
    The tracks shown in the character list.
    """
    tracks = visible_tracks(config)
    chosen = (sheet or {}).get(SheetFields.SUMMARY_TRACKS)
    if isinstance(chosen, list):
        tracks = [track for track in tracks if track.get(ProgressionFields.KEY) in chosen]
    return tracks[:SheetLimits.SUMMARY_TRACKS]


def format_summary(locale, config, values: dict, sheet=None) -> str:
    entries = [
        t(locale, 'progression-summary-entry',
          name=track.get(ProgressionFields.ABBR) or track[ProgressionFields.NAME],
          value=format_value(locale, track, values[track[ProgressionFields.KEY]]))
        for track in summary_tracks(config, sheet) if track.get(ProgressionFields.KEY) in values
    ]
    return t(locale, 'progression-summary-separator').join(entries)


def _source_key(track):
    return (track.get(ProgressionFields.DERIVED_FROM) or {}).get(ProgressionFields.SOURCE_TRACK)


def _name(track) -> str:
    return escape_markdown(track[ProgressionFields.NAME])


def _progress_text(locale, derived, source_value, derived_value):
    step_end = required_source_value(derived, derived_value + 1)
    if step_end is None:
        return None
    next_value = escape_markdown(format_value(locale, derived, derived_value + 1))
    if track_label(derived, derived_value + 1):
        target = next_value
    else:
        target = t(locale, 'progression-target', name=_name(derived), value=next_value)
    display = (derived.get(ProgressionFields.DERIVED_FROM) or {}).get(ProgressionFields.PROGRESS_DISPLAY)
    step_start = required_source_value(derived, derived_value)
    if display == ProgressDisplay.PER_STEP and step_start is not None:
        return t(locale, 'progression-sheet-progress-step',
                 current=format_number(locale, max(source_value - step_start, 0)),
                 needed=format_number(locale, step_end - step_start), target=target)
    return t(locale, 'progression-sheet-progress-more',
             amount=format_number(locale, max(step_end - source_value, 0)), target=target)


def format_sheet_blocks(locale, config, values: dict, tracks) -> list:
    """
    Formats the progression tracks for the character sheet
    """
    shown = {track[ProgressionFields.KEY]: track for track in tracks if track.get(ProgressionFields.KEY) in values}
    blocks = []
    for key, track in shown.items():
        lines = [t(locale, 'progression-sheet-line', name=_name(track),
                   value=escape_markdown(format_value(locale, track, values[key])))]
        for derived_key, derived in shown.items():
            if _source_key(derived) != key:
                continue
            progress = _progress_text(locale, derived, values[key], values[derived_key])
            if progress:
                lines.append(t(locale, 'progression-sheet-hint', progress=progress))
        blocks.append('\n'.join(lines))
    return blocks


def _sample_amount(config, track) -> int:
    low, high = track_min(track), track_max(track)
    for derived in get_tracks(config):
        if _source_key(derived) != track.get(ProgressionFields.KEY):
            continue
        thresholds = (derived.get(ProgressionFields.DERIVED_FROM) or {}).get(ProgressionFields.THRESHOLDS) or []
        if len(thresholds) >= 3:
            return (thresholds[1] + thresholds[2]) // 2
        if len(thresholds) == 2:
            return thresholds[1]
    if high is not None:
        return (low + high) // 2
    return track_default(track) + 100


def sample_character(locale, config) -> dict:
    """
    A made-up character for previewing a sheet layout.
    """
    stored = {
        track[ProgressionFields.KEY]: _sample_amount(config, track)
        for track in get_tracks(config) if not is_derived(track) and ProgressionFields.KEY in track
    }
    return {
        CharacterFields.NAME: t(locale, 'progression-sheet-sample-name'),
        CharacterFields.NOTE: t(locale, 'progression-sheet-sample-note'),
        CharacterFields.ATTRIBUTES: {CharacterFields.TRACKS: {str(SAMPLE_GUILD_ID): stored}}
    }


def format_sheet_title(locale, character, sheet, active: bool = False) -> str:
    title = t(locale, 'progression-sheet-title-active' if active else 'progression-sheet-title',
              characterName=escape_markdown(truncate_text(character.get(CharacterFields.NAME, ''), 200)))
    note = character.get(CharacterFields.NOTE)
    if shows_note(sheet) and note:
        title += '\n' + t(locale, 'progression-sheet-note', note=escape_markdown(note))
    return title


def build_sheet_pages(locale, character, config, sheet, guild_id) -> list:
    """
    Builds the progression section of a character sheet
    """
    values = resolve_values(config, character, guild_id)
    blocks = format_sheet_blocks(locale, config, values, sheet_tracks(config, sheet))
    if not blocks:
        return []
    heading = t(locale, 'progression-sheet-heading-progression')
    return [
        '\n'.join([heading, *(blocks[index] for index in indexes)])
        for indexes in paginate_by_length(blocks, PAGE_BLOCKS, PAGE_CHARACTERS)
    ]


__all__ = [
    'build_sheet_pages', 'format_sheet_blocks', 'format_sheet_title', 'format_summary', 'get_sheet_config',
    'sample_character', 'save_sheet_config', 'sheet_tracks', 'shows_note', 'summary_tracks', 'visible_tracks'
]
