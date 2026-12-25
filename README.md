# Wallet MCP: sổ chi tiêu

MCP server gồm 5 tool (`query`, `summary`, `create`, `update`, `delete`) để ghi và xem thu chi cá nhân bằng cách trò chuyện với Claude. Một người dùng, chạy qua stdio, dữ liệu nằm trong một file SQLite, tiền tệ VND.

## Cài đặt

Cần Python 3.11 trở lên.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python seed_demo.py      # tạo data\demo.db với 10 khoản mẫu
```

## Kết nối Claude Desktop

1. Mở Settings → Developer → Edit Config.
2. Chép mục `wallet` trong `claude_desktop_config.example.json` vào `mcpServers`, sửa đường dẫn nếu dự án nằm chỗ khác.
3. Thoát hẳn Claude Desktop rồi mở lại.

File mẫu trỏ vào sổ demo. Khi muốn dùng thật, xóa phần `env`: dữ liệu sẽ nằm ở `data\wallet.db`, tự tạo khi dùng lần đầu. Sau đó ghi số tiền đang có thành một khoản thu, ghi chú “số dư ban đầu”.

Sao lưu: chép file `data\wallet.db`.

## Cấu trúc

- `server.py`: khai báo 5 tool, mô tả cho LLM, đánh dấu chỉ đọc hoặc phá dữ liệu
- `store.py`: SQLite, kiểm tra dữ liệu, tính tổng
- `seed_demo.py`: sổ mẫu
- `tests/`: chạy bằng `.venv\Scripts\python -m pytest`

## Các lựa chọn proposal chưa nói rõ

- `summary` không có ngày cuối thì tính đến hôm nay, nên khoản ghi trước cho tương lai chưa vào số dư. `query` không có ngày thì không giới hạn.
- “Số dư ban đầu” là một khoản thu, nên cũng nằm trong tổng thu của tháng ghi nó.
- Từ khóa không phân biệt hoa thường nhưng phân biệt dấu: “ca phe” không khớp “cà phê”.
- `query` trả về khoản mới nhất trước.
