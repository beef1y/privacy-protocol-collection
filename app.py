from __future__ import annotations

import cgi
import json
import os
import random
import re
import secrets
import time
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote


BASE_DIR = Path(__file__).resolve().parent
PUBLIC_DIR = BASE_DIR / "public"
UPLOAD_DIR = Path(os.environ.get("UPLOAD_DIR", BASE_DIR / "uploads")).resolve()
RECORDS_FILE = UPLOAD_DIR / "records.json"
MAX_FILE_BYTES = int(os.environ.get("MAX_FILE_MB", "20")) * 1024 * 1024
MAX_REQUEST_BYTES = int(os.environ.get("MAX_REQUEST_MB", "80")) * 1024 * 1024
RATE_LIMIT_WINDOW_SECONDS = int(os.environ.get("RATE_LIMIT_WINDOW_SECONDS", "600"))
RATE_LIMIT_MAX_UPLOADS = int(os.environ.get("RATE_LIMIT_MAX_UPLOADS", "5"))
CAPTCHA_TTL_SECONDS = int(os.environ.get("CAPTCHA_TTL_SECONDS", "300"))

RATE_LIMITS: dict[str, list[float]] = {}
CAPTCHA_STORE: dict[str, tuple[str, float]] = {}

ALLOWED_EXTENSIONS = {
    ".pdf",
    ".md",
    ".markdown",
    ".html",
    ".htm",
    ".doc",
    ".docx",
    ".txt",
    ".rtf",
    ".odt",
    ".wps",
    ".xml",
}


def sanitize_name(value: str, fallback: str = "未命名") -> str:
    value = (value or "").strip()
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value)
    value = re.sub(r"\s+", " ", value).strip(". ")
    return value or fallback


def sanitize_code(value: str, fallback: str = "unknown") -> str:
    value = (value or "").strip().lower()
    value = re.sub(r"[^a-z0-9_-]", "-", value)
    value = re.sub(r"-+", "-", value).strip("-_")
    return value or fallback


def next_available_path(path: Path) -> Path:
    if not path.exists():
        return path

    stem = path.stem
    suffix = path.suffix
    parent = path.parent
    index = 1
    while True:
        candidate = parent / f"{stem}_{index}{suffix}"
        if not candidate.exists():
            return candidate
        index += 1


def load_records() -> list[dict]:
    if not RECORDS_FILE.exists():
        return []
    try:
        return json.loads(RECORDS_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []


def save_records(records: list[dict]) -> None:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    RECORDS_FILE.write_text(
        json.dumps(records, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def human_size(size: int) -> str:
    mb = size / 1024 / 1024
    return f"{mb:.0f}MB" if mb >= 1 else f"{size}B"


def cleanup_expired_captchas() -> None:
    now = time.time()
    expired = [token for token, (_, expires_at) in CAPTCHA_STORE.items() if expires_at < now]
    for token in expired:
        CAPTCHA_STORE.pop(token, None)


def make_captcha() -> dict:
    cleanup_expired_captchas()
    left = random.randint(2, 9)
    right = random.randint(1, 9)
    token = secrets.token_urlsafe(24)
    CAPTCHA_STORE[token] = (str(left + right), time.time() + CAPTCHA_TTL_SECONDS)
    return {
        "token": token,
        "question": f"{left} + {right} = ?",
        "expiresIn": CAPTCHA_TTL_SECONDS,
    }


def verify_captcha(token: str, answer: str) -> bool:
    cleanup_expired_captchas()
    expected = CAPTCHA_STORE.pop((token or "").strip(), None)
    if not expected:
        return False
    return (answer or "").strip() == expected[0]


def is_rate_limited(ip: str) -> bool:
    now = time.time()
    recent = [stamp for stamp in RATE_LIMITS.get(ip, []) if now - stamp < RATE_LIMIT_WINDOW_SECONDS]
    RATE_LIMITS[ip] = recent
    return len(recent) >= RATE_LIMIT_MAX_UPLOADS


def record_upload_attempt(ip: str) -> None:
    now = time.time()
    recent = [stamp for stamp in RATE_LIMITS.get(ip, []) if now - stamp < RATE_LIMIT_WINDOW_SECONDS]
    recent.append(now)
    RATE_LIMITS[ip] = recent


def display_path(path: Path) -> str:
    try:
        return str(path.relative_to(BASE_DIR)).replace("\\", "/")
    except ValueError:
        return str(path)


class ProtocolCollectHandler(SimpleHTTPRequestHandler):
    def translate_path(self, path: str) -> str:
        path = unquote(path.split("?", 1)[0].split("#", 1)[0])
        if path == "/" or path == "":
            return str(PUBLIC_DIR / "index.html")
        if path.startswith("/uploads/"):
            relative = path.removeprefix("/uploads/")
            target = (UPLOAD_DIR / relative).resolve()
            if target.is_relative_to(UPLOAD_DIR.resolve()):
                return str(target)
            return str(PUBLIC_DIR / "__not_found__")

        target = (PUBLIC_DIR / path.lstrip("/")).resolve()
        if target.is_relative_to(PUBLIC_DIR.resolve()):
            return str(target)
        return str(PUBLIC_DIR / "__not_found__")

    def do_GET(self) -> None:
        if self.path == "/api/captcha":
            self.send_json(make_captcha())
            return
        if self.path == "/api/records":
            self.send_json({"records": load_records()})
            return
        super().do_GET()

    def do_POST(self) -> None:
        if self.path != "/api/upload":
            self.send_error(404, "Not found")
            return

        client_ip = self.client_ip()
        if is_rate_limited(client_ip):
            self.send_json(
                {"error": f"上传过于频繁，请 {RATE_LIMIT_WINDOW_SECONDS // 60} 分钟后再试。"},
                429,
            )
            return

        content_length = self.headers.get("Content-Length", "")
        if not content_length.isdigit():
            self.send_json({"error": "无法识别上传大小。"}, 411)
            return
        if int(content_length) > MAX_REQUEST_BYTES:
            self.send_json(
                {"error": f"本次上传总大小不能超过 {human_size(MAX_REQUEST_BYTES)}。"},
                413,
            )
            return

        content_type = self.headers.get("Content-Type", "")
        if not content_type.startswith("multipart/form-data"):
            self.send_json({"error": "请使用 multipart/form-data 上传。"}, 400)
            return

        form = cgi.FieldStorage(
            fp=self.rfile,
            headers=self.headers,
            environ={
                "REQUEST_METHOD": "POST",
                "CONTENT_TYPE": content_type,
            },
        )

        software_name = self.get_field(form, "softwareName")
        industry = self.get_field(form, "industry")
        region_code = self.get_field(form, "regionCode")
        region_name = self.get_field(form, "regionName")
        protocol_names = self.get_list(form, "protocolName")
        language_codes = self.get_list(form, "languageCode")
        language_names = self.get_list(form, "languageName")
        captcha_token = self.get_field(form, "captchaToken")
        captcha_answer = self.get_field(form, "captchaAnswer")
        files = self.get_file_list(form, "protocolFile")

        if not verify_captcha(captcha_token, captcha_answer):
            self.send_json({"error": "验证码不正确或已过期，请刷新后重试。"}, 400)
            return

        record_upload_attempt(client_ip)

        missing = []
        if not software_name:
            missing.append("协议软件名称")
        if not industry:
            missing.append("软件所在行业")
        if not region_code:
            missing.append("服务地区")
        if not files:
            missing.append("协议文件")
        if missing:
            self.send_json({"error": "缺少必填项：" + "、".join(missing)}, 400)
            return

        if not (len(protocol_names) == len(language_codes) == len(files)):
            self.send_json({"error": "协议名称、语言和文件数量不一致。"}, 400)
            return

        app_dir = UPLOAD_DIR / f"{sanitize_name(industry)}_{sanitize_name(software_name)}"
        region_dir = app_dir / sanitize_code(region_code)
        region_dir.mkdir(parents=True, exist_ok=True)

        saved = []
        saved_targets: list[Path] = []
        for index, file_item in enumerate(files):
            original_name = sanitize_name(file_item.filename or "protocol")
            ext = Path(original_name).suffix.lower()
            if ext not in ALLOWED_EXTENSIONS:
                self.send_json(
                    {
                        "error": f"{original_name} 格式不支持。允许格式：pdf、md、html、word、txt、rtf、odt 等常见文本格式。"
                    },
                    400,
                )
                return

            protocol_name = protocol_names[index]
            language_code = language_codes[index]
            if not protocol_name or not language_code:
                self.send_json({"error": "每个协议都需要填写协议名称和语言。"}, 400)
                return

            filename = f"{sanitize_name(protocol_name)}_{sanitize_code(language_code)}{ext}"
            target = next_available_path(region_dir / filename)
            file_size = self.save_limited_file(file_item, target)
            if file_size > MAX_FILE_BYTES:
                self.remove_targets(saved_targets + [target])
                self.send_json(
                    {"error": f"{original_name} 超过单文件大小限制 {human_size(MAX_FILE_BYTES)}。"},
                    413,
                )
                return
            saved_targets.append(target)

            saved.append(
                {
                    "softwareName": software_name.strip(),
                    "industry": industry.strip(),
                    "regionName": region_name.strip(),
                    "regionCode": sanitize_code(region_code),
                    "protocolName": protocol_name.strip(),
                    "languageName": language_names[index].strip() if index < len(language_names) else "",
                    "languageCode": sanitize_code(language_code),
                    "originalFilename": original_name,
                    "storedPath": display_path(target),
                    "uploadedAt": datetime.now(timezone.utc).isoformat(),
                }
            )

        records = load_records()
        records.extend(saved)
        save_records(records)
        self.send_json({"message": "上传成功", "files": saved})

    def client_ip(self) -> str:
        forwarded_for = self.headers.get("X-Forwarded-For", "")
        if forwarded_for:
            return forwarded_for.split(",", 1)[0].strip()
        return self.client_address[0]

    def save_limited_file(self, file_item: cgi.FieldStorage, target: Path) -> int:
        written = 0
        with target.open("wb") as output:
            while True:
                chunk = file_item.file.read(1024 * 1024)
                if not chunk:
                    break
                written += len(chunk)
                if written > MAX_FILE_BYTES:
                    break
                output.write(chunk)
        return written

    def remove_targets(self, targets: list[Path]) -> None:
        for target in targets:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass

    def get_field(self, form: cgi.FieldStorage, name: str) -> str:
        item = form[name] if name in form else None
        if item is None or isinstance(item, list):
            return ""
        return item.value if isinstance(item.value, str) else ""

    def get_list(self, form: cgi.FieldStorage, name: str) -> list[str]:
        if name not in form:
            return []
        items = form[name]
        if not isinstance(items, list):
            items = [items]
        return [item.value if isinstance(item.value, str) else "" for item in items]

    def get_file_list(self, form: cgi.FieldStorage, name: str) -> list[cgi.FieldStorage]:
        if name not in form:
            return []
        items = form[name]
        if not isinstance(items, list):
            items = [items]
        return [item for item in items if item.filename and item.file]

    def send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    os.chdir(BASE_DIR)
    PUBLIC_DIR.mkdir(exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer((host, port), ProtocolCollectHandler)
    print(f"隐私协议收集平台已启动：http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
