from ReQuest.utilities.constants import (
    CharacterFields, CommonFields, DatabaseCollections, ProgressDisplay, ProgressionFields, SheetFields,
    SheetLimits, SheetSection
)
from ReQuest.utilities.containers import format_inventory_by_container
from ReQuest.utilities.db_cache import get_cached_data, update_cached_data
from ReQuest.utilities.discord_utils import escape_markdown
from ReQuest.utilities.localizer import t
from ReQuest.utilities.progression import (
    format_number, format_value, get_tracks, is_derived, is_hidden, required_source_value, resolve_values,
    track_default, track_label, track_max, track_min
)
from ReQuest.utilities.progression_config import paginate_by_length

SAMPLE_GUILD_ID = 0
PAGE_CHARACTERS = 3000
PAGE_BLOCKS = 30
INVENTORY_CHUNK = 1500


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


def sheet_sections(sheet) -> list:
    saved = (sheet or {}).get(SheetFields.SECTIONS)
    if not isinstance(saved, list):
        return list(SheetSection.ALL)
    return [section for section in SheetSection.ALL if section in saved]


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


def _value_text(locale, track, value) -> str:
    high = track_max(track)
    if track_label(track, value):
        return escape_markdown(format_value(locale, track, value))
    if is_derived(track):
        if high is not None and value >= high:
            return t(locale, 'progression-sheet-value-maximum', value=format_number(locale, value))
        return format_number(locale, value)
    if high is not None and track_min(track) >= 0:
        return t(locale, 'progression-sheet-value-of', value=format_number(locale, value),
                 max=format_number(locale, high))
    return format_number(locale, value)


def _progress_text(locale, derived, source_value, derived_value):
    step_end = required_source_value(derived, derived_value + 1)
    if step_end is None:
        return None
    target = t(locale, 'progression-target', name=_name(derived),
               value=escape_markdown(format_value(locale, derived, derived_value + 1)))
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
    Formats the progression tracks for the character sheet.
    """
    shown = {track[ProgressionFields.KEY]: track for track in tracks if track.get(ProgressionFields.KEY) in values}
    nested = set()
    for track in shown.values():
        if _source_key(track) in shown:
            nested.add(_source_key(track))

    blocks = []
    for key, track in shown.items():
        if key in nested:
            continue
        lines = [t(locale, 'progression-sheet-line', name=_name(track),
                   value=_value_text(locale, track, values[key]))]
        derived = track
        seen = {key}
        while _source_key(derived) in shown and _source_key(derived) not in seen:
            source = shown[_source_key(derived)]
            source_key = source[ProgressionFields.KEY]
            seen.add(source_key)
            text = t(locale, 'progression-value-line', name=_name(source),
                     value=_value_text(locale, source, values[source_key]))
            progress = _progress_text(locale, derived, values[source_key], values[derived[ProgressionFields.KEY]])
            if progress:
                text = t(locale, 'progression-sheet-with-progress', line=text, progress=progress)
            lines.append(t(locale, 'progression-sheet-nested', line=text))
            derived = source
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
        CharacterFields.ATTRIBUTES: {
            CharacterFields.INVENTORY: {t(locale, 'progression-sheet-sample-item'): 2},
            CharacterFields.CURRENCY: {},
            CharacterFields.TRACKS: {str(SAMPLE_GUILD_ID): stored}
        }
    }


def _chunks(text: str, limit: int) -> list:
    chunks, current, used = [], [], 0
    for line in text.split('\n'):
        if current and used + len(line) + 1 > limit:
            chunks.append('\n'.join(current))
            current, used = [], 0
        current.append(line[:limit])
        used += len(line) + 1
    if current:
        chunks.append('\n'.join(current))
    return chunks


def build_sheet_pages(locale, character, config, sheet, guild_id, currency_config=None) -> list:
    """
    Builds out the character sheets, following the server's layout.
    """
    sections = sheet_sections(sheet)
    entries = []
    note = character.get(CharacterFields.NOTE)
    if SheetSection.NOTE in sections and note:
        entries.append((SheetSection.NOTE, t(locale, 'progression-sheet-note', note=escape_markdown(note))))
    if SheetSection.PROGRESSION in sections:
        values = resolve_values(config, character, guild_id)
        entries.extend(
            (SheetSection.PROGRESSION, block)
            for block in format_sheet_blocks(locale, config, values, sheet_tracks(config, sheet))
        )
    if SheetSection.INVENTORY in sections:
        inventory = format_inventory_by_container(character, currency_config, locale=locale)
        entries.extend((SheetSection.INVENTORY, chunk) for chunk in _chunks(inventory, INVENTORY_CHUNK))

    pages = []
    for indexes in paginate_by_length([text for _, text in entries], PAGE_BLOCKS, PAGE_CHARACTERS):
        page = []
        for index in indexes:
            section, text = entries[index]
            if page and page[-1][0] == section:
                page[-1] = (section, f'{page[-1][1]}\n{text}')
            else:
                page.append((section, text))
        pages.append([
            (section, f'{t(locale, f"progression-sheet-heading-{section}")}\n{text}')
            if section != SheetSection.NOTE else (section, text)
            for section, text in page
        ])
    return pages


__all__ = [
    'build_sheet_pages', 'format_sheet_blocks', 'format_summary', 'get_sheet_config', 'sample_character',
    'save_sheet_config', 'sheet_sections', 'sheet_tracks', 'summary_tracks', 'visible_tracks'
]
