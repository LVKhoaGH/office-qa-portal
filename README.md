# Office QA & Formatter Portal

Local Web UI (FastAPI + Uvicorn) đóng gói thành 1 file `OfficeQAPortal.exe`. Giai đoạn 1: module Word `.docx`.

## Chạy dev
```
pip install -r requirements-dev.txt
python main.py            # mở trình duyệt tại 127.0.0.1:<port>
python main.py --selftest # kiểm tra pipeline end-to-end
pytest -q tests
```

## Build exe (local, Windows)
```
pyinstaller OfficeQAPortal.spec --noconfirm --clean   # -> dist\OfficeQAPortal.exe
```

## Thêm module mới (Excel / PowerPoint)
1. Vendor script của skill vào `vendor/skill_scripts/` (recalc.py, clean.py, thumbnail.py).
2. Viết `plugins/<x>_plugin.py` kế thừa `OfficePlugin`, đặt `status = "ready"`, cài `steps()` + `run(job)`.
3. Dùng `core.external_tools.resolve("soffice" | "pdftoppm")` để lấy đường dẫn công cụ ngoài.
4. Đã đăng ký sẵn trong `plugins/__init__.py`.

## Ghi chú vận hành
- Server chỉ bind `127.0.0.1`, có token + cookie SameSite=Strict + kiểm tra Host/Origin.
- Đóng tab trình duyệt → app tự thoát sau `idle_shutdown_minutes` (mặc định 10 phút) hoặc bấm *Shutdown App*.
- Log: `%LOCALAPPDATA%\OfficeQAPortal\app.log`; cấu hình: `config.json` cùng thư mục.
- Nếu Defender/AV chặn exe `--onefile` chưa ký: nhờ IT whitelist theo SHA256 (file `.sha256` trong Release).
