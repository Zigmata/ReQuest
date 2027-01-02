## Progression module strings

progression-number = { $value }
progression-default-xp-name = Experience Points
progression-default-xp-abbr = XP

## Reward and adjustment lines

progression-line-award = { $name }: { $change } (total { $total })
progression-line-award-progress = { $name }: { $change } ({ $current }/{ $needed } to { $target })
progression-line-set = { $name }: set to { $total } (was { $before })
progression-line-unchanged = { $name }: no change (total { $total })
progression-line-derived = { $name }: { $before } → { $after }
progression-line-not-applied-max = { $name }: no change (Cannot go above maximum of { $limit })
progression-line-not-applied-min = { $name }: no change (Cannot go below minimum of { $limit })
progression-line-limited-max = { $name }: { $applied } (Cannot go above maximum of { $limit })
progression-line-limited-min = { $name }: { $applied } (Cannot go below minimum of { $limit })
progression-line-skipped-undefined = { $name }: not awarded (this track no longer exists)
progression-line-skipped-derived = { $name }: not awarded (it is now calculated from another track)
progression-line-skipped-source = { $name }: not awarded (it can't be awarded this way on this server)
progression-line-hidden = { $line } (hidden)
progression-target = { $name } { $value }

## Reward input errors

progression-input-error-format = "{ $line }" is not in the form Name: amount.
progression-input-error-unknown = "{ $name }" is not a progression track you can use here. Available: { $valid }
progression-input-error-unknown-none = "{ $name }" is not a progression track you can use here. No tracks are available.
progression-input-error-derived = { $name } is calculated from { $source }. Award that instead.
progression-input-error-source-gm = { $name } can't be adjusted directly by GMs on this server.
progression-input-error-source-quest = { $name } can't be awarded through quests on this server.
progression-input-error-source-roleplay = { $name } can't be awarded through roleplay on this server.
progression-input-error-duplicate = { $name } is listed more than once: "{ $line }"
progression-input-error-number = "{ $line }": the amount must be a whole number, without thousands separators.
progression-input-error-negative = "{ $line }": the amount can't be negative here.
progression-input-error-set = "{ $line }": setting an exact value with = is only available in Modify Player.
progression-input-error-too-large = "{ $line }": the amount is too large.

## Configuration validation errors

progression-validation-entry = { $path }: { $message }
progression-validation-config-not-object = the configuration must be a JSON object
progression-validation-tracks-not-list = must be a list of tracks
progression-validation-too-many-tracks = a server can have at most { $max } tracks
progression-validation-track-not-object = each track must be a JSON object
progression-validation-unknown-field = "{ $field }" is not a recognised field
progression-validation-version-unsupported = only version { $version } is supported
progression-validation-key-invalid = must be 1 to { $max } characters using only lower-case letters, digits and underscores
progression-validation-key-duplicate = the key "{ $key }" is used by more than one track
progression-validation-name-invalid = must be text of 1 to { $max } characters
progression-validation-abbr-invalid = must be text of 1 to { $max } characters, or left out
progression-validation-name-duplicate = "{ $name }" is already used as a name or abbreviation
progression-validation-integer-required = must be a whole number
progression-validation-number-out-of-bounds = must be between -{ $max } and { $max }
progression-validation-max-below-min = the maximum can't be lower than the minimum
progression-validation-default-out-of-range = the starting value must lie between the minimum and the maximum
progression-validation-default-on-derived = a calculated track has no starting value
progression-validation-award-via-on-derived = a calculated track can't be awarded directly
progression-validation-award-via-invalid = must be a list containing only "gm", "quest" and "roleplay"
progression-validation-labels-invalid = must be an object of value names
progression-validation-label-key-invalid = "{ $key }" is not a whole number within the track's range
progression-validation-label-name-invalid = the name for { $key } must be text of 1 to { $max } characters
progression-validation-hidden-invalid = must be true or false
progression-validation-derived-not-object = must be a JSON object
progression-validation-source-missing = the track "{ $key }" does not exist
progression-validation-source-self = a track can't be calculated from itself
progression-validation-cycle = these tracks are calculated from each other in a loop
progression-validation-thresholds-invalid = must be a list of 1 to { $max } whole numbers
progression-validation-thresholds-not-ascending = each number must be higher than the one before it
progression-validation-then-every-invalid = must be a whole number of 1 or more, or left out
progression-validation-progress-display-invalid = must be "total" or "perStep"
progression-validation-derived-max-mismatch = the maximum must be { $expected } to match the table, or set thenEvery
progression-validation-legacy-track-invalid = must be the key of a track, or left out

## Configuration input errors

progression-config-error-minimum = The minimum must be a whole number.
progression-config-error-maximum = The maximum must be a whole number, or blank for no maximum.
progression-config-error-default = The starting value must be a whole number, or blank to start at the minimum.
progression-config-error-then-every = "Then every" must be a whole number of 1 or more, or blank.
progression-config-error-label-format = "{ $line }" is not in the form value: name.
progression-config-error-label-range = "{ $line }": the value is outside this track's range.
progression-config-error-label-length = "{ $line }": the name can be at most { $max } characters.
progression-config-error-label-duplicate = "{ $line }": this value is listed more than once.
progression-config-error-table-format = "{ $line }" is not in the form value: amount, using whole numbers.
progression-config-error-table-order = "{ $line }": expected the row for { $expected } here. Rows must run in order with none skipped.
progression-config-error-table-empty = The table needs at least one row.
progression-config-error-table-too-long = The table can have at most { $max } rows.
progression-config-error-table-step-positive = The cost to reach { $value } must be 1 or more.
progression-config-error-table-ascending = The amount for { $value } must be higher than the row before it.
progression-config-error-table-too-large = One of the amounts is too large.

## Presets

progression-preset-name-dnd5e_milestone = D&D 5e (milestone levels)
progression-preset-name-dnd5e_experience = D&D 5e (experience points)
progression-preset-name-pathfinder2e = Pathfinder 2e
progression-preset-name-lancer = LANCER
progression-preset-name-savage_worlds = Savage Worlds
progression-preset-desc-dnd5e_milestone = Level 1 to 20, awarded directly.
progression-preset-desc-dnd5e_experience = Experience Points, with Level 1 to 20 calculated from them.
progression-preset-desc-pathfinder2e = Experience, with a new Level every 1,000.
progression-preset-desc-lancer = License Level 0 to 12, awarded directly.
progression-preset-desc-savage_worlds = Advances, with Rank calculated from them.
progression-preset-track-level = Level
progression-preset-track-experience = Experience Points
progression-preset-track-license-level = License Level
progression-preset-track-advances = Advances
progression-preset-track-rank = Rank
progression-preset-abbr-level = Lv
progression-preset-abbr-experience = XP
progression-preset-abbr-license-level = LL
progression-preset-abbr-advances = Adv
progression-preset-label-novice = Novice
progression-preset-label-seasoned = Seasoned
progression-preset-label-veteran = Veteran
progression-preset-label-heroic = Heroic
progression-preset-label-legendary = Legendary

## Shared

progression-btn-fix = Fix
progression-btn-cancel = Cancel
progression-label-hidden = Hidden
progression-range-open = { $min }+
progression-range-closed = { $min } to { $max }
progression-source-gm = GM adjustments
progression-source-quest = Quests
progression-source-roleplay = Roleplay
progression-source-long-gm = GM adjustments (Modify Player)
progression-source-long-quest = Quest rewards
progression-source-long-roleplay = Roleplay rewards
progression-award-via = Awarded via { $sources }
progression-award-via-none = Not awarded by anything (admins can still adjust it)
progression-derived-from = Calculated from { $source }

## Configuration: track list

progression-menu-name = Progression
progression-menu-desc = Define progression systems such as experience, levels, etc.
progression-title-list = {"**"}Server Configuration - Progression{"**"}
progression-desc-list =
    Define the progression systems your server will use. You can use these menus to define custom tracks, load a common system preset, or import a JSON configuration.
    Tracks: { $count } of { $max }
progression-msg-no-tracks = No tracks have been set up yet.
progression-btn-add-track = Add Track
progression-btn-presets = Presets
progression-btn-import = Import JSON
progression-btn-export = Export JSON
progression-btn-example = Example JSON
progression-msg-export = Here is this server's progression configuration.
progression-msg-example = Here is an example progression file. Edit it and upload it with Import JSON.
progression-legacy-review =
    {"**"}Check your experience track{"**"}
    ReQuest found that this server used experience points before progression tracks existed, and created this track for you: {"**"}{ $name }{"**"} ({ $abbr })
    Your players' experience has been carried over. You can choose to keep the default name and abbreviation, or customize as you like.
progression-btn-legacy-keep = Keep "{ $name }"

## Configuration: managing one track

progression-title-manage = {"**"}Manage Track: { $name }{"**"}
progression-msg-track-missing = This track no longer exists.
progression-error-track-missing = This track no longer exists. Go back to the Progression menu to see the current tracks.
progression-detail-abbr = {"**"}Abbreviation:{"**"} { $abbr }
progression-detail-range = {"**"}Range:{"**"} { $range }
progression-detail-default = {"**"}Default Value:{"**"} { $value }
progression-detail-labels = {"**"}Value Names:{"**"}
progression-detail-calculated-from = {"**"}Calculated From:{"**"} { $source }
progression-used-by = {"**"}Used by:{"**"}
progression-used-by-gm-rewards = GM rewards
progression-used-by-roleplay = Roleplay rewards
progression-used-by-quests = { $count ->
        [one] 1 quest
       *[other] { $count } quests
    }
progression-btn-edit-details = Edit Details
progression-btn-value-names = Value Names
progression-desc-award-via = Where this track can be awarded:
progression-select-placeholder-award-via = Choose where this track can be awarded
progression-desc-hidden = A hidden track is visible to GMs and admins only. Players never see it or its changes.
progression-btn-hidden-on = Hidden: On
progression-btn-hidden-off = Hidden: Off
progression-desc-derivation-none = This track is awarded directly. It can instead be calculated from another track, the way Level is calculated from Experience Points.
progression-btn-derive = Calculate from Track
progression-btn-edit-table = Edit Table
progression-btn-change-source = Change Source
progression-btn-stop-deriving = Stop Calculating
progression-error-delete-has-dependents =
    This track can't be deleted because other tracks are calculated from it:
    { $names }
    Change or delete those first.

## Configuration: prompts in the Manage Track view

progression-prompt-source = Choose the track that { $name } is calculated from.
progression-select-placeholder-source = Choose a source track
progression-prompt-delete =
    {"**"}Delete { $name }?{"**"}
    Rewards and players currently holding progress in this track will no longer see them or be able to use the accrued values. This deletion is permanent, but if you re-create a track with the same name later, the old values will persist.
progression-modal-title-delete = Delete Track
progression-modal-label-delete = Delete this track?
progression-prompt-leftover =
    {"**"}Earlier values found{"**"}
    { $count ->
        [one] 1 character already has a value
       *[other] { $count } characters already have a value
    } stored for { $name }, from a track that used the same key before. Keep those values, or clear them so everyone starts fresh.
progression-btn-leftover-keep = Keep Values
progression-btn-leftover-clear = Start Fresh
progression-modal-title-clear = Clear Stored Values
progression-modal-label-clear = Permanently clear these values?
progression-prompt-seed =
    {"**"}Existing values{"**"}
    { $count ->
        [one] 1 character had a value
       *[other] { $count } characters had a value
    } for { $name } before it became calculated.
    {"**"}Keep Their Values{"**"} raises each character's { $source } to the amount their old value needs. Nobody's { $source } is lowered.
    {"**"}Recalculate{"**"} leaves { $source } alone, so { $name } is worked out from what each character has now.
progression-btn-seed = Keep Their Values
progression-btn-recalculate = Recalculate
progression-modal-title-seed = Keep Existing Values
progression-modal-label-seed = Raise source values to match?
progression-prompt-stop =
    {"**"}Stop calculating { $name }?{"**"}
    It becomes a track that is awarded directly.
    {"**"}Keep Current Values{"**"} stores what each character has now.
    {"**"}Reset Everyone{"**"} starts every character at the minimum.
progression-btn-stop-keep = Keep Current Values
progression-btn-stop-reset = Reset Everyone
progression-modal-title-stop = Stop Calculating
progression-modal-label-stop-keep = Store everyone's current value?
progression-modal-label-stop-reset = Reset every character to the minimum?

## Configuration: modals

progression-modal-title-add-track = Add Track
progression-modal-title-edit-track = Edit Track Details
progression-modal-label-name = Name
progression-modal-label-abbr = Abbreviation (optional)
progression-modal-label-min = Minimum value
progression-modal-label-max = Maximum value
progression-modal-placeholder-max = Leave blank for no maximum
progression-modal-label-default = Starting value
progression-modal-placeholder-default = Leave blank to start at the minimum
progression-modal-title-value-names = Value Names
progression-modal-label-value-names = One per line, as value: name
progression-modal-placeholder-value-names = { $value }: Novice
progression-modal-title-table = Calculation Table
progression-modal-label-table = One row per value, as value: amount
progression-modal-placeholder-table = { $value }: 0
progression-modal-label-then-every = Then one more every (optional)
progression-modal-placeholder-then-every = Leave blank to stop at the last row
progression-modal-label-table-mode = The amounts above are
progression-modal-table-mode-totals = Running Totals: The total amount needed for each value.
progression-modal-table-mode-perStep = Cost of Each Step: The amount needed to progress from the previous value.
progression-modal-title-rename-legacy = Rename Experience Track

## Configuration: presets

progression-title-presets = {"**"}Server Configuration - Progression Presets{"**"}
progression-desc-presets = Choose a system to start from. You can rename its tracks before they are added, and change anything afterwards.
progression-select-placeholder-preset = Choose a preset
progression-modal-title-preset-names = Name the Tracks
progression-modal-label-preset-name = Name for { $name }
progression-desc-preset-preview = {"**"}{ $preset }{"**"} will add these tracks:
progression-btn-preset-confirm = Add These Tracks

## Configuration: JSON import

progression-modal-title-import = Import Progression JSON
progression-title-import = {"**"}Server Configuration - Import Progression{"**"}
progression-desc-import-preview = Importing replaces this server's whole progression configuration with the uploaded file. Character values are never deleted: a removed track's values are kept and come back if the track is added again.
progression-import-added = { $count ->
        [one] Adds 1 track
       *[other] Adds { $count } tracks
    }: { $names }
progression-import-changed = { $count ->
        [one] Changes 1 track
       *[other] Changes { $count } tracks
    }: { $names }
progression-import-removed = { $count ->
        [one] Removes 1 track
       *[other] Removes { $count } tracks
    }: { $names }
progression-import-reordered = Changes the order of the tracks.
progression-import-no-changes = The file matches the current configuration. Nothing would change.
progression-btn-import-confirm = Replace Configuration
progression-error-import-invalid =
    { $count ->
        [one] The file has 1 problem
       *[other] The file has { $count } problems
    } and was not imported:
    { $errors }

## Reward forms: shared by quest rewards, GM rewards, roleplay rewards and Modify Player

progression-reward-label-progression = Progression (name: amount)
progression-reward-label-currency = Currency (name: amount)
progression-reward-label-items = Items (name: quantity)
progression-reward-placeholder-line = { $name }: { $amount }
progression-reward-placeholder-items = Healing Potion: 2
progression-reward-error-format = "{ $line }" is not in the form Name: amount.
progression-reward-error-currency-amount = "{ $line }": the amount must be a number.
progression-reward-error-currency-negative = "{ $line }": the amount can't be negative here.
progression-reward-error-currency-unknown = "{ $name }" is not a currency on this server. Available: { $valid }. If it is an item, put it in the Items field.
progression-reward-error-currency-unknown-none = "{ $name }" is not a currency, because this server has no currencies set up. If it is an item, put it in the Items field.
progression-reward-error-track-in-wrong-field = { $name } is a progression track. Put it in the Progression field.
progression-reward-error-item-quantity = "{ $line }": the quantity must be a whole number.
progression-reward-error-item-negative = "{ $line }": the quantity can't be negative here.
progression-reward-line-track = { $name }: { $amount }
progression-reward-line-item = { $name }: { $quantity }
progression-reward-flag-derived = { $line } ⚠️ calculated track, will be skipped
progression-reward-flag-source = { $line } ⚠️ Unable to award via { $source ->
        [gm] GM adjustments
        [roleplay] roleplay
       *[quest] quests
    }
progression-reward-flag-undefined = { $line } ⚠️ deleted track, will be skipped
progression-reward-moved-to-currency = The { $lines } you specified { $count ->
        [one] was
       *[other] were
    } saved as currency.

## Quest rewards screen

progression-rewards-title = **Quest Rewards - { $questTitle }**
progression-rewards-heading-each = **Each Party Member Receives**
progression-rewards-heading-split = **Split Among the Party** ({ $count ->
        [one] 1 member
       *[other] { $count } members
    })
progression-rewards-heading-bonus = **Bonus for One Character**
progression-rewards-heading-bonus-for = **Bonus for { $characterName }**
progression-rewards-bonus-hint = Choose a party member above to give them a bonus on top of the party rewards.
progression-rewards-bonus-no-party = Nobody has joined this quest yet. Bonuses can be added once there is a party.
progression-rewards-each = { $line } ({ $share } each)
progression-rewards-split-leftover = Due to an uneven split, you must manually distribute:
progression-rewards-more-lines = ...and { $count } more
progression-rewards-modal-title-party = Each Party Member Receives
progression-rewards-modal-title-partySplit = Split Among the Party
progression-rewards-modal-title-bonus = Bonus for One Character
progression-rewards-error-no-character = Choose a party member before adding a bonus.
progression-rewards-field-undistributed = Not Given Out
progression-rp-reward-progression = {"**"}Progression:{"**"}

## Modify Player

progression-modify-help =
    Example Formats:
    - Experience: 1000 (adds 1000 experience)
    - gold: -50 (removes 50 gold)
    - Reputation: =100 (sets reputation to 100)
progression-modify-error-nothing = Nothing to change. Enter at least one amount that isn't zero.

## Character displays

progression-value-line = { $name }: { $value }
progression-summary-entry = { $name } { $value }
progression-summary-separator = {" · "}
progression-sheet-heading = {"**"}Progression{"**"}
progression-sheet-heading-progression = ### Progression
progression-sheet-note = *{ $note }*
progression-sheet-line = - {"**"}{ $name }:{"**"} { $value }
progression-sheet-hint = -# ({ $progress })
progression-sheet-progress-more = { $amount } more to { $target }
progression-sheet-progress-step = { $current } / { $needed } to { $target }
progression-sheet-title = {"**"}{ $characterName }{"**"}
progression-sheet-title-active = {"**"}{ $characterName }{"**"} (Active)
progression-sheet-missing = This character no longer exists.
progression-sheet-btn-view = View
progression-sheet-sample-name = Sample Character
progression-sheet-sample-note = A note the player wrote about this character.

## Requirements (gates)

progression-requirement-line = { $name }: { $range }
progression-requirement-between = { $min } to { $max }
progression-requirement-at-least = { $value } or higher
progression-requirement-at-most = { $value } or lower
progression-requirement-unmet = { $name }: { $range } (yours: { $current })
progression-requirement-hidden-additional = { $count ->
        [one] An additional hidden requirement
       *[other] Additional hidden requirements
    }
progression-requirement-hidden-only = { $count ->
        [one] A hidden requirement
       *[other] Hidden requirements
    }
progression-requirements-label = {"**"}Requirements:{"**"}
progression-requirements-title = {"**"}Requirements: { $name }{"**"}
progression-requirements-desc = Characters must meet all of these.
progression-requirements-no-tracks = This server has no progression tracks, so there is nothing to require yet.
progression-requirements-btn-add = Add Requirement
progression-requirements-btn-open = Requirements
progression-requirements-btn-edit = Edit Requirements
progression-requirements-btn-shop = Shop Requirements
progression-requirements-select-track = Choose a track
progression-requirements-modal-title = Requirement: { $name }
progression-requirements-modal-label-min = Minimum (blank for none)
progression-requirements-modal-label-max = Maximum (blank for none)
progression-requirements-modal-placeholder = This track's range is { $range }
progression-requirements-line-deleted = { $key }: ⚠️ This track has been deleted from the server.
progression-requirements-line-out-of-range = { $line } ⚠️ outside the track's range ({ $range })
progression-requirements-error-limit = A list can have at most { $max } requirements.
progression-config-error-requirement-minimum = The minimum must be a whole number, or blank.
progression-config-error-requirement-maximum = The maximum must be a whole number, or blank.
progression-config-error-requirement-empty = Enter a minimum, a maximum, or both.
progression-config-error-requirement-order = The minimum can't be higher than the maximum.
progression-config-error-requirement-range = { $name } has a range of { $range }. Enter values within it.
progression-requirements-quest-failed = {"**"}{ $characterName }{"**"} does not meet the requirements for {"**"}{ $questTitle }{"**"}:
progression-requirements-quest-failed-hidden = { $count ->
        [one] A hidden requirement prevents your character from joining.
       *[other] Hidden requirements prevent your character from joining.
    }
progression-requirements-quest-party-warning = ⚠️ Characters no longer meeting requirements:
progression-requirements-shop-failed = {"**"}{ $characterName }{"**"} does not meet the requirements for {"**"}{ $shopName }{"**"}:
progression-requirements-item-failed = {"**"}{ $characterName }{"**"} does not meet the requirements for {"**"}{ $itemName }{"**"}:
progression-requirements-shop-failed-hidden = { $count ->
        [one] A hidden requirement prevents your character from using this shop.
       *[other] Hidden requirements prevent your character from using this shop.
    }
progression-requirements-item-failed-hidden = { $count ->
        [one] A hidden requirement prevents your character from buying this item.
       *[other] Hidden requirements prevent your character from buying this item.
    }
progression-requirements-checkout-failed = {"**"}{ $characterName }{"**"} does not meet the requirements for these items. Remove them from the cart to check out:
progression-requirements-checkout-item = {"**"}{ $itemName }{"**"}: { $reasons }
progression-requirements-shop-no-character = This shop has requirements. Activate a character to see whether it qualifies.
progression-requirements-item-label = Requires { $requirements }
progression-requirements-list-label = Requires:
progression-requirements-btn-locked = Not Eligible
progression-requirements-item-name = { $itemName } in { $shopName }

## Character sheet layout (admin)

progression-layout-menu-label = {"**"}Character Sheet{"**"}
progression-layout-menu-desc = Choose what players see on their character sheets and in their character list.
progression-layout-btn-open = Character Sheet
progression-layout-title = {"**"}Server Configuration - Character Sheet{"**"}
progression-layout-desc = Use the previews below to see how characters will appear in players' character lists and sheets.
progression-layout-label-note = Toggle character note visibility:
progression-layout-btn-note-on = Character Note Enabled
progression-layout-btn-note-off = Character Note Disabled
progression-layout-label-tracks = Character sheet:
progression-layout-label-summary = Character list (up to { $max }):
progression-layout-select-tracks = None Selected
progression-layout-select-summary = None Selected
progression-layout-btn-reset = Reset to Default
progression-layout-preview-list = {"**"}Preview: Character List{"**"}
progression-layout-preview-sheet = {"**"}Preview: Character Sheet{"**"}
progression-layout-no-tracks = This server has no visible tracks, so there is nothing to choose here yet.

## Legacy XP prompt

progression-legacy-title = {"**"}{ $characterName } has { $amount } XP from before servers tracked progression separately.{"**"}
progression-legacy-intro = This XP can go to one server only. This is a one-time choice and cannot be undone.
progression-legacy-option-apply = {"**"}Apply here:{"**"} { $characterName } gains { $amount } { $trackName } in { $guildName }. It can't be moved to another server later.
progression-legacy-option-remove = {"**"}Remove:{"**"} the { $amount } XP is permanently deleted.
progression-legacy-option-cancel-activate = {"**"}Cancel:{"**"} { $characterName } is not activated and nothing changes.
progression-legacy-option-cancel = {"**"}Cancel:{"**"} nothing changes. You can decide later.
progression-legacy-btn-apply = Apply to { $guildName }
progression-legacy-btn-remove = Remove XP
progression-legacy-btn-assign = Assign XP
progression-legacy-confirm-title-apply = Apply XP Here
progression-legacy-confirm-label-apply = This is permanent and can't be undone.
progression-legacy-confirm-title-remove = Remove XP
progression-legacy-confirm-label-remove = This deletes the XP and can't be undone.
progression-legacy-result-applied = { $characterName }'s { $amount } XP was applied in { $guildName }.
progression-legacy-result-removed = { $characterName }'s { $amount } XP was removed.
progression-legacy-error-already-resolved = This character's earlier XP has already been applied or removed.
progression-legacy-error-no-track = This server no longer has a track that can receive earlier XP.
progression-legacy-log-title-applied = Legacy XP Applied
progression-legacy-log-title-removed = Legacy XP Removed
progression-legacy-log-applied = { $userMention } applied { $amount } XP from before per-server progression to {"**"}{ $characterName }{"**"}.
progression-legacy-log-removed = { $userMention } removed { $amount } XP from before per-server progression from {"**"}{ $characterName }{"**"}.

## Config dashboard

progression-btn-configure = Configure Progression
progression-wizard-heading = {"**"}Progression{"**"}
progression-wizard-track-count = - Tracks: { $count }
progression-wizard-no-tracks = - No tracks set up. Characters have no levels, experience or other stats here.
progression-wizard-warning-undefined = - ⚠️ { $where } award "{ $name }", a track that no longer exists. It will be skipped.
progression-wizard-warning-derived = - ⚠️ { $where } award { $name }, which is now calculated from another track. It will be skipped.
progression-wizard-where-gmRewards = GM rewards
progression-wizard-where-roleplay = Roleplay rewards
progression-wizard-where-quests = Quests

## Edit Quest notices

progression-quest-draft-notice = {"**"}Draft{"**"}: This quest has not yet been published.
progression-quest-post-missing = ⚠️ {"**"}Post Missing{"**"}: This quest's channel no longer exists. Click {"**"}{ $button }{"**"} to repost it.
