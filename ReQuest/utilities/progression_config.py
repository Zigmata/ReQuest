import copy
import re
from dataclasses import dataclass, field

from ReQuest.utilities.constants import (
    AwardSource, CharacterFields, CommonFields, DatabaseCollections, ProgressDisplay, ProgressionFields,
    ProgressionLimits, QuestFields, RewardFields, RoleplayFields
)
from ReQuest.utilities.db_cache import get_cached_data, update_cached_data
from ReQuest.utilities.localizer import t
from ReQuest.utilities.progression import (
    RenderableInputError, clamp_value, find_track, generate_key, get_tracks, is_awardable, is_derived, is_hidden,
    required_source_value, resolve_values, track_award_via, track_max, track_min
)

INTEGER_PATTERN = re.compile(r'-?\d+')
TABLE_MODE_TOTALS = 'totals'
TABLE_MODE_PER_STEP = 'perStep'

REFERENCE_GM_REWARDS = 'gmRewards'
REFERENCE_ROLEPLAY = 'roleplay'
REFERENCE_QUESTS = 'quests'

WARNING_UNDEFINED = 'undefined'
WARNING_DERIVED = 'derived'
WARNING_SOURCE = 'source'

FIVE_E_THRESHOLDS = [
    0, 300, 900, 2700, 6500, 14000, 23000, 34000, 48000, 64000, 85000, 100000, 120000, 140000, 165000, 195000,
    225000, 265000, 305000, 355000
]

PRESETS = {
    'dnd5e_milestone': [
        {'key': 'level', 'nameId': 'level', 'abbrId': 'level', 'min': 1, 'max': 20, 'default': 1},
    ],
    'dnd5e_experience': [
        {'key': 'experience', 'nameId': 'experience', 'abbrId': 'experience', 'min': 0, 'max': None, 'default': 0},
        {'key': 'level', 'nameId': 'level', 'abbrId': 'level', 'min': 1, 'max': 20,
         'derivedFrom': {'track': 'experience', 'thresholds': FIVE_E_THRESHOLDS, 'thenEvery': None,
                         'progressDisplay': ProgressDisplay.TOTAL}},
    ],
    'pathfinder2e': [
        {'key': 'experience', 'nameId': 'experience', 'abbrId': 'experience', 'min': 0, 'max': None, 'default': 0},
        {'key': 'level', 'nameId': 'level', 'abbrId': 'level', 'min': 1, 'max': 20,
         'derivedFrom': {'track': 'experience', 'thresholds': [0], 'thenEvery': 1000,
                         'progressDisplay': ProgressDisplay.PER_STEP}},
    ],
    'lancer': [
        {'key': 'license_level', 'nameId': 'license-level', 'abbrId': 'license-level', 'min': 0, 'max': 12,
         'default': 0},
    ],
    'savage_worlds': [
        {'key': 'advances', 'nameId': 'advances', 'abbrId': 'advances', 'min': 0, 'max': None, 'default': 0},
        {'key': 'rank', 'nameId': 'rank', 'abbrId': None, 'min': 0, 'max': 4,
         'labelIds': ['novice', 'seasoned', 'veteran', 'heroic', 'legendary'],
         'derivedFrom': {'track': 'advances', 'thresholds': [0, 4, 8, 12, 16], 'thenEvery': None,
                         'progressDisplay': ProgressDisplay.TOTAL}},
    ],
}

EXAMPLE_CONFIG = {
    ProgressionFields.VERSION: ProgressionLimits.CONFIG_VERSION,
    ProgressionFields.TRACKS: [
        {
            'key': 'experience', 'name': 'Experience Points', 'abbr': 'XP', 'min': 0, 'max': None, 'default': 0,
            'awardVia': ['gm', 'quest', 'roleplay'], 'hidden': False
        },
        {
            'key': 'level', 'name': 'Level', 'abbr': 'Lv', 'min': 1, 'max': 5, 'hidden': False,
            'derivedFrom': {
                'track': 'experience', 'thresholds': [0, 300, 900, 2700, 6500], 'thenEvery': None,
                'progressDisplay': 'total'
            }
        },
        {
            'key': 'harbor_guild_reputation', 'name': 'Harbor Guild Reputation', 'abbr': None, 'min': -3, 'max': 3,
            'default': 0, 'labels': {'-3': 'Hated', '0': 'Neutral', '3': 'Revered'}, 'awardVia': ['gm', 'quest'],
            'hidden': True
        }
    ]
}


@dataclass(frozen=True)
class ConfigIssue:
    code: str
    params: dict = field(default_factory=dict)

    def render(self, locale) -> str:
        return t(locale, f'progression-config-error-{self.code}', **self.params)


class ConfigInputError(RenderableInputError):
    """
    Raised when text typed into a progression configuration modal cannot be used. Carries every problem found.
    """


def empty_config() -> dict:
    return {ProgressionFields.VERSION: ProgressionLimits.CONFIG_VERSION, ProgressionFields.TRACKS: []}


async def get_progression_config(bot, guild_id, session=None) -> dict:
    """
    Fetch a server's progression configuration. A server with none gets an empty configuration.
    """
    document = await get_cached_data(
        bot=bot,
        mongo_database=bot.gdb,
        collection_name=DatabaseCollections.PROGRESSION,
        query={CommonFields.ID: guild_id},
        session=session
    )
    config = document or empty_config()
    config.setdefault(ProgressionFields.TRACKS, [])
    return config


async def save_progression_tracks(bot, guild_id, tracks, extra_fields=None, unset_fields=None, session=None):
    """
    Save a server's track list, with any other top-level fields to set or remove in the same write.
    """
    update = {'$set': {
        ProgressionFields.VERSION: ProgressionLimits.CONFIG_VERSION,
        ProgressionFields.TRACKS: tracks,
        **(extra_fields or {})
    }}
    if unset_fields:
        update['$unset'] = {name: '' for name in unset_fields}
    await update_cached_data(
        bot=bot,
        mongo_database=bot.gdb,
        collection_name=DatabaseCollections.PROGRESSION,
        query={CommonFields.ID: guild_id},
        update_data=update,
        session=session
    )


def parse_integer(text, code: str, allow_blank: bool = False):
    text = (text or '').strip()
    if not text:
        if allow_blank:
            return None
        raise ConfigInputError(ConfigIssue(code))
    if not INTEGER_PATTERN.fullmatch(text) or abs(int(text)) > ProgressionLimits.MAX_VALUE:
        raise ConfigInputError(ConfigIssue(code))
    return int(text)


def build_track(name: str, abbr, low: int, high, default, existing_keys) -> dict:
    """
    Build a new awarded track: awardable through every source, not hidden, starting at its minimum unless told
    otherwise.
    """
    abbr = (abbr or '').strip() or None
    return {
        ProgressionFields.KEY: generate_key(name, existing_keys),
        ProgressionFields.NAME: name.strip(),
        ProgressionFields.ABBR: abbr,
        ProgressionFields.MIN: low,
        ProgressionFields.MAX: high,
        ProgressionFields.DEFAULT: low if default is None else default,
        ProgressionFields.AWARD_VIA: list(AwardSource.AWARDABLE),
        ProgressionFields.HIDDEN: False
    }


def track_keys(config) -> list:
    return [track.get(ProgressionFields.KEY) for track in get_tracks(config)]


def with_tracks(config, tracks) -> dict:
    updated = copy.deepcopy(config) if config else empty_config()
    updated[ProgressionFields.TRACKS] = tracks
    return updated


def add_track(config, track) -> dict:
    return with_tracks(config, copy.deepcopy(get_tracks(config)) + [copy.deepcopy(track)])


def update_track(config, key, changes: dict, remove=()) -> dict:
    tracks = copy.deepcopy(get_tracks(config))
    for track in tracks:
        if track.get(ProgressionFields.KEY) == key:
            track.update(copy.deepcopy(changes))
            for field_name in remove:
                track.pop(field_name, None)
    return with_tracks(config, tracks)


def dependents_of(config, key) -> list:
    return [
        track for track in get_tracks(config)
        if (track.get(ProgressionFields.DERIVED_FROM) or {}).get(ProgressionFields.SOURCE_TRACK) == key
    ]


def remove_track(config, key) -> dict:
    return with_tracks(config, [
        copy.deepcopy(track) for track in get_tracks(config) if track.get(ProgressionFields.KEY) != key
    ])


def move_track(config, key, offset: int) -> dict:
    tracks = copy.deepcopy(get_tracks(config))
    index = next((i for i, track in enumerate(tracks) if track.get(ProgressionFields.KEY) == key), None)
    if index is None:
        return with_tracks(config, tracks)
    target = max(0, min(len(tracks) - 1, index + offset))
    tracks.insert(target, tracks.pop(index))
    return with_tracks(config, tracks)


def available_sources(config, key) -> list:
    """
    The tracks that the given track could be calculated from without creating a loop.
    """
    tracks = {track.get(ProgressionFields.KEY): track for track in get_tracks(config)}

    def depends_on_key(candidate_key) -> bool:
        seen = set()
        current = candidate_key
        while current in tracks and current not in seen:
            if current == key:
                return True
            seen.add(current)
            current = (tracks[current].get(ProgressionFields.DERIVED_FROM) or {}).get(ProgressionFields.SOURCE_TRACK)
        return current == key

    return [track for track_key, track in tracks.items() if track_key != key and not depends_on_key(track_key)]


def set_derivation(config, key, source_key, thresholds, then_every, display) -> dict:
    """
    Make a track calculated from another. Without thenEvery the table decides the track's maximum.
    """
    track = find_track(config, key)
    changes = {ProgressionFields.DERIVED_FROM: {
        ProgressionFields.SOURCE_TRACK: source_key,
        ProgressionFields.THRESHOLDS: list(thresholds),
        ProgressionFields.THEN_EVERY: then_every,
        ProgressionFields.PROGRESS_DISPLAY: display
    }}
    if then_every is None:
        changes[ProgressionFields.MAX] = track_min(track) + len(thresholds) - 1
    return update_track(config, key, changes, remove=(ProgressionFields.DEFAULT, ProgressionFields.AWARD_VIA))


def clear_derivation(config, key) -> dict:
    track = find_track(config, key)
    return update_track(
        config, key,
        {ProgressionFields.DEFAULT: track_min(track), ProgressionFields.AWARD_VIA: list(AwardSource.AWARDABLE)},
        remove=(ProgressionFields.DERIVED_FROM,)
    )


def format_labels(track) -> str:
    labels = track.get(ProgressionFields.LABELS) or {}
    ordered = sorted(labels.items(), key=lambda item: int(item[0]) if INTEGER_PATTERN.fullmatch(item[0]) else 0)
    return '\n'.join(f'{value}: {name}' for value, name in ordered)


def parse_labels(text, track) -> dict:
    """
    Parse value names typed one per line as 'value: name'. Returns the labels map, keyed by the value as text.
    """
    low, high = track_min(track), track_max(track)
    labels = {}
    issues = []
    for raw_line in (text or '').splitlines():
        line = raw_line.strip()
        if not line:
            continue
        value_text, separator, name = line.partition(':')
        value_text, name = value_text.strip(), name.strip()
        if not separator or not name or not INTEGER_PATTERN.fullmatch(value_text):
            issues.append(ConfigIssue('label-format', {'line': line}))
            continue
        value = int(value_text)
        if value < low or (high is not None and value > high):
            issues.append(ConfigIssue('label-range', {'line': line}))
        elif len(name) > ProgressionLimits.NAME_LENGTH:
            issues.append(ConfigIssue('label-length', {'line': line, 'max': ProgressionLimits.NAME_LENGTH}))
        elif str(value) in labels:
            issues.append(ConfigIssue('label-duplicate', {'line': line}))
        else:
            labels[str(value)] = name
    if issues:
        raise ConfigInputError(issues)
    return labels


def format_table(track, mode: str = TABLE_MODE_TOTALS) -> str:
    """
    Build the text for the derivation table modal: one 'value: amount' line per step. A track with no table yet
    gets a skeleton with the amounts left blank.
    """
    low, high = track_min(track), track_max(track)
    thresholds = (track.get(ProgressionFields.DERIVED_FROM) or {}).get(ProgressionFields.THRESHOLDS)
    if not thresholds:
        last = low if high is None else min(high, low + ProgressionLimits.MAX_THRESHOLDS - 1)
        return '\n'.join(f'{value}: {0 if value == low else ""}'.rstrip() for value in range(low, last + 1))
    lines = []
    previous = 0
    for index, amount in enumerate(thresholds):
        shown = amount - previous if mode == TABLE_MODE_PER_STEP and index else amount
        lines.append(f'{low + index}: {shown}')
        previous = amount
    return '\n'.join(lines)


def parse_table(text, track, mode: str = TABLE_MODE_TOTALS) -> list:
    """
    Parse a derivation table typed one step per line as 'value: amount' into cumulative thresholds.

    Values must run consecutively from the track's minimum. In per-step mode each amount after the first is
    the cost of that step, and the result is converted to running totals.
    """
    low = track_min(track)
    issues = []
    amounts = []
    for raw_line in (text or '').splitlines():
        line = raw_line.strip()
        if not line:
            continue
        value_text, separator, amount_text = line.partition(':')
        value_text, amount_text = value_text.strip(), amount_text.strip()
        if not separator or not INTEGER_PATTERN.fullmatch(value_text) or not INTEGER_PATTERN.fullmatch(amount_text):
            issues.append(ConfigIssue('table-format', {'line': line}))
            continue
        expected = low + len(amounts)
        if int(value_text) != expected:
            issues.append(ConfigIssue('table-order', {'line': line, 'expected': expected}))
            continue
        amounts.append(int(amount_text))

    if not issues and not amounts:
        issues.append(ConfigIssue('table-empty'))
    if not issues and len(amounts) > ProgressionLimits.MAX_THRESHOLDS:
        issues.append(ConfigIssue('table-too-long', {'max': ProgressionLimits.MAX_THRESHOLDS}))
    if issues:
        raise ConfigInputError(issues)

    if mode == TABLE_MODE_PER_STEP:
        totals = []
        running = 0
        for index, amount in enumerate(amounts):
            if index and amount < 1:
                raise ConfigInputError(ConfigIssue('table-step-positive', {'value': low + index}))
            running = amount if index == 0 else running + amount
            totals.append(running)
        amounts = totals
    for index in range(1, len(amounts)):
        if amounts[index] <= amounts[index - 1]:
            raise ConfigInputError(ConfigIssue('table-ascending', {'value': low + index}))
    if any(abs(amount) > ProgressionLimits.MAX_VALUE for amount in amounts):
        raise ConfigInputError(ConfigIssue('table-too-large'))
    return amounts


def preset_ids() -> list:
    return list(PRESETS)


def preset_default_names(preset_id, locale) -> list:
    return [t(locale, f'progression-preset-track-{entry["nameId"]}') for entry in PRESETS[preset_id]]


def build_preset_tracks(preset_id, locale, names=None) -> list:
    """
    Build a preset's tracks with localised names, value names and abbreviations. Names may be overridden in
    preset order; a blank override keeps the default.
    """
    defaults = preset_default_names(preset_id, locale)
    tracks = []
    for index, entry in enumerate(PRESETS[preset_id]):
        override = (names[index] if names and index < len(names) else '') or ''
        track = {
            ProgressionFields.KEY: entry['key'],
            ProgressionFields.NAME: override.strip() or defaults[index],
            ProgressionFields.ABBR: (
                t(locale, f'progression-preset-abbr-{entry["abbrId"]}') if entry.get('abbrId') else None
            ),
            ProgressionFields.MIN: entry['min'],
            ProgressionFields.MAX: entry['max'],
            ProgressionFields.HIDDEN: False
        }
        if 'labelIds' in entry:
            track[ProgressionFields.LABELS] = {
                str(entry['min'] + offset): t(locale, f'progression-preset-label-{label_id}')
                for offset, label_id in enumerate(entry['labelIds'])
            }
        if 'derivedFrom' in entry:
            track[ProgressionFields.DERIVED_FROM] = copy.deepcopy(entry['derivedFrom'])
        else:
            track[ProgressionFields.DEFAULT] = entry['default']
            track[ProgressionFields.AWARD_VIA] = list(AwardSource.AWARDABLE)
        tracks.append(track)
    return tracks


def add_tracks(config, tracks) -> dict:
    return with_tracks(config, copy.deepcopy(get_tracks(config)) + copy.deepcopy(tracks))


def prepare_import(data) -> dict:
    """
    Turn uploaded JSON into a configuration to validate. Accepts a full configuration object or a bare list
    of tracks, and drops the server id an export may carry.
    """
    if isinstance(data, list):
        data = {ProgressionFields.TRACKS: data}
    if not isinstance(data, dict):
        return data
    prepared = {name: value for name, value in data.items() if name != CommonFields.ID}
    prepared.setdefault(ProgressionFields.VERSION, ProgressionLimits.CONFIG_VERSION)
    return prepared


def export_config(config) -> dict:
    return {
        ProgressionFields.VERSION: ProgressionLimits.CONFIG_VERSION,
        ProgressionFields.TRACKS: copy.deepcopy(get_tracks(config))
    }


def diff_configs(old, new) -> dict:
    """
    Compare two configurations by track key. Returns the names of tracks added, changed and removed.
    """
    old_tracks = {track.get(ProgressionFields.KEY): track for track in get_tracks(old)}
    new_tracks = {track.get(ProgressionFields.KEY): track for track in get_tracks(new)}
    old_order = [key for key in old_tracks if key in new_tracks]
    new_order = [key for key in new_tracks if key in old_tracks]

    def name_of(track):
        return track.get(ProgressionFields.NAME, track.get(ProgressionFields.KEY))

    return {
        'added': [name_of(track) for key, track in new_tracks.items() if key not in old_tracks],
        'changed': [name_of(track) for key, track in new_tracks.items()
                    if key in old_tracks and old_tracks[key] != track],
        'removed': [name_of(track) for key, track in old_tracks.items() if key not in new_tracks],
        'reordered': old_order != new_order
    }


def _reward_track_maps(quest) -> list:
    rewards = quest.get(QuestFields.REWARDS) or {}
    return [bucket.get(RewardFields.TRACKS) or {} for bucket in rewards.values() if isinstance(bucket, dict)]


async def get_saved_reward_tracks(bot, guild_id) -> dict:
    """
    Collect every track key referenced by this server's saved rewards, grouped by where it is saved.

    Returns the GM rewards keys, the roleplay rewards keys, and for quests a map of key to the number of quests
    that reference it.
    """
    gm_rewards = await get_cached_data(
        bot=bot, mongo_database=bot.gdb, collection_name=DatabaseCollections.GM_REWARDS,
        query={CommonFields.ID: guild_id}
    ) or {}
    roleplay = await get_cached_data(
        bot=bot, mongo_database=bot.gdb, collection_name=DatabaseCollections.ROLEPLAY_CONFIG,
        query={CommonFields.ID: guild_id}
    ) or {}
    quest_counts = {}
    async for quest in bot.gdb[DatabaseCollections.QUESTS].find({QuestFields.GUILD_ID: guild_id}):
        for key in {key for track_map in _reward_track_maps(quest) for key in track_map}:
            quest_counts[key] = quest_counts.get(key, 0) + 1
    return {
        REFERENCE_GM_REWARDS: set((gm_rewards.get(RewardFields.TRACKS) or {})),
        REFERENCE_ROLEPLAY: set(((roleplay.get(RoleplayFields.REWARDS) or {}).get(RewardFields.TRACKS) or {})),
        REFERENCE_QUESTS: quest_counts
    }


def references_to(saved: dict, key) -> dict:
    return {
        REFERENCE_GM_REWARDS: key in saved[REFERENCE_GM_REWARDS],
        REFERENCE_ROLEPLAY: key in saved[REFERENCE_ROLEPLAY],
        REFERENCE_QUESTS: saved[REFERENCE_QUESTS].get(key, 0)
    }


def find_reward_warnings(config, saved: dict) -> list:
    """
    List saved rewards that would be skipped at payout: the track was deleted, is now calculated, or can no
    longer be awarded that way. Each entry is (where, key or track name, reason).
    """
    surfaces = (
        (REFERENCE_GM_REWARDS, saved[REFERENCE_GM_REWARDS], AwardSource.QUEST),
        (REFERENCE_ROLEPLAY, saved[REFERENCE_ROLEPLAY], AwardSource.ROLEPLAY),
        (REFERENCE_QUESTS, saved[REFERENCE_QUESTS], AwardSource.QUEST),
    )
    warnings = []
    for where, keys, source in surfaces:
        for key in sorted(keys):
            track = find_track(config, key)
            if track is None:
                warnings.append((where, key, WARNING_UNDEFINED))
            elif is_derived(track):
                warnings.append((where, track[ProgressionFields.NAME], WARNING_DERIVED))
            elif not is_awardable(track, source):
                warnings.append((where, track[ProgressionFields.NAME], WARNING_SOURCE))
    return warnings


def _tracks_path(character_id, guild_id, key=None) -> str:
    path = (f'{CharacterFields.CHARACTERS}.{character_id}.{CharacterFields.ATTRIBUTES}'
            f'.{CharacterFields.TRACKS}.{guild_id}')
    return f'{path}.{key}' if key else path


async def _characters_with_guild_tracks(bot, guild_id):
    guild_key = str(guild_id)
    async for document in bot.mdb[DatabaseCollections.CHARACTERS].find({}):
        for character_id, character in (document.get(CharacterFields.CHARACTERS) or {}).items():
            if not isinstance(character, dict):
                continue
            tracks = ((character.get(CharacterFields.ATTRIBUTES) or {}).get(CharacterFields.TRACKS) or {})
            stored = tracks.get(guild_key)
            if isinstance(stored, dict) and stored:
                yield document[CommonFields.ID], character_id, character, stored


async def _write_character_fields(bot, player_id, set_fields=None, unset_fields=None):
    update = {}
    if set_fields:
        update['$set'] = set_fields
    if unset_fields:
        update['$unset'] = {path: '' for path in unset_fields}
    await update_cached_data(
        bot=bot, mongo_database=bot.mdb, collection_name=DatabaseCollections.CHARACTERS,
        query={CommonFields.ID: player_id}, update_data=update, upsert=False
    )


async def count_characters_with_track(bot, guild_id, key) -> int:
    """
    Count the characters holding a stored value for a track in this server. This scans every player document,
    so call it only when an admin asks for it.
    """
    count = 0
    async for _, _, _, stored in _characters_with_guild_tracks(bot, guild_id):
        if key in stored:
            count += 1
    return count


async def clear_track_values(bot, guild_id, key) -> int:
    cleared = 0
    async for player_id, character_id, _, stored in _characters_with_guild_tracks(bot, guild_id):
        if key in stored:
            await _write_character_fields(bot, player_id, unset_fields=[_tracks_path(character_id, guild_id, key)])
            cleared += 1
    return cleared


async def seed_source_from_values(bot, guild_id, config, key) -> int:
    """
    After a track becomes calculated, raise each character's source value to the amount needed for the value
    they already held. Nobody's source value is lowered. Returns the number of characters changed.
    """
    track = find_track(config, key)
    source_key = track[ProgressionFields.DERIVED_FROM][ProgressionFields.SOURCE_TRACK]
    source = find_track(config, source_key)
    if source is None or is_derived(source):
        return 0
    changed = 0
    async for player_id, character_id, character, stored in _characters_with_guild_tracks(bot, guild_id):
        held = stored.get(key)
        if not isinstance(held, int) or isinstance(held, bool):
            continue
        needed = required_source_value(track, clamp_value(track, held))
        if needed is None:
            continue
        current = resolve_values(config, character, guild_id)[source_key]
        target = clamp_value(source, needed)
        if target > current:
            await _write_character_fields(
                bot, player_id, set_fields={_tracks_path(character_id, guild_id, source_key): target}
            )
            changed += 1
    return changed


async def snapshot_derived_values(bot, guild_id, config, key) -> int:
    """
    Before a calculated track becomes awarded again, store each character's current calculated value so it is
    kept. Only characters with stored progression in this server are considered. Returns the number written.
    """
    track = find_track(config, key)
    written = 0
    async for player_id, character_id, character, stored in _characters_with_guild_tracks(bot, guild_id):
        value = resolve_values(config, character, guild_id).get(key)
        if value is None or stored.get(key) == value:
            continue
        if key not in stored and value == track_min(track):
            continue
        await _write_character_fields(
            bot, player_id, set_fields={_tracks_path(character_id, guild_id, key): value}
        )
        written += 1
    return written


def format_range(locale, track) -> str:
    low, high = track_min(track), track_max(track)
    if high is None:
        return t(locale, 'progression-range-open', min=low)
    return t(locale, 'progression-range-closed', min=low, max=high)


def format_award_via(locale, track) -> str:
    sources = [source for source in AwardSource.AWARDABLE if source in track_award_via(track)]
    if not sources:
        return t(locale, 'progression-award-via-none')
    names = ', '.join(t(locale, f'progression-source-{source}') for source in sources)
    return t(locale, 'progression-award-via', sources=names)


def format_track_heading(locale, track, name=None) -> str:
    """
    One line describing a track: name, abbreviation, range, and whether it is hidden. The caller may pass the
    name already escaped for display.
    """
    name = name if name is not None else track.get(ProgressionFields.NAME, '')
    abbr = track.get(ProgressionFields.ABBR)
    parts = [f'**{name}** ({abbr})' if abbr else f'**{name}**', format_range(locale, track)]
    if is_hidden(track):
        parts.append(t(locale, 'progression-label-hidden'))
    return ' · '.join(parts)


def format_track_source_line(locale, config, track) -> str:
    if not is_derived(track):
        return format_award_via(locale, track)
    source = find_track(config, track[ProgressionFields.DERIVED_FROM].get(ProgressionFields.SOURCE_TRACK))
    source_name = source[ProgressionFields.NAME] if source else t(locale, 'common-label-unknown')
    return t(locale, 'progression-derived-from', source=source_name)


def format_table_preview(locale, track, max_rows: int = 6) -> str:
    """
    A short one-line summary of a derivation table, for the Manage Track view.
    """
    derivation = track.get(ProgressionFields.DERIVED_FROM) or {}
    thresholds = derivation.get(ProgressionFields.THRESHOLDS) or []
    low = track_min(track)
    shown = ' · '.join(
        t(locale, 'progression-table-row', value=low + index, amount=amount)
        for index, amount in enumerate(thresholds[:max_rows])
    )
    if len(thresholds) > max_rows:
        shown = t(locale, 'progression-table-more', rows=shown, count=len(thresholds))
    then_every = derivation.get(ProgressionFields.THEN_EVERY)
    if then_every:
        shown = t(locale, 'progression-table-then-every', rows=shown, amount=then_every)
    return shown


def format_references(locale, references: dict) -> str:
    parts = []
    if references[REFERENCE_GM_REWARDS]:
        parts.append(t(locale, 'progression-used-by-gm-rewards'))
    if references[REFERENCE_ROLEPLAY]:
        parts.append(t(locale, 'progression-used-by-roleplay'))
    if references[REFERENCE_QUESTS]:
        parts.append(t(locale, 'progression-used-by-quests', count=references[REFERENCE_QUESTS]))
    if not parts:
        return t(locale, 'progression-used-by-nothing')
    return t(locale, 'progression-used-by', places=', '.join(parts))


def format_diff(locale, diff: dict) -> str:
    lines = []
    for kind in ('added', 'changed', 'removed'):
        if diff[kind]:
            lines.append(t(locale, f'progression-import-{kind}', count=len(diff[kind]), names=', '.join(diff[kind])))
    if diff['reordered']:
        lines.append(t(locale, 'progression-import-reordered'))
    return '\n'.join(lines) if lines else t(locale, 'progression-import-no-changes')


def paginate_by_length(texts, max_items: int, max_characters: int) -> list:
    """
    Split a list of text blocks into pages, each holding at most max_items blocks and max_characters characters.
    A block is never split; one longer than the limit gets a page to itself. Returns a list of pages, each a
    list of indexes into the input.
    """
    pages = []
    current = []
    used = 0
    for index, text in enumerate(texts):
        if current and (len(current) >= max_items or used + len(text) > max_characters):
            pages.append(current)
            current, used = [], 0
        current.append(index)
        used += len(text)
    if current:
        pages.append(current)
    return pages or [[]]
