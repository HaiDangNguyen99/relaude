# relaude

🇻🇳 Plugin do người Việt Nam làm, README và lời nhắc bằng tiếng Việt.

**re + Claude**: Claude quay lại phiên mới mà vẫn nhớ việc cũ. Tên đọc gần giống *relay* (tiếp sức): phiên trước chuyền tệp bàn giao cho phiên sau.

Plugin cho Claude Code (chạy được cả với Codex và Antigravity) giúp Claude nhớ việc giữa các phiên. Mọi thứ chạy bằng hook Python, **không gọi AI**, mỗi lượt chỉ thêm một dòng nhắc ngắn. Phần nạp vào phiên chỉ là vài dòng mục lục.

Ý tưởng lấy từ một hệ thống hook đang chạy hằng ngày, thêm phần nhật ký phiên học từ claude-mem (bỏ observer AI, Chroma, tài khoản, telemetry).

## Làm gì

| Lúc | Plugin làm |
|---|---|
| Mỗi tin nhắn | Đo context. Lượt 1, mỗi 10 lượt, ngay sau compact và khi sắp nén thì nhắc đầy đủ (khoảng 350 ký tự). Các lượt khác chỉ một dòng ngắn (khoảng 75 ký tự). Còn 5% nữa tới ngưỡng thì máy tự viết khung `ban-giao_<ngày>_<mã phiên>.md` từ nhật ký, Claude chỉ điền phần "(điền)". |
| Trước compact | Chụp 5 tin gần nhất của người dùng, sao lưu tệp bàn giao vào `_doi/tom-tat-compact/`. |
| Sau compact hoặc /clear | Nạp lại đúng tệp bàn giao và ảnh chụp của phiên đó, không nhầm sang phiên khác. Tệp phiên đã sửa mà sau đó bị luồng khác hoặc lệnh shell đổi nội dung thì nhắc đọc lại trước khi làm theo bàn giao. |
| Mỗi lượt xong | Ghi đè `_doi/nhat-ky-phien/<ngày>_<mã phiên>.md`: tin mở đầu, 10 lượt cuối (tin người dùng → câu trả lời của Claude), các tệp đã tạo hoặc sửa. |
| Mỗi lệnh Bash | Chuyển lệnh qua **rtk** để rút gọn kết quả trước khi Claude đọc (rtk tự đo: tiết kiệm khoảng 30% token ở kết quả lệnh). |
| Mở phiên mới | Nạp mục lục 5 phiên gần nhất của dự án, khoảng 300 token. Cần chi tiết thì Claude tự mở tệp hoặc dùng grep. |

Chữ bọc trong `<private>...</private>` không bị ghi vào nhật ký hay ảnh chụp.

## Cài

Cần Python 3.8 trở lên trên PATH (lệnh `python3` hoặc `python`).

Trong Claude Code:

```
/plugin marketplace add HaiDangNguyen99/relaude
/plugin install relaude@relaude
```

Bản tải về máy thì thay `HaiDangNguyen99/relaude` bằng đường dẫn thư mục.

Đặt ngưỡng nén tự động cho khớp với plugin, trong `~/.claude/settings.json`:

```json
{ "env": { "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "30" } }
```

### Codex

Codex (0.169 trở lên) dùng cùng `scripts/phien.py`: đọc rollout Codex để đo context (`token_count`), lấy cửa sổ từ `model_context_window` và ngưỡng từ `model_auto_compact_token_limit` trong `~/.codex/config.toml`. Thêm vào `~/.codex/hooks.json` (thay `<relaude>` bằng thư mục repo này):

```json
{
  "hooks": {
    "UserPromptSubmit": [{ "hooks": [{ "type": "command", "command": "python \"<relaude>/scripts/phien.py\" do", "timeout": 15 }] }],
    "PreCompact": [{ "matcher": "^(auto|manual)$", "hooks": [{ "type": "command", "command": "python \"<relaude>/scripts/phien.py\" truoc", "timeout": 15 }] }],
    "SessionStart": [{ "hooks": [{ "type": "command", "command": "python \"<relaude>/scripts/phien.py\" nap", "timeout": 15 }] }],
    "Stop": [{ "hooks": [{ "type": "command", "command": "python \"<relaude>/scripts/phien.py\" ket", "timeout": 15 }] }]
  }
}
```

Hook mới phải được duyệt (trust) trong Codex thì mới chạy. Hook của agent con (có `agent_id`, dùng chung `session_id` với phiên cha) được bỏ qua để không ghi đè nhật ký phiên cha. rtk chưa gắn cho Codex.

### Antigravity (agy)

Gốc repo là một plugin agy (`plugin.json`, `hooks.json`): chép cả thư mục vào `~/.gemini/config/plugins/relaude`, kiểm bằng `agy plugin validate`. agy không có PreCompact: `PreInvocation` đo context, dựng khung bàn giao khi gần ngưỡng, thấy bản ghi `CHECKPOINT` mới thì lưu tóm tắt và nạp lại bàn giao. rtk chạy cho `run_command`, bỏ qua lệnh ghi, đẩy, xóa.

## rtk đi kèm

relaude dùng [rtk](https://github.com/rtk-ai/rtk) (Rust, của rtk-ai) để rút gọn kết quả lệnh. Không cần làm gì thêm:
- **Máy chưa có rtk:** lúc mở phiên, relaude tự cài nền bằng trình cài chính thức: `winget install rtk-ai.rtk` (Windows), `brew install rtk` (Mac), `install.sh` của rtk (Linux). Cài hỏng thì 24 giờ sau thử lại. Nhật ký ở `~/.claude/relaude/rtk-cai.log`.
- **Máy có rtk mà chưa bật:** relaude tự bật cho mọi lệnh Bash.
- **Đã tự khai hook rtk trong settings.json:** relaude để yên, không chạy trùng.
- **Không muốn dùng rtk:** đặt `"rtk": false` trong `.claude/phien.json`, hoặc biến môi trường `RELAUDE_RTK=0`. `RELAUDE_RTK=1` ép chạy kể cả khi settings.json đã khai hook rtk (app tự chạy SDK với hook người dùng tắt, như Beacon).
- rtk có bản thường và bản mã nguồn mở Apache-2.0 (`RTK_EDITION=oss`, `brew install rtk-ai/tap/rtk-oss`). Muốn bản nào thì cài trước, relaude sẽ dùng bản đã có.
- Kiểm trạng thái: `python scripts/rtk.py kiem`.

## Cấu hình (tùy chọn)

Tạo tệp `<dự án>/.claude/phien.json`. Mọi khóa đều có thể bỏ trống:

```json
{
  "nguong": 0,
  "cua_so": 0,
  "mui_gio": 7,
  "so_phien": 5,
  "dong_cuoi": "context",
  "nhac_do_truoc": false,
  "tim_them": [],
  "tat": false,
  "nhac_lai": 10
}
```

Ý nghĩa từng khóa (đặt chung cho mọi dự án trong `~/.claude/relaude/cau-hinh.json`; `phien.json` của dự án đè lên):
- `nguong`: phần trăm context mà máy tự nén. Bỏ trống thì theo `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE`, không có thì 80.
- `cua_so`: cửa sổ context của model. Bỏ trống thì plugin tự biết: thử 200k trước, sau lần máy tự nén đầu tiên thì nhớ đúng cửa sổ của model đó.
- `mui_gio`: giờ lệch so với UTC. Việt Nam là 7.
- `so_phien`: số phiên cũ đưa vào mục lục.
- `dong_cuoi`: ghi gì ở cuối câu trả lời. `context` chỉ ghi số context; `day_du` ghi thêm dòng "Kiến thức và skill đã áp dụng"; `tat` không ghi gì.
- `nhac_do_truoc`: mỗi lượt nhắc Claude đo hoặc mở tệp trước khi nói về số liệu.
- `tim_them`: các thư mục khác để tìm tệp bàn giao.
- `thu_muc_ban_giao`: thư mục (tính từ gốc dự án) để ghi tệp bàn giao, ví dụ `_doi/ban-giao`. Bỏ trống thì ghi ở gốc dự án. Tệp cũ ở gốc dự án và trong `<thư mục>/cu` vẫn được nạp lại.
- `nap_theo_tu_khoa`: danh sách tệp tham chiếu nạp vào context khi tin nhắn có từ khóa. Mỗi mục gồm `tu_khoa` (danh sách), `tep` (đường dẫn), tùy chọn `dau` và `cuoi` (chỉ lấy đoạn giữa hai dấu này) và `loi` (dòng mở đầu). Mặc định là danh sách trống.
- `tat`: tắt plugin ở dự án này.
- `nhac_lai`: cứ bao nhiêu lượt thì nhắc đầy đủ một lần.
- `rtk`: `false` để tắt phần rtk.

Plugin tìm `phien.json` từ thư mục đang làm việc đi ngược lên các thư mục cha. Thư mục nào chứa tệp đó là gốc, nơi lưu `_doi/` và tệp bàn giao. Không có tệp này thì gốc là thư mục dự án.

## Lệnh

Hai lệnh dưới đây chạy từ thư mục dự án:
- `python scripts/phien.py tim "từ khóa"`: tìm trong nhật ký phiên và các tệp bàn giao, chạy được trên Windows, Mac và Linux.
- `python scripts/phien.py tu-kiem`: tự kiểm các hook của Claude Code, Codex và agy trên dự án giả.

## Lưu ý

- Máy đã khai hook `phien.py` trong `settings.json` thì đừng cài plugin này, vì hai bộ sẽ chạy trùng.
- Thêm `_doi/` vào `.gitignore` nếu không muốn nhật ký phiên lên git.
- relaude là dự án cộng đồng, không phải sản phẩm chính thức của Anthropic. "Claude" là nhãn hiệu của Anthropic.
