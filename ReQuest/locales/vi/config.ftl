## Config module strings

# ==========================================
# BUTTONS
# ==========================================

# Roles
config-btn-clear = Xóa
config-btn-remove-gm-roles = Xóa vai trò GM
config-btn-forbidden-roles = Vai trò bị cấm

# Quests
config-btn-toggle-quest-summary = Bật/Tắt tóm tắt Quest
config-btn-toggle-player-experience = Bật/Tắt kinh nghiệm người chơi
config-btn-toggle-display = Bật/Tắt hiển thị
config-btn-purge-player-board = Dọn dẹp bảng người chơi
config-btn-add-modify-rewards = Thêm/Sửa phần thưởng

# Currency
config-btn-add-denomination = Thêm mệnh giá
config-btn-add-new-currency = Thêm tiền tệ mới
config-btn-remove-currency = Xóa tiền tệ

# Shops - creation
config-btn-add-shop-wizard = Thêm cửa hàng (Hướng dẫn)
config-btn-add-shop-json = Thêm cửa hàng (JSON)
config-btn-edit-shop-wizard = Sửa cửa hàng (Hướng dẫn)
config-btn-edit-shop-json = Sửa cửa hàng (JSON)
config-btn-remove-shop = Xóa cửa hàng
config-btn-add-item = Thêm vật phẩm
config-btn-edit-shop-details = Sửa chi tiết cửa hàng
config-btn-download-json = Tải xuống JSON
config-btn-done-editing = Hoàn tất chỉnh sửa
config-btn-scan-server-configs = Quét cấu hình máy chủ
config-btn-re-scan = Quét lại

# New character shop
config-btn-upload-json = Tải lên JSON
config-btn-configure-new-character-wealth = Cấu hình tài sản nhân vật mới
config-btn-configure-new-character-shop = Cấu hình cửa hàng nhân vật mới
config-btn-clear-shop = Xóa cửa hàng
config-btn-configure-static-kits = Cấu hình bộ trang bị cố định
config-btn-new-character-settings = Cài đặt nhân vật mới
config-btn-disabled-no-currency = Đã tắt (Chưa cấu hình tiền tệ)
config-btn-disabled-no-wealth = Đã tắt (Chưa cấu hình tài sản ban đầu)

# Static kits
config-btn-create-new-kit = Tạo bộ trang bị mới
config-btn-delete-kit = Xóa bộ trang bị
config-btn-add-currency = Thêm tiền tệ

# Roleplay
config-btn-toggle-rp-rewards = Bật/Tắt phần thưởng RP
config-btn-clear-channels = Xóa kênh
config-btn-edit-settings = Sửa cài đặt
config-btn-configure-rewards = Cấu hình phần thưởng

# Stock
config-btn-stock-limits = Giới hạn tồn kho
config-btn-set-limit = Đặt giới hạn
config-btn-edit-limit = Sửa giới hạn
config-btn-remove-limit = Xóa giới hạn
config-btn-configure-restock-schedule = Cấu hình lịch nhập hàng
config-btn-back-to-shop-editor = Quay lại trình chỉnh sửa cửa hàng

# Forum shop
config-btn-create-new-thread = Tạo Thread mới
config-btn-use-existing-thread = Dùng Thread có sẵn

# Wizard
config-btn-quit = Thoát
config-btn-configure-channels = Cấu hình kênh
config-btn-configure-roles = Cấu hình vai trò
config-btn-configure-quests = Cấu hình Quest
config-btn-configure-players = Cấu hình người chơi
config-btn-configure-currency = Cấu hình tiền tệ
config-btn-configure-rp-rewards = Cấu hình phần thưởng RP
config-btn-rp-notification-timeout = Thời gian tự xóa tin nhắn
config-btn-configure-shops = Cấu hình cửa hàng
config-btn-new-char-setup = Thiết lập nhân vật mới

# Confirm modal titles (passed to common ConfirmModal)
config-modal-title-confirm-role-removal = Xác nhận xóa vai trò
config-modal-title-confirm-removal = Xác nhận xóa
config-modal-title-confirm-currency-removal = Xác nhận xóa tiền tệ
config-modal-title-confirm-shop-removal = Xác nhận xóa cửa hàng
config-modal-title-confirm-kit-deletion = Xác nhận xóa bộ trang bị
config-modal-title-confirm-remove-stock-limit = Xác nhận xóa giới hạn tồn kho
config-modal-title-clear-shop = Xác nhận xóa cửa hàng

# Confirm modal prompt labels
config-modal-label-remove-role = Xóa { $roleName }?
config-modal-label-remove-denomination = Xóa { $denominationName }?
config-modal-label-remove-currency = Xóa { $currencyName }?
config-modal-label-shop-removal-warning = CẢNH BÁO: Hành động này không thể hoàn tác!
config-modal-label-kit-deletion-warning = CẢNH BÁO: Không thể hoàn tác!
config-modal-label-remove-stock-limit = Nhập XÁC NHẬN để xóa giới hạn tồn kho
config-modal-label-clear-shop = Xóa tất cả vật phẩm khỏi cửa hàng này?

# Error messages from buttons
config-error-shop-data-not-found = Lỗi: Không tìm thấy dữ liệu cửa hàng đó.
config-msg-shop-json-download = Đây là định nghĩa JSON cho {"**"}{ $shopName }{"**"}.
config-msg-new-char-shop-json-download = Đây là định nghĩa JSON cho cửa hàng nhân vật mới.
config-error-select-forum-first = Vui lòng chọn kênh Forum trước.
config-error-select-thread-first = Vui lòng chọn Thread trước.

# ==========================================
# MODALS
# ==========================================

# AddCurrencyTextModal
config-modal-title-add-currency = Thêm tiền tệ mới
config-modal-label-currency-name = Tên tiền tệ
config-error-currency-already-exists = Tiền tệ hoặc mệnh giá có tên { $name } đã tồn tại!

# RenameCurrencyModal
config-modal-title-rename-currency = Đổi tên tiền tệ
config-modal-label-new-currency-name = Tên tiền tệ mới
config-error-currency-name-exists = Tiền tệ có tên "{ $name }" đã tồn tại.
config-error-denomination-name-exists = Mệnh giá có tên "{ $name }" đã tồn tại.

# RenameDenominationModal
config-modal-title-rename-denomination = Đổi tên mệnh giá
config-modal-label-new-denomination-name = Tên mệnh giá mới

# AddCurrencyDenominationModal
config-modal-title-add-denomination = Thêm mệnh giá { $currencyName }
config-modal-label-denomination-name = Tên
config-modal-placeholder-denomination-name = Ví dụ: Bạc
config-modal-label-denomination-value = Giá trị
config-modal-placeholder-denomination-value = Ví dụ: 0.1
config-error-denomination-matches-currency = Tên mệnh giá mới không được trùng với tiền tệ đã có trên máy chủ này! Tìm thấy tiền tệ có tên "{ $existingName }".
config-error-denomination-matches-denomination = Tên mệnh giá mới không được trùng với mệnh giá đã có trên máy chủ này! Tìm thấy mệnh giá có tên "{ $denominationName }" thuộc tiền tệ "{ $currencyName }".
config-error-denomination-value-exists = Các mệnh giá trong cùng một tiền tệ phải có giá trị duy nhất! { $denominationName } đã được gán giá trị này.
config-label-denomination-info = **{ $name }** (Giá trị: { $value })

# ForbiddenRolesModal
config-modal-title-forbidden-roles = Tên vai trò bị cấm
config-modal-label-names = Tên
config-modal-placeholder-names = Nhập tên cách nhau bằng dấu phẩy
config-msg-forbidden-roles-updated = Đã cập nhật vai trò bị cấm!

# PlayerBoardPurgeModal
config-modal-title-purge-player-board = Dọn dẹp bảng người chơi
config-modal-label-age = Tuổi
config-modal-placeholder-age = Nhập tuổi bài đăng tối đa (tính bằng ngày) để giữ lại
config-msg-posts-purged = Các bài đăng cũ hơn { $days } ngày đã bị xóa!

# GMRewardsModal
config-modal-title-gm-rewards = Thêm/Sửa phần thưởng GM
config-modal-label-experience = Kinh nghiệm
config-modal-placeholder-enter-number = Nhập một số
config-modal-label-items = Vật phẩm
config-modal-placeholder-items =
    Tên: Số lượng
    Tên2: Số lượng
    v.v.
config-error-experience-invalid = Kinh nghiệm phải là số nguyên hợp lệ (ví dụ: 2000).
config-error-item-format-invalid = Định dạng vật phẩm không hợp lệ: "{ $item }". Mỗi vật phẩm phải nằm trên một dòng riêng, theo định dạng "Tên: Số lượng".

# ConfigShopDetailsModal
config-modal-title-shop-details = Thêm/Sửa chi tiết cửa hàng
config-modal-label-shop-channel = Chọn kênh
config-modal-placeholder-shop-channel = Chọn kênh cho cửa hàng này
config-modal-label-shop-name = Tên cửa hàng
config-modal-placeholder-shop-name = Nhập tên cửa hàng
config-modal-label-shopkeeper-name = Tên chủ cửa hàng
config-modal-placeholder-shopkeeper-name = Nhập tên chủ cửa hàng
config-modal-label-shop-description = Mô tả cửa hàng
config-modal-placeholder-shop-description = Nhập mô tả cho cửa hàng
config-modal-label-shop-image-url = URL hình ảnh cửa hàng
config-modal-placeholder-shop-image-url = Nhập URL hình ảnh cửa hàng
config-error-no-channel-selected = Chưa chọn kênh cho cửa hàng.
config-error-shop-already-in-channel = Kênh đã chọn đã có cửa hàng. Vui lòng chọn kênh khác hoặc chỉnh sửa cửa hàng hiện tại.

# build_shop_header_view
config-label-shopkeeper = {"**"}Chủ cửa hàng:{"**"} { $name }
config-msg-use-shop-command = Sử dụng lệnh `/shop` để duyệt và mua vật phẩm.

# ForumThreadShopModal
config-modal-title-forum-thread-shop = Tạo cửa hàng Thread Forum
config-modal-label-thread-name = Tên Thread
config-modal-placeholder-thread-name = Nhập tên cho Thread cửa hàng
config-error-forum-not-found = Không tìm thấy kênh Forum đã chọn.
config-error-shop-already-in-thread = Thread này đã có cửa hàng. Điều này không nên xảy ra với Thread mới.

# ConfigShopJSONModal
config-modal-title-add-shop-json = Thêm cửa hàng mới qua JSON
config-modal-label-upload-json = Tải lên tệp .json chứa dữ liệu cửa hàng
config-error-no-json-uploaded = Chưa tải lên tệp JSON cho cửa hàng.
config-error-file-must-be-json = Tệp tải lên phải là tệp JSON (.json).
config-error-invalid-json = Định dạng JSON không hợp lệ: { $error }
config-error-json-validation-failed = JSON không đúng theo lược đồ: { $error }

# ShopItemModal
config-modal-title-shop-item = Thêm/Sửa vật phẩm cửa hàng
config-modal-label-item-name = Tên vật phẩm
config-modal-placeholder-item-name = Nhập tên vật phẩm
config-modal-label-item-description = Mô tả vật phẩm
config-modal-placeholder-item-description = Nhập mô tả cho vật phẩm
config-modal-label-item-quantity = Số lượng vật phẩm
config-modal-placeholder-item-quantity = Nhập số lượng bán mỗi lần mua
config-modal-label-item-costs = Chi phí vật phẩm
config-modal-placeholder-item-costs = Ví dụ: 10 gold + 5 silver\nHOẶC: 50 rep\n(Dùng + cho VÀ, Dòng mới cho HOẶC)
config-error-item-quantity-positive = Số lượng vật phẩm phải là số nguyên dương.
config-error-cost-format-invalid = Định dạng chi phí không hợp lệ trong tùy chọn: "{ $option }". Mỗi chi phí phải có số lượng và tên tiền tệ cách nhau bởi dấu cách, ví dụ "10 gold".
config-error-cost-amount-invalid = Số lượng không hợp lệ "{ $amount }" cho tiền tệ: "{ $currency }". Số lượng phải là số dương.
config-error-unknown-currency = Tiền tệ không xác định `{ $currency }`. Vui lòng sử dụng tiền tệ hợp lệ đã cấu hình cho máy chủ này.
config-error-item-already-exists = Vật phẩm có tên { $itemName } đã tồn tại trong cửa hàng này.
config-error-item-not-found-in-stock = Vật phẩm đang được chỉnh sửa không còn trong kho của cửa hàng này nữa.

# ConfigUpdateShopJSONModal
config-modal-title-update-shop-json = Cập nhật cửa hàng qua JSON
config-modal-label-upload-new-json = Tải lên định nghĩa JSON mới
config-error-no-file-uploaded = Chưa tải lên tệp nào.
config-error-file-must-be-json-ext = Tệp phải là tệp `.json`.
config-error-json-validation-message = Xác thực JSON thất bại: { $error }

# NewCharacterShopItemModal
config-modal-title-new-char-item = Thêm/Sửa trang bị nhân vật mới
config-modal-placeholder-item-quantity-selection = Nhập số lượng nhận mỗi lần chọn
config-modal-label-item-cost = Chi phí vật phẩm
config-error-cost-format-short = Định dạng chi phí không hợp lệ: '{ $component }'. Yêu cầu 'Số lượng Tiền tệ'.
config-error-amount-invalid-short = Số lượng không hợp lệ '{ $amount }' cho tiền tệ '{ $currency }'.
config-error-item-exists-new-char = Vật phẩm có tên { $itemName } đã tồn tại trong cửa hàng nhân vật mới.

# NewCharacterShopJSONModal
config-modal-title-upload-new-char-json = Tải lên cửa hàng nhân vật mới (JSON)
config-error-no-json-uploaded-short = Chưa tải lên tệp JSON.

# ConfigNewCharacterWealthModal
config-modal-title-set-wealth = Đặt tài sản nhân vật mới
config-modal-label-amount = Số lượng
config-modal-placeholder-amount = Nhập số lượng tiền tệ này.
config-modal-placeholder-currency-name = Nhập tên tiền tệ đã định nghĩa trên máy chủ này
config-error-no-currencies-configured = Chưa cấu hình tiền tệ nào trên máy chủ này.
config-error-currency-not-found = Không tìm thấy tiền tệ hoặc mệnh giá có tên { $name }. Vui lòng sử dụng tiền tệ hợp lệ.

# CreateStaticKitModal
config-modal-title-create-kit = Tạo bộ trang bị cố định mới
config-modal-label-kit-name = Tên bộ trang bị
config-modal-placeholder-kit-name = Ví dụ: Bộ trang bị chiến binh
config-modal-label-description = Mô tả
config-modal-placeholder-kit-description = Mô tả tùy chọn cho bộ trang bị này
config-error-kit-name-exists = Bộ trang bị cố định có tên "{ $kitName }" đã tồn tại. Vui lòng chọn tên khác.
config-error-kit-not-found = Bộ trang bị đang được chỉnh sửa không còn tồn tại nữa.
config-error-kit-item-not-found = Vật phẩm đang được chỉnh sửa không còn trong bộ trang bị này nữa.

# StaticKitItemModal
config-modal-title-kit-item = Thêm/Sửa vật phẩm bộ trang bị
config-modal-placeholder-kit-item-quantity = Nhập số lượng vật phẩm này trong bộ trang bị

# StaticKitCurrencyModal
config-modal-title-kit-currency = Thêm tiền tệ bộ trang bị
config-modal-placeholder-currency-eg = Ví dụ: Vàng
config-modal-placeholder-amount-eg = Ví dụ: 100
config-error-amount-must-be-number = Số lượng phải là một số.
config-error-amount-exceeds-maximum = Số tiền không được vượt quá { $max }.
config-error-no-currencies-on-server = Chưa cấu hình tiền tệ trên máy chủ.
config-error-currency-not-found-short = Không tìm thấy tiền tệ "{ $currency }".
config-error-denomination-not-found = Không tìm thấy mệnh giá "{ $denomination }" trong cấu hình tiền tệ.

# RoleplaySettingsModal
config-modal-title-rp-settings = Cài đặt nhập vai
config-modal-label-min-message-length = Độ dài tin nhắn tối thiểu (ký tự)
config-modal-placeholder-min-message-length = Số ký tự cần thiết để tin nhắn đủ điều kiện. 0 để không giới hạn
config-modal-label-cooldown = Thời gian chờ (giây)
config-modal-placeholder-cooldown = Thời gian chờ, tính bằng giây, giữa các tin nhắn đủ điều kiện nhận thưởng
config-modal-label-message-threshold = Ngưỡng tin nhắn
config-modal-placeholder-message-threshold = Số lượng tin nhắn cần thiết để kích hoạt phần thưởng
config-modal-label-frequency = Tần suất (số tin nhắn)
config-modal-placeholder-frequency = Số lượng tin nhắn đủ điều kiện cần thiết để nhận thưởng
config-error-min-length-invalid = Độ dài tin nhắn tối thiểu phải là số nguyên không âm.
config-error-cooldown-invalid = Thời gian chờ phải là số nguyên không âm.
config-error-threshold-invalid = Ngưỡng tin nhắn phải là số nguyên dương.
config-error-frequency-invalid = Tần suất phải là số nguyên dương.
config-modal-title-rp-notification-timeout = Thời gian tự xóa tin nhắn trong kênh
config-modal-label-rp-notification-timeout = Số giây trước khi xóa (0 = không bao giờ xóa)
config-modal-placeholder-rp-notification-timeout = 0-999
config-error-rp-notification-timeout-invalid = Thời gian tự xóa tin nhắn phải là số nguyên từ 0 đến 999.

# RoleplayRewardsModal
config-modal-title-rp-rewards = Cấu hình phần thưởng nhập vai
config-modal-label-items-name-quantity = Vật phẩm (Tên: Số lượng)
config-modal-label-currency-name-amount = Tiền tệ (Tên: Số lượng)
config-error-experience-non-negative = Kinh nghiệm phải là số nguyên không âm.
config-error-item-quantity-positive-named = Số lượng vật phẩm cho "{ $itemName }" phải là số nguyên dương.
config-error-currency-amount-positive = Số lượng tiền tệ cho "{ $currencyName }" phải là số dương.

# SetItemStockModal
config-modal-title-stock-limit = Giới hạn tồn kho: { $itemName }
config-modal-label-max-stock = Tồn kho tối đa
config-modal-placeholder-max-stock = Nhập tồn kho tối đa (ví dụ: 10)
config-modal-label-current-stock = Tồn kho hiện tại
config-modal-placeholder-current-stock = Nhập số lượng tồn kho hiện có
config-modal-label-restock-increment = Số lượng bổ sung (mỗi chu kỳ)
config-modal-placeholder-restock-increment = Số lượng thêm mỗi chu kỳ (mặc định: 1)
config-error-max-stock-positive = Tồn kho tối đa phải là số nguyên dương.
config-error-current-stock-non-negative = Tồn kho hiện tại phải là số nguyên không âm.
config-error-current-exceeds-max = Tồn kho hiện tại không được vượt quá tồn kho tối đa.
config-error-item-not-in-shop = Không tìm thấy vật phẩm "{ $itemName }" trong cửa hàng.

# RestockScheduleModal
config-modal-title-restock-schedule = Cấu hình lịch nhập hàng
config-modal-restock-schedule-label = Lịch trình
config-modal-restock-schedule-none = Không (Đã tắt)
config-modal-restock-schedule-hourly = Hàng giờ
config-modal-restock-schedule-daily = Hàng ngày
config-modal-restock-schedule-weekly = Hàng tuần
config-modal-label-time = Thời gian (HH:MM theo UTC)
config-modal-desc-current-time = Thời gian hiện tại: { $utcTime }
config-modal-placeholder-time = Ví dụ: 14:30 cho 2:30 chiều UTC
config-modal-restock-day-label = Ngày trong tuần (chỉ hàng tuần)
config-modal-restock-mode-label = Chế độ bổ sung
config-modal-restock-mode-full = Đầy đủ (đặt lại tối đa)
config-modal-restock-mode-incremental = Tăng dần (thêm số lượng)
config-error-time-format-invalid = Thời gian phải theo định dạng HH:MM (ví dụ: 14:30).
config-error-increment-positive = Số lượng tăng thêm phải là số nguyên dương.

# ==========================================
# SELECTS
# ==========================================

# SingleChannelConfigSelect
config-select-placeholder-channel = Tìm kênh { $configName } của bạn

# QuestAnnounceRoleSelect
config-select-placeholder-announce-role = Chọn vai trò thông báo Quest

# AddGMRoleSelect
config-select-placeholder-gm-roles = Chọn vai trò GM

# ConfigWaitListSelect
config-select-placeholder-wait-list = Chọn kích thước danh sách chờ
config-select-option-disabled = 0 (Đã tắt)

# InventoryTypeSelect
config-select-placeholder-inventory-mode = Chọn chế độ kho đồ
config-select-option-disabled-label = Đã tắt
config-select-desc-disabled = Người chơi bắt đầu với kho đồ trống.
config-select-option-selection = Tự chọn
config-select-desc-selection = Người chơi tự do chọn vật phẩm từ cửa hàng nhân vật mới.
config-select-option-purchase = Mua sắm
config-select-desc-purchase = Người chơi mua vật phẩm từ cửa hàng nhân vật mới bằng tiền tệ.
config-select-option-open = Tự nhập
config-select-desc-open = Người chơi tự nhập kho đồ của mình.
config-select-option-static = Cố định
config-select-desc-static = Người chơi nhận bộ trang bị ban đầu được định sẵn.

# RoleplayChannelSelect
config-select-placeholder-rp-channels = Chọn kênh đủ điều kiện

# RoleplayModeSelect
config-select-placeholder-rp-mode = Chọn chế độ
config-select-option-scheduled = Theo lịch
config-select-desc-scheduled = Phần thưởng được cấp một lần trong khoảng thời gian đặt lại nhất định.
config-select-option-accrued = Tích lũy
config-select-desc-accrued = Phần thưởng được cấp lặp lại dựa trên mức hoạt động nhất định.
config-select-placeholder-rp-notification-mode = Chọn chế độ thông báo
config-select-option-rp-notify-disabled = Đã tắt
config-select-desc-rp-notify-disabled = Phần thưởng được cấp mà không thông báo.
config-select-option-rp-notify-channel = Trong kênh
config-select-desc-rp-notify-channel = Trả lời tin nhắn được thưởng.
config-select-option-rp-notify-log = Kênh nhật ký
config-select-desc-rp-notify-log = Đăng tất cả thông báo phần thưởng vào một kênh duy nhất.
config-select-option-rp-notify-both = Cả hai
config-select-desc-rp-notify-both = Trả lời trong kênh và đăng vào kênh nhật ký.
config-select-placeholder-rp-notification-channel = Chọn kênh nhật ký thông báo

# RoleplayResetSelect
config-select-placeholder-reset-period = Chọn chu kỳ đặt lại
config-select-option-hourly = Mỗi giờ
config-select-desc-hourly = Đặt lại mỗi giờ.
config-select-option-daily = Mỗi ngày
config-select-desc-daily = Đặt lại mỗi 24 giờ.
config-select-option-weekly = Mỗi tuần
config-select-desc-weekly = Đặt lại mỗi 7 ngày.

# RoleplayResetDaySelect
config-select-placeholder-reset-day = Chọn ngày đặt lại

# RoleplayResetTimeSelect
config-select-placeholder-reset-time = Chọn giờ đặt lại (UTC)
config-select-option-utc-time = { $hour }:00 UTC

# ForumChannelSelect
config-select-placeholder-forum-channel = Chọn kênh Forum

# ForumThreadSelect
config-select-placeholder-thread = Chọn Thread
config-select-option-no-threads = Không tìm thấy Thread đang hoạt động
config-select-desc-no-threads = Tạo Thread mới hoặc kiểm tra Thread đã lưu trữ
config-select-option-select-forum-first = Chọn Forum trước
config-select-desc-select-forum-first = Vui lòng chọn kênh Forum ở trên
config-select-desc-thread-id = ID Thread: { $threadId }
config-error-select-valid-thread = Vui lòng chọn Thread hợp lệ hoặc tạo Thread mới.
config-error-thread-not-found = Không tìm thấy Thread đã chọn. Nó có thể đã bị xóa hoặc lưu trữ.

# ==========================================
# VIEWS
# ==========================================

## Main Menu
config-title-main-menu = Cấu hình máy chủ - Menu chính
config-menu-config-wizard = Trình hướng dẫn cấu hình
config-menu-desc-config-wizard = Kiểm tra xem máy chủ của bạn đã sẵn sàng sử dụng ReQuest chưa với bài quét nhanh.
config-menu-channels = Kênh
config-menu-desc-channels = Đặt các kênh chỉ định cho bài đăng của ReQuest.
config-menu-currency = Tiền tệ
config-menu-desc-currency = Cài đặt tiền tệ toàn cục.
config-menu-players = Người chơi
config-menu-desc-players = Cài đặt người chơi toàn cục, như theo dõi điểm kinh nghiệm.
config-menu-quests = Quest
config-menu-desc-quests = Cài đặt quest toàn cục, như danh sách chờ.
config-menu-rp-rewards = Phần thưởng RP
config-menu-desc-rp-rewards = Cấu hình phần thưởng nhập vai.
config-menu-roles = Vai trò
config-menu-desc-roles = Tùy chọn cấu hình cho vai trò có thể ping hoặc đặc quyền.
config-menu-shops = Cửa hàng
config-menu-desc-shops = Cấu hình cửa hàng tùy chỉnh.
config-menu-language = Ngôn ngữ
config-menu-desc-language = Đặt ngôn ngữ mặc định cho máy chủ này.

## Wizard View
config-title-wizard = {"**"}Cấu hình máy chủ - Hướng dẫn{"**"}
config-wizard-intro =
    {"**"}Chào mừng đến với Trình hướng dẫn cấu hình ReQuest!{"**"}

    Trình hướng dẫn này sẽ giúp bạn đảm bảo rằng máy chủ của bạn được cấu hình đúng để sử dụng các tính năng của ReQuest. Nó sẽ quét cài đặt hiện tại và cung cấp đề xuất cho bất kỳ điều chỉnh nào cần thiết.

    Sử dụng nút "Quét cấu hình máy chủ" bên dưới để bắt đầu quá trình xác thực. Sau khi quét xong, bạn sẽ nhận được báo cáo chi tiết về cấu hình máy chủ cùng với các thay đổi được đề xuất.

# Wizard - Bot Permission Validation
config-wizard-bot-permissions-header = __{"**"}Quyền toàn cục của Bot{"**"}__
config-wizard-bot-permissions-desc = Phần này xác minh rằng ReQuest có đúng quyền để hoạt động chính xác.
config-wizard-bot-role = Vai trò Bot: { $roleMention }
config-wizard-status-warnings = {"**"}Trạng thái: ⚠️ PHÁT HIỆN CẢNH BÁO{"**"}
config-wizard-missing-perm = - ⚠️ Thiếu: `{ $permissionName }`
config-wizard-ensure-permissions = Vui lòng đảm bảo vai trò cao nhất của bot có các quyền này được cấp toàn cục.
config-wizard-status-ok = {"**"}Trạng thái: ✅ OK{"**"}
config-wizard-bot-permissions-ok = Bot có đầy đủ quyền toàn cục cần thiết.
config-wizard-status-scan-failed = {"**"}Trạng thái: ❌ QUÉT THẤT BẠI{"**"}
config-wizard-scan-error = Đã xảy ra lỗi không mong đợi khi kiểm tra quyền bot.
config-wizard-error-type = Lỗi: { $errorType }
config-wizard-required-permissions = {"**"}Quyền cần thiết cho vai trò Bot:{"**"}

# Wizard - Permission names
config-wizard-perm-view-channels = Xem kênh
config-wizard-perm-manage-roles = Quản lý vai trò
config-wizard-perm-send-messages = Gửi tin nhắn
config-wizard-perm-attach-files = Đính kèm tệp
config-wizard-perm-add-reactions = Thêm biểu cảm
config-wizard-perm-use-external-emoji = Sử dụng biểu tượng bên ngoài
config-wizard-perm-manage-messages = Quản lý tin nhắn
config-wizard-perm-read-message-history = Đọc lịch sử tin nhắn

# Wizard - Role Validation
config-wizard-role-header = __{"**"}Cấu hình vai trò{"**"}__
config-wizard-role-desc =
    Phần này xác minh những điều sau:

    - Vai trò GM (bắt buộc) và vai trò Thông báo (tùy chọn) đã được cấu hình.
    - Vai trò mặc định (@everyone) có quyền cần thiết để người dùng truy cập các tính năng bot.
    - Vai trò mặc định (@everyone) không có các quyền nguy hiểm.
    - Vai trò GM và Thông báo được kiểm tra xem có leo thang quyền nào vượt quá vai trò mặc định không.

    Mọi cảnh báo ở đây chỉ là đề xuất dựa trên thiết lập mặc định. Tùy thuộc vào nhu cầu máy chủ của bạn, bạn có thể có lý do để bỏ qua một số đề xuất này.

config-wizard-default-role-label = {"**"}Vai trò mặc định:{"**"}
config-wizard-default-role-dangerous = ⚠️ @everyone: Phát hiện quyền nguy hiểm:
config-wizard-default-role-ok = - ✅ @everyone: OK
config-wizard-missing-permission = - Thiếu quyền: `{ $permissionName }`
config-wizard-gm-roles-label = {"**"}Vai trò GM:{"**"}
config-wizard-no-gm-roles = - ⚠️ Chưa cấu hình vai trò GM
config-wizard-role-not-found = - ⚠️ {"**"}{ $roleName }:{"**"} Vai trò đã cấu hình không tìm thấy/Đã bị xóa khỏi máy chủ
config-wizard-role-ok = - ✅ { $roleMention }: OK
config-wizard-announcement-role-label = {"**"}Vai trò Thông báo:{"**"}
config-wizard-no-announcement-role = - ℹ️ Chưa cấu hình vai trò Thông báo
config-wizard-announcement-role-not-found = - ⚠️ Vai trò đã cấu hình không tìm thấy/Đã bị xóa khỏi máy chủ
config-wizard-escalation-detected = - ⚠️ { $roleMention }: Phát hiện leo thang quyền - { $escalations }
config-wizard-escalation-more = , và { $count } nữa...

# Wizard - Required Default Permissions
config-wizard-perm-send-messages-in-threads = Gửi tin nhắn trong Thread
config-wizard-perm-use-application-commands = Sử dụng lệnh ứng dụng

# Wizard - Dangerous Permissions
config-wizard-perm-manage-channels = Quản lý kênh
config-wizard-perm-manage-webhooks = Quản lý Webhook
config-wizard-perm-manage-server = Quản lý máy chủ
config-wizard-perm-manage-nicknames = Quản lý biệt danh
config-wizard-perm-kick-members = Đuổi thành viên
config-wizard-perm-ban-members = Cấm thành viên
config-wizard-perm-timeout-members = Tạm khóa thành viên
config-wizard-perm-mention-everyone = Nhắc @everyone
config-wizard-perm-manage-threads = Quản lý Thread
config-wizard-perm-administrator = Quản trị viên

# Wizard - Channel Validation
config-wizard-channel-header = __{"**"}Cấu hình kênh{"**"}__
config-wizard-channel-desc =
    Phần này xác minh những điều sau:

    - Các kênh đã cấu hình có tồn tại.
    - Bot có quyền xem và gửi tin nhắn trong các kênh đã cấu hình.
    - Vai trò mặc định (@everyone) không có quyền `Gửi tin nhắn`.

config-wizard-channel-no-config-required = - ⚠️ Chưa cấu hình kênh
config-wizard-channel-not-configured = - ℹ️ Chưa cấu hình (Tùy chọn)
config-wizard-channel-not-found = - ⚠️ Kênh đã cấu hình không tìm thấy/Đã bị xóa khỏi máy chủ
config-wizard-channel-ok = - ✅ OK
config-wizard-bot-cannot-view = - ⚠️ { $botMention } không thể xem kênh này.
config-wizard-bot-cannot-send = - ⚠️ { $botMention } không thể gửi tin nhắn trong kênh này.
config-wizard-everyone-can-send = - ⚠️ @everyone có thể gửi tin nhắn trong kênh này.

# Wizard - Channel names
config-wizard-channel-quest-board = Bảng Quest
config-wizard-channel-player-board = Bảng người chơi
config-wizard-channel-quest-archive = Kho lưu trữ Quest
config-wizard-channel-gm-transaction-log = Nhật ký giao dịch GM
config-wizard-channel-player-transaction-log = Nhật ký giao dịch người chơi
config-wizard-channel-shop-log = Nhật ký cửa hàng
config-wizard-channel-approval-queue = Hàng đợi duyệt nhân vật

# Wizard - Dashboard
config-wizard-dashboard-header = __{"**"}Bảng điều khiển cài đặt{"**"}__
config-wizard-dashboard-desc = Phần này cung cấp tổng quan về các cấu hình không thiết yếu để tham khảo nhanh.
config-wizard-quest-settings = {"**"}Cài đặt Quest{"**"}
config-wizard-quest-wait-list = - Kích thước danh sách chờ Quest: { $size }
config-wizard-quest-summary = - Tóm tắt Quest: { $status }
config-wizard-gm-rewards-per-quest = {"**"}Phần thưởng GM (mỗi Quest){"**"}
config-wizard-player-settings = {"**"}Cài đặt người chơi{"**"}
config-wizard-player-experience = - Kinh nghiệm người chơi: { $status }
config-wizard-currency-settings = {"**"}Cài đặt tiền tệ{"**"}
config-wizard-rp-rewards = {"**"}Phần thưởng nhập vai{"**"}
config-wizard-rp-status = - Trạng thái: { $status }
config-wizard-rp-mode = - Chế độ: { $mode }
config-wizard-rp-channels = - Kênh được giám sát: { $count }
config-wizard-rp-notifications = - Thông báo phần thưởng: { $mode }
config-wizard-rp-notify-channel = - Kênh thông báo: { $channelMention }
config-wizard-rp-notify-disabled-hint = - ℹ️ Người chơi không được thông báo khi nhận phần thưởng nhập vai.
config-wizard-rp-notify-no-channel = - ⚠️ Đã chọn chế độ Kênh nhật ký nhưng chưa cấu hình kênh thông báo.
config-wizard-rp-notify-channel-not-found = - ⚠️ Kênh thông báo không tìm thấy/Đã bị xóa khỏi máy chủ
config-wizard-rp-notify-blocked-channels = - ⚠️ { $botMention } không thể đăng thông báo trong: { $channels }
config-wizard-rp-invalid-currency = - ⚠️ Không tìm thấy loại tiền thưởng trong cấu hình tiền tệ (phần thưởng sẽ không được trao): { $currencies }
config-wizard-shops = {"**"}Cửa hàng{"**"}
config-wizard-shops-count = - Cửa hàng đã cấu hình: { $count }
config-wizard-shops-more = - ...và { $count } nữa
config-wizard-new-char-setup = {"**"}Thiết lập nhân vật mới{"**"}
config-wizard-inventory-type = - Loại kho đồ: { $type }
config-wizard-new-char-shop-items = - Vật phẩm cửa hàng nhân vật mới: { $count }
config-wizard-static-kits = - Bộ trang bị cố định: { $count }

# Wizard - GM Rewards Report
config-wizard-no-currencies = - ℹ️ Chưa cấu hình tiền tệ
config-wizard-configured-currencies = {"**"}Tiền tệ đã cấu hình:{"**"}
config-wizard-no-denominations = - Chưa cấu hình mệnh giá
config-wizard-gm-rewards-disabled = {"**"}Trạng thái:{"**"} Đã tắt
config-wizard-gm-rewards-enabled = {"**"}Trạng thái:{"**"} Đã bật
config-wizard-gm-rewards-experience = - Kinh nghiệm: { $xp }
config-wizard-gm-rewards-items = - Vật phẩm:

# Wizard - Ngôn ngữ máy chủ (Trang 1)
config-wizard-server-language-desc =
    Đây là ngôn ngữ mà ReQuest sẽ sử dụng cho tất cả các tin nhắn công khai, chẳng hạn như bài đăng Quest, tin nhắn nhập hàng Cửa hàng và nhật ký giao dịch.
config-wizard-server-language = {"**"}Ngôn ngữ máy chủ:{"**"} { $language }
config-wizard-server-language-default = Mặc định (Tiếng Anh)

# Wizard - Thông tin nhập hàng cửa hàng
config-wizard-shop-restock-not-scheduled = ℹ️ Chưa lên lịch nhập hàng

# Wizard - Cài đặt Quest (Trang 5)
config-wizard-quest-header = __{"**"}Cài đặt Quest{"**"}__
config-wizard-quest-header-desc =
    Phần này cung cấp tổng quan về các cấu hình liên quan đến Quest.
config-wizard-quest-role-mode = - Chế độ vai trò Quest: { $mode }
config-wizard-quest-roles-label = {"**"}Vai trò Quest của GM{"**"}
config-wizard-quest-roles-count = - Vai trò được gán cho GM: { $count }
config-wizard-quest-roles-all-ok = - ✅ Tất cả vai trò OK
config-wizard-quest-roles-assigned-to = {"    "}Được gán cho: { $gmNames }
config-wizard-quest-roles-not-found = - ⚠️ ID vai trò { $roleId }: Không tìm thấy/Đã bị xóa khỏi máy chủ
config-wizard-quest-roles-no-assignments = - ℹ️ Chưa gán vai trò Quest nào

## Roles View
config-title-roles = {"**"}Cấu hình máy chủ - Vai trò{"**"}
config-label-announcement-role = {"**"}Vai trò Thông báo:{"**"} { $status }
config-desc-announcement-role = Vai trò này được nhắc khi một quest được đăng.
config-label-announcement-role-default = {"**"}Vai trò Thông báo:{"**"} Chưa cấu hình
config-label-gm-roles = {"**"}Vai trò GM:{"**"} { $roles }
config-desc-gm-roles = Các vai trò này sẽ cấp quyền truy cập vào lệnh và tính năng GM.
config-label-gm-roles-default = {"**"}Vai trò GM:{"**"} Chưa cấu hình
config-title-forbidden-roles = __{"**"}Vai trò bị cấm{"**"}__
config-desc-forbidden-roles =
    Cấu hình danh sách tên vai trò mà GM không được phép sử dụng cho vai trò đội hình.
    Theo mặc định, `everyone`, `administrator`, `gm`, và `game master` không thể được sử dụng. Cấu hình này
    mở rộng danh sách đó.

## GM Role Remove View
config-title-remove-gm-roles = {"**"}Cấu hình máy chủ - Xóa vai trò GM{"**"}
config-msg-no-gm-roles = Chưa cấu hình vai trò GM.

## Channels View
config-title-channels = {"**"}Cấu hình máy chủ - Kênh{"**"}

config-label-quest-board = {"**"}Bảng Quest:{"**"} { $channel }
config-desc-quest-board = Các kênh nơi quest mới/đang hoạt động sẽ được đăng. Nếu bạn chọn nhiều kênh, GM sẽ chọn bảng cho từng quest.
config-label-quest-board-default = {"**"}Bảng Quest:{"**"} Chưa cấu hình

config-label-player-board = {"**"}Bảng người chơi:{"**"} { $channel }
config-desc-player-board = Kênh thông báo/tin nhắn tùy chọn dành cho người chơi.
config-label-player-board-default = {"**"}Bảng người chơi:{"**"} Chưa cấu hình

config-label-quest-archive = {"**"}Kho lưu trữ Quest:{"**"} { $channel }
config-desc-quest-archive = Kênh tùy chọn nơi các quest hoàn thành sẽ được chuyển đến, kèm thông tin tóm tắt.
config-label-quest-archive-default = {"**"}Kho lưu trữ Quest:{"**"} Chưa cấu hình

config-label-gm-transaction-log = {"**"}Nhật ký giao dịch GM:{"**"} { $channel }
config-desc-gm-transaction-log = Kênh tùy chọn nơi các giao dịch GM (tức là lệnh Chỉnh sửa người chơi) được ghi lại.
config-label-gm-transaction-log-default = {"**"}Nhật ký giao dịch GM:{"**"} Chưa cấu hình

config-label-player-transaction-log = {"**"}Nhật ký giao dịch người chơi:{"**"} { $channel }
config-desc-player-transaction-log = Kênh tùy chọn nơi các giao dịch người chơi như trao đổi và tiêu thụ vật phẩm được ghi lại.
config-label-player-transaction-log-default = {"**"}Nhật ký giao dịch người chơi:{"**"} Chưa cấu hình

config-label-shop-log = {"**"}Nhật ký cửa hàng:{"**"} { $channel }
config-desc-shop-log = Kênh tùy chọn nơi các giao dịch cửa hàng được ghi lại.
config-label-shop-log-default = {"**"}Nhật ký cửa hàng:{"**"} Chưa cấu hình

## Quests View
config-title-quests = {"**"}Cấu hình máy chủ - Quest{"**"}

config-label-wait-list = {"**"}Kích thước danh sách chờ Quest:{"**"} { $size }
config-desc-wait-list = Danh sách chờ cho phép số lượng người chơi nhất định xếp hàng cho quest đã đầy, phòng trường hợp có người rút.
config-label-wait-list-disabled = {"**"}Kích thước danh sách chờ Quest:{"**"} Đã tắt

config-label-quest-summary = {"**"}Tóm tắt Quest:{"**"} { $status }
config-desc-quest-summary = Tùy chọn này cho phép GM cung cấp tóm tắt ngắn khi kết thúc quest.
config-label-quest-summary-disabled = {"**"}Tóm tắt Quest:{"**"} Đã tắt

config-label-gm-rewards = Phần thưởng GM
config-desc-gm-rewards = Cấu hình phần thưởng cho GM nhận khi hoàn thành quest.

## GM Rewards View
config-title-gm-rewards = {"**"}Cấu hình máy chủ - Phần thưởng GM{"**"}
config-desc-gm-rewards-detail =
    {"**"}Thêm/Sửa phần thưởng{"**"}
    Mở biểu mẫu nhập liệu để thêm, sửa hoặc xóa phần thưởng GM.

    > Phần thưởng cấu hình ở đây tính theo mỗi quest. Mỗi khi GM hoàn thành quest, họ sẽ
    nhận phần thưởng đã cấu hình bên dưới cho nhân vật đang hoạt động.
config-msg-no-rewards = Chưa cấu hình phần thưởng.
config-label-gm-experience = {"**"}Kinh nghiệm:{"**"} { $xp }
config-label-gm-items = {"**"}Vật phẩm:{"**"}

## Players View
config-title-players = {"**"}Cấu hình máy chủ - Người chơi{"**"}

config-label-player-experience = {"**"}Kinh nghiệm người chơi:{"**"} { $status }
config-desc-player-experience = Bật/Tắt sử dụng điểm kinh nghiệm (hoặc hệ thống tiến trình nhân vật tương tự dựa trên giá trị).
config-label-player-experience-disabled = {"**"}Kinh nghiệm người chơi:{"**"} Đã tắt

config-label-new-char-settings = {"**"}Cài đặt nhân vật mới{"**"}
config-desc-new-char-settings = Cấu hình cài đặt liên quan đến nhân vật người chơi mới và cách thiết lập kho đồ ban đầu.

config-label-player-board-purge = {"**"}Dọn dẹp bảng người chơi{"**"}
config-desc-player-board-purge = Dọn dẹp bài đăng từ bảng người chơi (nếu đã bật).

## New Character Settings View
config-title-new-character = {"**"}Cấu hình máy chủ - Cài đặt nhân vật mới{"**"}

config-label-inventory-type = {"**"}Loại kho đồ nhân vật mới:{"**"} { $type }
config-desc-inventory-type = Xác định cách nhân vật mới đăng ký khởi tạo kho đồ.
config-label-inventory-type-disabled = {"**"}Loại kho đồ nhân vật mới:{"**"} Đã tắt

config-label-new-char-wealth = {"**"}Tài sản nhân vật mới:{"**"} { $wealth }
config-label-new-char-wealth-disabled = {"**"}Tài sản nhân vật mới:{"**"} Đã tắt

config-label-approval-queue = {"**"}Hàng đợi duyệt:{"**"} { $channel }
config-desc-approval-queue = Nếu đặt, nhân vật mới phải được GM duyệt trong kênh Forum này trước khi được kích hoạt.
config-label-approval-queue-disabled = {"**"}Hàng đợi duyệt:{"**"} Đã tắt
config-label-approval-queue-not-configured = {"**"}Hàng đợi duyệt:{"**"} Chưa cấu hình

# Inventory type descriptions (used in setup)
config-desc-inv-type-disabled = Người chơi bắt đầu với kho đồ trống.
config-desc-inv-type-selection = Người chơi tự do chọn vật phẩm từ cửa hàng nhân vật mới.
config-desc-inv-type-purchase = Người chơi mua vật phẩm từ cửa hàng nhân vật mới bằng tiền tệ.
config-desc-inv-type-open = Người chơi tự nhập kho đồ của mình.
config-desc-inv-type-static = Người chơi nhận bộ trang bị ban đầu được định sẵn.

## New Character Shop View
config-title-new-char-shop = {"**"}Cấu hình máy chủ - Cửa hàng nhân vật mới{"**"}
config-label-inv-type-selection = {"**"}Loại kho đồ:{"**"} Tự chọn
config-desc-inv-type-selection-shop = Người chơi tự do chọn vật phẩm từ cửa hàng nhân vật mới.
config-label-inv-type-purchase = {"**"}Loại kho đồ:{"**"} Mua sắm
config-desc-inv-type-purchase-shop = Người chơi mua vật phẩm từ cửa hàng nhân vật mới bằng tiền tệ.
config-label-inv-type-other = {"**"}Loại kho đồ:{"**"} { $type }
config-desc-inv-type-not-in-use = Cửa hàng nhân vật mới không được sử dụng.
config-msg-define-shop-items = Định nghĩa các vật phẩm cửa hàng.
config-msg-no-items = Chưa cấu hình vật phẩm.

## Static Kits View
config-title-static-kits = {"**"}Cấu hình máy chủ - Bộ trang bị cố định{"**"}
config-desc-create-kit = Tạo định nghĩa bộ trang bị mới.
config-msg-no-kits = Chưa cấu hình bộ trang bị.
config-label-kit-more-items = ...và { $count } vật phẩm nữa
config-label-empty-kit = {"*"}Bộ trang bị trống{"*"}

## Edit Static Kit View
config-title-editing-kit = {"**"}Đang sửa bộ trang bị: { $kitName }{"**"}
config-msg-kit-empty = Bộ trang bị này trống. Sử dụng các nút ở trên để thêm tiền tệ hoặc vật phẩm.
config-label-kit-currency = {"**"}Tiền tệ:{"**"} { $display }
config-label-kit-item = {"**"}Vật phẩm:{"**"} { $name }

## Currency View
config-title-currency = {"**"}Cấu hình máy chủ - Tiền tệ{"**"}
config-desc-create-currency = Tạo tiền tệ mới.
config-msg-no-currencies = Chưa cấu hình tiền tệ.
config-label-currency-display-type = Kiểu hiển thị: { $type } | Mệnh giá: { $count }
config-label-currency-type-double = Số thực
config-label-currency-type-integer = Số nguyên

## Edit Currency View
config-title-manage-currency = {"**"}Quản lý tiền tệ: { $currencyName }{"**"}
config-desc-currency-info =
    __{"**"}Tiền tệ và Mệnh giá{"**"}__
    - Tên tiền tệ bạn đặt được coi là tiền tệ cơ sở và có giá trị bằng 1.
    {"```"}Ví dụ: "vàng" được cấu hình là tiền tệ.{"```"}
    - Thêm mệnh giá yêu cầu chỉ định tên và giá trị tương đối so với tiền tệ cơ sở.
    {"```"}Ví dụ: Vàng được thêm hai mệnh giá: bạc (giá trị 0.1), và đồng (giá trị 0.01).{"```"}
    - Mọi giao dịch liên quan đến tiền tệ cơ sở hoặc mệnh giá sẽ tự động chuyển đổi.
    {"```"}Ví dụ: Người chơi có 10 vàng và chi 3 đồng. Số dư mới sẽ tự động hiển thị
    9 vàng, 9 bạc, và 7 đồng.{"```"}
    - Tiền tệ hiển thị dạng số nguyên sẽ hiện mỗi mệnh giá, trong khi dạng số thực
    chỉ hiển thị tiền tệ cơ sở.
    {"```"}Ví dụ: Người chơi trên với hiển thị dạng số thực sẽ hiện là 9.97 vàng.{"```"}
config-btn-toggle-display-current = Bật/Tắt hiển thị (Hiện tại: { $type })
config-msg-no-denominations = Chưa cấu hình mệnh giá.

## Shops View
config-title-shops = {"**"}Cấu hình máy chủ - Cửa hàng{"**"}
config-desc-add-shop-wizard =
    {"**"}Thêm cửa hàng (Hướng dẫn){"**"}
    Tạo cửa hàng mới, trống từ biểu mẫu.
config-desc-add-shop-json =
    {"**"}Thêm cửa hàng (JSON){"**"}
    Tạo cửa hàng mới bằng cách cung cấp định nghĩa JSON đầy đủ. (Nâng cao)
config-btn-example-json = JSON Mẫu
config-desc-example-json =
    {"**"}JSON Mẫu{"**"}
    Tải xuống tệp JSON mẫu hiển thị định dạng mong đợi.
config-msg-example-json = Đây là tệp JSON mẫu hiển thị định dạng mong đợi.
config-msg-no-shops = Chưa cấu hình cửa hàng.
config-label-shop-type-forum = (Forum)
config-label-shop-channel = Kênh: <#{ $channelId }>

## Shop Channel Type Selection View
config-title-choose-location = {"**"}Thêm cửa hàng - Chọn loại vị trí{"**"}
config-label-text-channel = {"**"}Kênh văn bản{"**"}
config-desc-text-channel = Tạo cửa hàng trong kênh văn bản thông thường.
config-label-forum-thread = {"**"}Thread Forum{"**"}
config-desc-forum-thread = Tạo cửa hàng trong Thread Forum (mới hoặc có sẵn).

## Forum Shop Setup View
config-title-forum-setup = {"**"}Thêm cửa hàng - Thiết lập Thread Forum{"**"}
config-label-step1 = {"**"}Bước 1: Chọn kênh Forum{"**"}
config-label-step2 = {"**"}Bước 2: Chọn tùy chọn Thread{"**"}
config-label-step3 = {"**"}Bước 3: Chọn Thread có sẵn{"**"}
config-desc-create-new-thread =
    {"**"}Tạo Thread mới{"**"}
    Mở biểu mẫu để tạo Thread mới và cấu hình cửa hàng.
config-label-selected-thread = {"**"}Thread đã chọn:{"**"} { $threadName }
config-desc-click-to-configure = Nhấn để cấu hình cửa hàng trong Thread này.

## Manage Shop View
config-title-manage-shop = {"**"}Quản lý cửa hàng: { $shopName }{"**"}
config-label-shop-type = {"**"}Loại:{"**"} { $type }
config-label-shop-type-text = Kênh văn bản
config-label-shop-type-forum-thread = Thread Forum
config-label-shopkeeper = {"**"}Chủ cửa hàng:{"**"} { $name }
config-label-shop-description = {"**"}Mô tả:{"**"} { $description }
config-label-shop-channel-info = {"**"}Kênh:{"**"} <#{ $channelId }>
config-desc-edit-wizard = Sửa chi tiết và vật phẩm cửa hàng qua Hướng dẫn.
config-desc-upload-json = Tải lên định nghĩa JSON mới cho cửa hàng này.
config-desc-download-json = Tải xuống định nghĩa JSON hiện tại.
config-desc-remove-shop = Xóa vĩnh viễn cửa hàng này.

## Edit Shop View
config-title-editing-shop = {"**"}Đang sửa cửa hàng: { $shopName }{"**"}
config-label-shop-shopkeeper = Chủ cửa hàng: {"**"}{ $name }{"**"}

## Stock Limits View
config-title-stock-config = {"**"}Cấu hình tồn kho: { $shopName }{"**"}
config-label-current-utc = Thời gian UTC hiện tại: {"**"}{ $time }{"**"}
config-label-restock-schedule = {"**"}Lịch nhập hàng:{"**"} { $schedule }
config-label-restock-hourly = vào phút :{ $minute }
config-label-restock-daily = lúc { $time } UTC
config-label-restock-weekly = vào { $day } lúc { $time } UTC
config-label-restock-mode = {"**"}Chế độ:{"**"} { $mode }
config-label-restock-full = Nhập hàng đầy đủ
config-label-restock-incremental = Tăng dần (số lượng theo vật phẩm)
config-label-restock-disabled = {"**"}Lịch nhập hàng:{"**"} Đã tắt
config-label-item-stock-limits = {"**"}Giới hạn tồn kho vật phẩm{"**"}
config-msg-no-items-in-shop = Không có vật phẩm trong cửa hàng này.
config-label-stock-with-available = Tối đa: { $max } | Còn lại: { $available }
config-label-stock-increment = Bổ sung: +{ $increment }/chu kỳ
config-label-stock-reserved = Đã đặt: { $reserved }
config-label-stock-not-initialized = Tối đa: { $max } | Còn lại: (chưa khởi tạo)
config-label-stock-unlimited = Tồn kho: Không giới hạn

## Roleplay View
config-title-roleplay = {"**"}Cấu hình máy chủ - Phần thưởng nhập vai{"**"}
config-label-rp-status = {"**"}Trạng thái:{"**"} { $status }
config-label-rp-server-time = ℹ️ {"**"}Giờ máy chủ:{"**"} `{ $time }`
config-label-rp-enabled = Đã bật
config-label-rp-disabled = Đã tắt

config-desc-rp-mode-scheduled = {"```"}Phần thưởng được phân phối một lần, khi gửi đủ số tin nhắn hợp lệ trong khoảng thời gian đặt (hàng giờ, hàng ngày, hoặc hàng tuần).{"```"}
config-desc-rp-mode-accrued = {"```"}Phần thưởng được phân phối lặp lại mỗi khi gửi đủ số tin nhắn hợp lệ.{"```"}

config-label-rp-config-details = {"**"}Chi tiết cấu hình:{"**"}
config-label-rp-mode = {"**"}Chế độ:{"**"} { $mode }
config-label-rp-min-length = {"**"}Độ dài tin nhắn tối thiểu:{"**"} { $length } ký tự
config-label-rp-cooldown = {"**"}Thời gian chờ:{"**"} { $seconds } giây
config-label-rp-frequency-once = {"**"}Tần suất:{"**"} Một lần mỗi { $period }
config-label-rp-reset-time = {"**"}Thời gian đặt lại:{"**"} { $dayAndTime } UTC
config-label-rp-threshold = {"**"}Ngưỡng:{"**"} { $count } tin nhắn đủ điều kiện
config-label-rp-frequency-every = {"**"}Tần suất:{"**"} Mỗi { $count } tin nhắn đủ điều kiện

config-label-rp-channels = {"**"}Kênh nhập vai:{"**"}
config-msg-rp-no-channels = Chưa cấu hình.
config-label-rp-channels-more = ...và { $count } nữa.

config-label-rp-rewards = {"**"}Phần thưởng:{"**"}
config-msg-rp-no-rewards = Chưa cấu hình.
config-label-rp-experience = {"**"}Kinh nghiệm:{"**"} { $xp }
config-label-rp-items = {"**"}Vật phẩm:{"**"}
config-label-rp-currency = {"**"}Tiền tệ:{"**"}

config-label-rp-notifications = {"**"}Thông báo phần thưởng:{"**"} { $mode }
config-desc-rp-notifications = Thông báo cho người chơi khi họ nhận phần thưởng nhập vai, ngay trong kênh nơi họ nhận được hoặc trong một kênh nhật ký riêng.
config-label-rp-notification-channel = {"**"}Kênh thông báo:{"**"} { $channel }
config-label-rp-notification-timeout = {"**"}Thời gian tự xóa tin nhắn trong kênh:{"**"} { $seconds } giây
config-label-rp-notification-timeout-persist = {"**"}Thời gian tự xóa tin nhắn trong kênh:{"**"} Không có (tin nhắn được giữ lại)
config-msg-rp-notification-channel-none = ⚠️ Chưa cấu hình. Thông báo sẽ không được gửi cho đến khi chọn một kênh.

## Language View
config-title-language = {"**"}Cấu hình máy chủ - Ngôn ngữ{"**"}
config-server-language-help =
    Cài đặt này cho phép bạn chỉ định ngôn ngữ mặc định cho các phản hồi và tin nhắn {"**"}công khai{"**"} của ReQuest trong máy chủ này. Phản hồi công khai bao gồm:
    - Bài đăng trên bảng Quest và bảng người chơi
    - Tin nhắn tóm tắt Quest và kênh nhật ký
    - Nhập hàng cửa hàng
    - Tiêu thụ vật phẩm của người chơi

    Cài đặt này chỉ ảnh hưởng đến văn bản tĩnh được bot tạo, và không dịch nội dung động như tên vật phẩm hoặc mô tả quest do người dùng nhập.

    Phản hồi và menu cá nhân không bị ảnh hưởng bởi cài đặt này.
config-label-server-language = {"**"}Ngôn ngữ máy chủ:{"**"} { $language }
config-label-server-language-default = {"**"}Ngôn ngữ máy chủ:{"**"} Mặc định (không ghi đè)
config-select-placeholder-server-language = Chọn ngôn ngữ máy chủ
config-select-option-default = Mặc định (không ghi đè)
config-select-desc-default = Sử dụng tùy chọn cá nhân của người dùng hoặc ngôn ngữ Discord.

# Quest Roles
config-btn-quest-roles = Vai trò Quest
config-btn-manage-gm-quest-roles = Quản lý

config-modal-title-confirm-quest-role-removal = Xác nhận xóa vai trò
config-modal-label-remove-quest-role = Xóa { $roleName } khỏi { $gmName }?

# QuestRoleModeSelect
config-select-placeholder-quest-role-mode = Chọn chế độ vai trò Quest
config-select-option-quest-role-disabled = Đã tắt
config-select-desc-quest-role-disabled = Không có vai trò nào được tạo hoặc gán.
config-select-option-quest-role-temporary = Tạm thời
config-select-desc-quest-role-temporary = GM có thể tạo vai trò tạm thời cho mỗi quest.
config-select-option-quest-role-static = Cố định
config-select-desc-quest-role-static = GM chọn từ các vai trò máy chủ được gán trước.

# AddGMQuestRoleSelect
config-select-placeholder-add-quest-role = Gán vai trò máy chủ cho GM này

## Quest Roles View
config-title-quest-roles = {"**"}Cấu hình máy chủ - Vai trò Quest{"**"}

config-label-quest-role-mode-disabled = {"**"}Chế độ vai trò Quest:{"**"} Đã tắt
    Không có vai trò nào được tạo hoặc gán trong quest.
config-label-quest-role-mode-temporary = {"**"}Chế độ vai trò Quest:{"**"} Tạm thời
    GM có thể tùy chọn tạo vai trò tạm thời khi tạo quest.
    Vai trò sẽ bị xóa khi quest hoàn thành hoặc bị hủy.
config-label-quest-role-mode-static = {"**"}Chế độ vai trò Quest:{"**"} Cố định
    GM chọn từ các vai trò máy chủ được gán trước. Vai trò được gán cho
    thành viên đội hình trong quest nhưng không bao giờ bị xóa.

## Static Quest Role Assignments View
config-title-static-quest-roles = {"**"}Cấu hình máy chủ - Gán vai trò Quest cố định{"**"}
config-label-manage-assignments = Quản lý gán vai trò
config-desc-manage-assignments =
    Gán các vai trò máy chủ hiện có cho GM để sử dụng trong quest.
    Vai trò phải thấp hơn vai trò cao nhất của ReQuest trong hệ thống phân cấp máy chủ.
config-msg-no-gm-members = Không tìm thấy thành viên nào có vai trò GM trên máy chủ này.
config-label-no-roles-assigned = Chưa gán vai trò quest nào
config-label-more-roles = (+{ $count } nữa)

## GM Quest Role Assign View
config-title-gm-quest-role-assign = {"**"}Quản lý vai trò Quest — { $gmName }{"**"}
config-error-unmanageable-roles = Các vai trò sau không thể được gán vì chúng được quản lý bởi tích hợp, là vai trò mặc định hoặc cao hơn vai trò cao nhất của ReQuest: { $roles }
config-error-quest-role-limit = GM này đã đạt tối đa { $limit } vai trò quest được gán.
config-label-quest-role-count = Vai trò đã gán: { $count }/{ $limit }
