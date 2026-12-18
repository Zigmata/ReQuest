from ReQuest.utilities.constants import ProgressionFields, RequirementLimits
from ReQuest.utilities.exceptions import UserFeedbackError
from ReQuest.utilities.localizer import t
from ReQuest.utilities.progression import (
    _is_integer, check_requirements, find_track, format_value, is_hidden, resolve_values, track_max, track_min
)
from ReQuest.utilities.progression_config import ConfigInputError, ConfigIssue, parse_integer

TRACK = ProgressionFields.SOURCE_TRACK
LOW = ProgressionFields.MIN
HIGH = ProgressionFields.MAX


def clean_requirements(raw) -> list:
    """
    Return the usable entries of a saved requirements list.
    """
    cleaned = []
    seen = set()
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict) or not isinstance(entry.get(TRACK), str) or entry[TRACK] in seen:
            continue
        bounds = {name: entry[name] for name in (LOW, HIGH) if _is_integer(entry.get(name))}
        if not bounds:
            continue
        seen.add(entry[TRACK])
        cleaned.append({TRACK: entry[TRACK], **bounds})
    return cleaned[:RequirementLimits.PER_TARGET]


def parse_requirement(track, minimum_text, maximum_text) -> dict:
    """
    Build one requirement from the text typed for its minimum and maximum.
    """
    issues = []
    bounds = {}
    for name, text, code in ((LOW, minimum_text, 'requirement-minimum'), (HIGH, maximum_text, 'requirement-maximum')):
        try:
            value = parse_integer(text, code, allow_blank=True)
        except ConfigInputError as error:
            issues.extend(error.issues)
            continue
        if value is not None:
            bounds[name] = value
    if issues:
        raise ConfigInputError(issues)
    if not bounds:
        raise ConfigInputError(ConfigIssue('requirement-empty'))
    if LOW in bounds and HIGH in bounds and bounds[LOW] > bounds[HIGH]:
        raise ConfigInputError(ConfigIssue('requirement-order'))
    return {TRACK: track[ProgressionFields.KEY], **bounds}


def set_requirement(requirements, entry) -> list:
    """
    Add a requirement or replace the one already set for the same track.
    """
    updated = [dict(existing) for existing in clean_requirements(requirements)]
    for index, existing in enumerate(updated):
        if existing[TRACK] == entry[TRACK]:
            updated[index] = entry
            return updated
    return [*updated, entry]


def remove_requirement(requirements, key) -> list:
    return [entry for entry in clean_requirements(requirements) if entry[TRACK] != key]


def format_range(locale, track, requirement) -> str:
    low, high = requirement.get(LOW), requirement.get(HIGH)
    if low is not None and high is not None:
        if low == high:
            return t(locale, 'progression-requirement-exactly', value=format_value(locale, track, low))
        return t(locale, 'progression-requirement-between', min=format_value(locale, track, low),
                 max=format_value(locale, track, high))
    if low is not None:
        return t(locale, 'progression-requirement-at-least', value=format_value(locale, track, low))
    return t(locale, 'progression-requirement-at-most', value=format_value(locale, track, high))


def out_of_range(track, requirement) -> bool:
    """
    :returns: True if the specified requirement value is out of bounds for the track it references.
    """
    low, high = requirement.get(LOW), requirement.get(HIGH)
    top = track_max(track)
    return (high is not None and high < track_min(track)) or (low is not None and top is not None and low > top)


def requirement_lines(locale, config, requirements, public: bool = True) -> list:
    """
    Parses the requirements into a list.
    """
    lines = []
    for requirement in clean_requirements(requirements):
        track = find_track(config, requirement[TRACK])
        if track is None or (public and is_hidden(track)):
            continue
        line = t(locale, 'progression-requirement-line', name=track[ProgressionFields.NAME],
                 range=format_range(locale, track, requirement))
        lines.append(t(locale, 'progression-line-hidden', line=line) if is_hidden(track) else line)
    return lines


def unmet_requirements(config, character, guild_id, requirements) -> tuple:
    """
    Check one character against a requirements list.

    :returns: The unmet requirements and the character's current values.
    """
    values = resolve_values(config, character, guild_id)
    return check_requirements(config, values, clean_requirements(requirements)), values


def failure_lines(locale, config, values, unmet) -> list:
    """
    Describe unmet requirements for the player, with their current value.
    """
    lines = []
    hidden = False
    for requirement in unmet:
        track = find_track(config, requirement[TRACK])
        if track is None:
            continue
        if is_hidden(track):
            hidden = True
            continue
        lines.append(t(
            locale, 'progression-requirement-unmet', name=track[ProgressionFields.NAME],
            range=format_range(locale, track, requirement),
            current=format_value(locale, track, values[requirement[TRACK]])
        ))
    if hidden:
        lines.append(t(locale, 'progression-requirement-unmet-hidden'))
    return lines


def requirements_error(locale, heading: str, config, values, unmet) -> UserFeedbackError:
    lines = failure_lines(locale, config, values, unmet)
    return UserFeedbackError('\n'.join([heading, *(f'- {line}' for line in lines)]))


def check_character(locale, heading: str, config, character, guild_id, requirements):
    """
    Raise the failure message when the character does not meet the requirements.
    """
    if not requirements:
        return
    unmet, values = unmet_requirements(config, character, guild_id, requirements)
    if unmet:
        raise requirements_error(locale, heading, config, values, unmet)


__all__ = [
    'check_character', 'clean_requirements', 'failure_lines', 'format_range', 'out_of_range', 'parse_requirement',
    'remove_requirement', 'requirement_lines', 'requirements_error', 'set_requirement', 'unmet_requirements'
]
