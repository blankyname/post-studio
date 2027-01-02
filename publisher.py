"""Post Studio. A private, single-publisher Telegram bot, using the standard library."""
import argparse
import getpass
import http.client
import io
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import sys
import time
from html.parser import HTMLParser
from urllib.parse import urlencode, urlsplit
import warnings
import webbrowser
import zipfile

MAX_FILE = 19 * 1024 * 1024
MAX_MESSAGE = 1024 * 1024
EXPIRES = 600
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,64}")
BUNDLE = re.compile(r"telegram-post(?:-[A-Za-z0-9_-]{1,64})?(?: \(\d+\)| \d+)?\.zip", re.I)
MEDIA_NAME = re.compile(r"([A-Za-z0-9_-]{1,64})\.(png|jpg|webp|mp4|gif)")
EXTRAS = {"post.txt", "premium.md", "rich.md", "rich-html.txt", "README.txt"}
MIME = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp", "mp4": "video/mp4", "gif": "image/gif"}
GIF_LIMIT = 4096
SINGLE_GIF = "GIF можно вставить только в отдельный блок «Медиа»."


class Problem(Exception):
    """User-safe local validation failure."""


class APIError(Exception):
    """Never pass a request URL, API response or exception from the transport to a log."""

    def __init__(self, code=0, retry=0):
        self.code = code
        self.retry = min(300, max(0, retry))
        super().__init__("Telegram " + (str(code) if code else "недоступен"))

    @property
    def uncertain(self):
        return not self.code or self.code >= 500


def require(ok, message="Неверный формат поста. Скачайте новый ZIP в редакторе."):
    if not ok:
        raise Problem(message)


def integer(x):
    return type(x) is int


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result)
        result[key] = value
    return result


def acceptable_url(s):
    try:
        u = urlsplit(s)
        return (u.scheme in ("http", "https") and u.hostname and not u.username and
                not u.password and not re.search(r"[\s<>\\\x00-\x1f]", s))
    except (ValueError, TypeError):
        return False


class ValidateTags(HTMLParser):
    """Validate editor-specific media and actions. Telegram renders the markdown."""

    def __init__(self, types):
        super().__init__(convert_charrefs=False)
        self.types = types
        self.refs = {}
        self.media_count = 0
        self.parents = []
        self.figure_count = 0
        self.figure_gif = False

    def handle_endtag(self, tag):
        if self.parents and self.parents[-1] == tag:
            self.parents.pop()

    def handle_starttag(self, tag, attrs):
        values = unique(attrs)
        if tag == "figure" and not self.parents:
            self.figure_count = 0
            self.figure_gif = False
        if tag == "tg-button":
            kind = values.get("type")
            require(kind in ("url", "copy_text"), "Поддерживаются кнопки ссылки и копирования.")
            field = "url" if kind == "url" else "text"
            value = values.get(field)
            require(set(values) <= {"type", "style", field} and isinstance(value, str))
            require(values.get("style", "") in ("", "primary", "danger", "success"))
            require(acceptable_url(value) if kind == "url" else 0 < len(value) <= 256)
        if tag in ("img", "video"):
            self.media_count += 1
            require(self.media_count <= 50)
            src = values.get("src") or ""
            match = re.fullmatch(r"tg://(photo|video)\?id=([A-Za-z0-9_-]{1,64})", src)
            if match:
                kind, ident = match.groups()
                require(kind == ("photo" if tag == "img" else "video"))
                animation = self.types.get(ident) == "animation"
                if animation:
                    require(kind == "video")
                    kind = "animation"
                require(self.refs.setdefault(ident, kind) == kind)
            else:
                require(acceptable_url(src), "Укажите прямую ссылку либо добавьте файл в редакторе.")
                animation = urlsplit(src).path.lower().endswith(".gif")
            if animation:
                require(tag == "video" and self.parents in ([], ["figure"]), SINGLE_GIF)
            if self.parents and self.parents[0] == "figure":
                self.figure_count += 1
                self.figure_gif |= animation
                require(not self.figure_gif or self.figure_count == 1, SINGLE_GIF)
        if tag not in ("img", "br", "hr", "wbr", "source", "track", "col"):
            self.parents.append(tag)


def parse_message(obj):
    require(type(obj) is dict and set(obj) <= {"markdown", "media"})
    md = obj.get("markdown")
    require(isinstance(md, str) and md.strip() and len(md) <= 200000 and "\x00" not in md)
    media = obj.get("media", [])
    require(type(media) is list and len(media) <= 50)
    ids = {}
    for it in media:
        require(type(it) is dict and set(it) == {"id", "media"})
        ident = it["id"]
        require(isinstance(ident, str) and IDENTIFIER.fullmatch(ident) and ident not in ids)
        require(ident.lower() not in {"chat_id", "rich_message", "reply_markup", "protect_content",
                                      "allow_paid_broadcast", "disable_notification", "media"})
        file = it["media"]
        require(type(file) is dict and set(file) == {"type", "media"})
        require(file["type"] in ("photo", "video", "animation") and file["media"] == "attach://" + ident)
        ids[ident] = file["type"]
    try:
        md.encode("utf-8")
        parser = ValidateTags(ids)
        parser.feed(md)
        parser.close()
    except (ValueError, AssertionError, TypeError, RecursionError) as exc:
        raise Problem("Не удалось проверить разметку.") from exc
    require(ids == parser.refs, "Не хватает вложений. Отправьте ZIP из редактора со всеми файлами.")
    return ids


def check_gif_frame(data, pos, colors, pixels):
    """Track LZW string lengths, never allocate a decoded image or canvas."""
    minimum = data[pos]
    require(2 <= minimum <= 8)
    clear = 1 << minimum
    end = clear + 1
    lengths = [1] * clear + [0] * (4096 - clear)
    width, next_code = minimum + 1, end + 1
    previous = bits = available = 0
    first = True
    pos += 1
    while data[pos]:
        stop = pos + 1 + data[pos]
        require(stop < len(data))
        pos += 1
        while pos < stop:
            bits |= data[pos] << available
            available += 8
            pos += 1
            while available >= width:
                code = bits & ((1 << width) - 1)
                bits >>= width
                available -= width
                if first:
                    require(code == clear)
                    first = False
                if code == clear:
                    width, next_code, previous = minimum + 1, end + 1, 0
                    continue
                if code == end:
                    require(pixels == 0 and pos == stop and data[pos] == 0)
                    return pos + 1
                if code < clear:
                    require(code < colors)
                else:
                    require(previous and code <= next_code)
                length = previous + 1 if code == next_code else lengths[code]
                pixels -= length
                require(pixels >= 0)
                if previous and next_code < 4096:
                    lengths[next_code] = previous + 1
                    next_code += 1
                    if next_code == 1 << width and width < 12:
                        width += 1
                previous = length
    raise Problem("Не удалось прочитать кадр GIF.")


def check_gif(data):
    """Validate a complete GIF87a/89a, including local palettes and frame bounds."""
    def word(offset):
        return data[offset] | (data[offset+1] << 8)

    def palette(flags):
        return 2 << (flags & 7) if flags & 128 else 0

    try:
        require(data[:6] in (b"GIF87a", b"GIF89a"))
        width, height = word(6), word(8)
        require(width and height and width + height <= 10000 and max(width, height) <= min(width, height)*20)
        colors = palette(data[10])
        require(not colors or data[11] < colors)
        pos = 13 + 3*colors
        frames = 0
        control = None
        while True:
            marker = data[pos]
            pos += 1
            if marker == 0x3B:
                require(frames and pos == len(data) and control is None)
                return
            if marker == 0x21:
                label = data[pos]
                pos += 1
                if label == 0xF9:
                    require(control is None and data[pos] == 4 and data[pos+1] < 16 and data[pos+5] == 0)
                    control = data[pos+4] if data[pos+1] & 1 else -1
                    pos += 6
                    continue
                require(label in (0xFE, 0xFF))
                if label == 0xFF:
                    require(data[pos] == 11)
                while data[pos]:
                    pos += data[pos] + 1
                pos += 1
                continue
            require(marker == 0x2C)
            frames += 1
            require(frames <= GIF_LIMIT)
            w, h = word(pos+4), word(pos+6)
            require(w and h and word(pos)+w <= width and word(pos+2)+h <= height)
            flags = data[pos+8]
            local = palette(flags)
            active = local or colors
            require(not flags & 0x18 and active and (control is None or control < active))
            control = None
            pos = check_gif_frame(data, pos+9+3*local, active, w*h)
    except (IndexError, Problem):
        raise Problem("Некорректный GIF. Проверьте файл и лимит в 4096 кадров.") from None


def signature(data, ext):
    if ext == "png":
        return data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR"
    if ext == "jpg":
        return data.startswith(b"\xff\xd8\xff")
    if ext == "webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return ext == "mp4" and data[4:8] == b"ftyp"


def unpack(data):
    require(0 < len(data) <= MAX_FILE, "Отправьте ZIP до 19 МиБ.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = archive.infolist()
            require(1 <= len(members) <= 56 and not archive.comment)
            names = set()
            sources = {}
            for entry in members:
                name = entry.filename
                require(name == entry.orig_filename and name.casefold() not in names)
                require(entry.compress_type == zipfile.ZIP_STORED and not (entry.flag_bits & 1))
                require(0 <= entry.file_size == entry.compress_size <= MAX_FILE)
                names.add(name.casefold())
                if name in EXTRAS or name == "rich_message.json":
                    require(entry.file_size <= MAX_MESSAGE)
                    continue
                m = MEDIA_NAME.fullmatch(name)
                require(m and m[1] not in sources)
                sources[m[1]] = name
            require(sum(e.file_size for e in members) <= MAX_FILE)
            raw = archive.read("rich_message.json")
            obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
            ids = parse_message(obj)
            require(set(ids) == set(sources))
            files = {}
            for ident, name in sources.items():
                ext = name.rsplit(".", 1)[-1]
                require(ids[ident] == {"mp4": "video", "gif": "animation"}.get(ext, "photo"))
                payload = archive.read(name)
                if ext == "gif":
                    check_gif(payload)
                else:
                    require(signature(payload, ext), "Тип файла не совпадает с содержимым.")
                files[ident] = (name, MIME[ext], payload)
            return obj, files
    except (zipfile.BadZipFile, zipfile.LargeZipFile, KeyError, RuntimeError, ValueError,
            RecursionError, OSError, EOFError, OverflowError) as exc:
        raise Problem("Не удалось прочитать архив. Скачайте ZIP из редактора заново.") from exc


def multipart(params, files):
    boundary = "PostStudio" + secrets.token_hex(18)
    mark = ("--" + boundary).encode("ascii")
    parts = []
    for name, value in params.items():
        text = value if isinstance(value, str) else compact(value)
        parts.extend([mark, ('Content-Disposition: form-data; name="' + name + '"').encode(),
                      b"", text.encode("utf-8")])
    for name, (filename, mime, data) in files.items():
        require(IDENTIFIER.fullmatch(name) and MEDIA_NAME.fullmatch(filename) and name not in params)
        header = 'Content-Disposition: form-data; name="' + name + '"; filename="' + filename + '"'
        parts.extend([mark, header.encode("ascii"), ("Content-Type: " + mime).encode(), b"", data])
    parts.append(mark + b"--\r\n")
    return b"\r\n".join(parts), "multipart/form-data; boundary=" + boundary


class Telegram:
    def __init__(self, token):
        require(re.fullmatch(r"\d{4,20}:[A-Za-z0-9_-]{24,128}", token), "Проверьте формат токена BotFather.")
        self._token = token
        self.ctx = ssl.create_default_context()

    def _request(self, route, body, content_type, timeout, max_size):
        connection = http.client.HTTPSConnection("api.telegram.org", timeout=timeout, context=self.ctx)
        try:
            connection.request("POST" if body is not None else "GET", route, body=body,
                               headers={"Content-Type": content_type} if content_type else {})
            response = connection.getresponse()
            data = response.read(max_size + 1)
            if len(data) > max_size:
                raise APIError()
            return response.status, data
        except (OSError, http.client.HTTPException, UnicodeError):
            raise APIError() from None
        finally:
            connection.close()

    def call(self, method, files=None, **params):
        if files:
            body, content_type = multipart(params, files)
        else:
            body = compact(params).encode("utf-8")
            content_type = "application/json"
        status, data = self._request("/bot" + self._token + "/" + method, body, content_type,
                                     90 if method == "sendRichMessage" else 40, 6 * MAX_MESSAGE)
        try:
            answer = json.loads(data)
            if status == 200 and answer.get("ok") is True and "result" in answer:
                return answer["result"]
            raise APIError(int(answer.get("error_code", status)), int(answer.get("parameters", {}).get("retry_after", 0)))
        except (AttributeError, TypeError, ValueError):
            raise APIError(status if status >= 400 else 0) from None

    def fetch(self, doc):
        size = doc.get("file_size")
        require(integer(size) and 0 < size <= MAX_FILE, "Ограничение архива — 19 МиБ.")
        file = self.call("getFile", file_id=doc["file_id"])
        name = file.get("file_path", "")
        require(re.fullmatch(r"[A-Za-z0-9_./-]+", name) and ".." not in name and not name.startswith("/"))
        status, data = self._request("/file/bot" + self._token + "/" + name, None, None, 60, MAX_FILE)
        require(status == 200 and len(data) == size, "Не удалось загрузить ZIP целиком.")
        return data

def post_rights(api, channel, admin, bot):
    chat = api.call("getChat", chat_id=channel)
    require(chat.get("type") == "channel" and integer(chat.get("id")), "Выберите канал, а не группу.")
    cid = chat["id"]
    if integer(channel):
        require(cid == channel, "Канал не совпал с привязкой.")
    for who, label in ((bot, "Боту"), (admin, "Вашему аккаунту")):
        info = api.call("getChatMember", chat_id=cid, user_id=who)
        allowed = (info.get("status") == "creator" or
                   (info.get("status") == "administrator" and info.get("can_post_messages") is True))
        require(info.get("user", {}).get("id") == who and allowed,
                label + " нужно право «Публикация сообщений» в этом канале.")
    return chat


def private_user(msg):
    sender = msg.get("from") or {}
    chat = msg.get("chat") or {}
    uid = sender.get("id")
    if (integer(uid) and uid > 0 and sender.get("is_bot") is False and chat.get("type") == "private"
            and chat.get("id") == uid and not msg.get("sender_chat") and "via_bot" not in msg
            and "forward_origin" not in msg and "business_connection_id" not in msg):
        return uid
    return None


class Publisher:
    def __init__(self, api, bot, saved=None, on_bind=None, clock=time.time):
        self.api = api
        self.bid = bot["id"]
        self.name = bot["username"]
        self.clock = clock
        self.since = int(clock()) - 3
        self.on_bind = on_bind
        self.admin = None
        self.channel = None
        self.claim = None
        self.request_id = None
        self.pending = None
        self.last_update = -1
        self.pair = secrets.token_urlsafe(20)
        self.pair_until = clock() + EXPIRES
        if saved:
            require(saved.get("bot") == self.bid and integer(saved.get("channel")) and
                    integer(saved.get("admin")), "Привязка повреждена. Запустите с --reset.")
            self.admin, self.channel = saved["admin"], saved["channel"]
            self.pair = ""

    def say(self, uid, text, **kwargs):
        return self.api.call("sendMessage", chat_id=uid, text=text, **kwargs)

    def notice(self, uid, text, **kwargs):
        try:
            self.say(uid, text, **kwargs)
        except APIError:
            print("Telegram не доставил уведомление в личку.")

    def expire(self):
        if self.pending and self.pending["until"] <= self.clock():
            self.pending = None

    def connect(self, uid, msg):
        if not self.pair or self.clock() >= self.pair_until:
            return
        body = msg.get("text", "").strip()
        if secrets.compare_digest(body.encode("utf-8"), ("/start bind_" + self.pair).encode("utf-8")):
            if self.claim not in (None, uid):
                return
            self.claim = uid
            self.request_id = secrets.randbelow(2 ** 31 - 1) + 1
            request = {"request_id": self.request_id, "chat_is_channel": True, "bot_is_member": True}
            self.say(uid, "Добавьте меня администратором с правом публикации. Выберите канал кнопкой "
                          "ниже или пришлите @адрес канала. Для закрытого канала используйте кнопку.",
                     reply_markup={"keyboard": [[{"text": "Выбрать канал", "request_chat": request}]],
                                   "resize_keyboard": True, "one_time_keyboard": True})
            return
        if self.claim != uid:
            return
        shared = msg.get("chat_shared")
        if shared:
            if shared.get("request_id") != self.request_id or not integer(shared.get("chat_id")):
                return
            channel = shared["chat_id"]
        elif re.fullmatch(r"@[A-Za-z][A-Za-z0-9_]{3,31}", body):
            channel = body
        elif re.fullmatch(r"-100\d{5,15}", body):
            channel = int(body)
        else:
            self.notice(uid, "Укажите канал кнопкой «Выбрать канал» или пришлите его @адрес.")
            return
        try:
            chat = post_rights(self.api, channel, uid, self.bid)
        except APIError:
            self.notice(uid, "Не могу проверить канал. Проверьте адрес и роль бота, затем выберите канал ещё раз.")
            return
        self.channel, self.admin = chat["id"], uid
        self.pair = ""
        self.claim = None
        if self.on_bind:
            self.on_bind({"admin": uid, "channel": self.channel, "bot": self.bid}, chat)
        self.notice(uid, "Канал подключён — " + chat.get("title", "Telegram") +
                    ". Пришлите файл telegram-post.zip из редактора или /post и текст. "
                    "Пост выйдет только после вашего подтверждения.",
                    reply_markup={"remove_keyboard": True})

    def receive(self, update):
        self.expire()
        number = update.get("update_id")
        if not integer(number) or number <= self.last_update:
            return
        self.last_update = number
        if "callback_query" in update:
            self.confirm(update["callback_query"])
            return
        msg = update.get("message") or {}
        uid = private_user(msg)
        date = msg.get("date")
        if not uid or not integer(date) or not max(self.since, self.clock()-300) <= date <= self.clock()+30:
            return
        if self.admin is not None and uid != self.admin:
            return
        try:
            if self.admin is None:
                self.connect(uid, msg)
                return
            text = msg.get("text", "").strip()
            if text in ("/start", "/post", "/start post", "/help"):
                self.notice(uid, "Пришлите ZIP из редактора как документ или /post и текст с новой строки. "
                                 "Проверьте превью. Кнопка публикации действует 10 минут. "
                                 "Новый пост заменяет предыдущее превью. /cancel отменяет его.")
                return
            if text == "/cancel":
                self.pending = None
                self.notice(uid, "Активного поста больше нет.")
                return
            doc = msg.get("document")
            if not (doc or re.match(r"^/post\s", text)):
                self.notice(uid, "Для подготовки поста отправьте /post и текст или ZIP из редактора.")
                return
            self.pending = None
            chat = post_rights(self.api, self.channel, uid, self.bid)
            if doc:
                require(BUNDLE.fullmatch(doc.get("file_name", "")), "Отправьте telegram-post.zip из кнопки «В Telegram».")
                payload, files = unpack(self.api.fetch(doc))
            else:
                payload, files = {"markdown": text[5:].strip()}, {}
                parse_message(payload)
            self.preview(uid, chat, payload, files)
        except Problem as exc:
            self.notice(uid, str(exc))
        except APIError as exc:
            self.notice(uid, "Не удалось подготовить превью. Проверьте права, разметку и файлы. "
                        "Публикации не было. Код Telegram " + (str(exc.code) if exc.code else "недоступен") + ".")

    def preview(self, uid, chat, payload, files):
        response = self.api.call("sendRichMessage", chat_id=uid, rich_message=payload,
                                 files=files, protect_content=True)
        require(response.get("chat", {}).get("id") == uid and response.get("message_id", 0) > 0,
                "Telegram не подтвердил превью.")
        nonce = secrets.token_urlsafe(16)
        controls = {"inline_keyboard": [[{"text": "Опубликовать", "callback_data": "pub:" + nonce},
                                         {"text": "Отмена", "callback_data": "drop:" + nonce}]]}
        destination = chat.get("title", "") + (" · @" + chat["username"] if chat.get("username") else "")
        sent = self.say(uid, "Публикация в «" + destination + "». Проверьте пост выше. "
                             "Подтверждение действует 10 минут.",
                        protect_content=True, reply_parameters={"message_id": response["message_id"]},
                        reply_markup=controls)
        require(sent.get("chat", {}).get("id") == uid and sent.get("message_id", 0) > 0)
        self.pending = {"nonce": nonce, "mid": sent["message_id"], "until": self.clock()+EXPIRES,
                        "payload": payload, "files": files, "channel": self.channel, "admin": uid}

    def confirm(self, callback):
        msg = callback.get("message") or {}
        if (not self.admin or callback.get("from", {}).get("id") != self.admin or
                callback.get("from", {}).get("is_bot") is not False or
                msg.get("chat", {}).get("type") != "private" or msg.get("chat", {}).get("id") != self.admin or
                msg.get("from", {}).get("id") != self.bid or not msg.get("date")):
            return
        request = self.pending
        data = callback.get("data", "")
        if not isinstance(data, str) or not data.startswith(("drop:", "pub:")):
            return
        valid = bool(request and request["mid"] == msg.get("message_id") and
                     request["channel"] == self.channel and request["admin"] == self.admin and
                     secrets.compare_digest(data.partition(":")[2].encode(), request["nonce"].encode()))
        if valid:
            self.pending = None  # Consume before any network I/O. Never retry an ambiguous publication.
        try:
            self.api.call("answerCallbackQuery", callback_query_id=callback["id"],
                          text="Принято" if valid else "Это превью уже неактивно")
        except APIError:
            pass
        if not valid:
            return
        try:
            self.api.call("editMessageReplyMarkup", chat_id=self.admin, message_id=request["mid"],
                          reply_markup={"inline_keyboard": []})
        except APIError:
            pass
        if data.startswith("drop:"):
            self.notice(self.admin, "Отменено. В канал ничего не отправлено.")
            return
        try:
            post_rights(self.api, self.channel, self.admin, self.bid)
        except (Problem, APIError):
            self.notice(self.admin, "Не удалось подтвердить право публикации. Пост не отправлен.")
            return
        if self.clock() >= request["until"]:
            self.notice(self.admin, "Время подтверждения истекло. Подготовьте пост снова.")
            return
        try:
            result = self.api.call("sendRichMessage", chat_id=self.channel,
                                   rich_message=request["payload"], files=request["files"])
            if result.get("chat", {}).get("id") != self.channel or not result.get("message_id", 0) > 0:
                raise APIError()
        except APIError as exc:
            self.notice(self.admin, "Результат неизвестен. Проверьте канал вручную. Автоповтора нет."
                        if exc.uncertain else "Telegram отклонил публикацию. Код " + str(exc.code) + ".")
            return
        self.notice(self.admin, "Опубликовано в канале «" + result["chat"].get("title", "Telegram") +
                    "». Номер сообщения " + str(result["message_id"]) + ".")

def save_binding(file, record):
    file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = file.with_suffix("." + secrets.token_hex(6) + ".tmp")
    try:
        with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as stream:
            stream.write(compact({k: record[k] for k in ("admin", "bot", "channel")}))
        os.replace(temp, file)
    finally:
        temp.unlink(missing_ok=True)


def read_binding(file):
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
        require(type(data) is dict and set(data) == {"admin", "bot", "channel"} and
                all(integer(n) for n in data.values()), "Повреждена привязка. Используйте --reset.")
        return data
    except (ValueError, OSError) as exc:
        raise Problem("Не удаётся прочитать привязку. Используйте --reset.") from exc


def editor_url(editor, bot, chat):
    return editor.resolve().as_uri() + "#" + urlencode({"bot": bot["username"], "channel": chat.get("title", "")})


def check_setup(api):
    bot = api.call("getMe")
    require(bot.get("is_bot") is True and integer(bot.get("id")) and
            re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{1,28}[Bb][Oo][Tt]", bot.get("username", "")),
            "Не удалось проверить имя бота.")
    webhook = api.call("getWebhookInfo")
    require(webhook.get("url") == "", "У бота есть вебхук. Создайте отдельного бота через @BotFather. "
            "Post Studio не меняет существующий вебхук.")
    return bot


def listen(session):
    delay = 1
    while True:
        session.expire()
        if not session.admin and session.clock() >= session.pair_until:
            raise Problem("Срок подключения истёк. Перезапустите программу и откройте новую ссылку.")
        params = {"allowed_updates": ["message", "callback_query"], "limit": 10, "timeout": 18}
        if session.last_update >= 0:
            params["offset"] = session.last_update + 1
        try:
            updates = session.api.call("getUpdates", **params)
            require(isinstance(updates, list), "Некорректный ответ Telegram.")
            delay = 1
        except APIError as exc:
            if exc.code in (401, 403, 404, 409):
                raise
            print("Нет связи с Telegram. Повторится только получение обновлений.")
            time.sleep(max(delay, exc.retry))
            delay = min(delay*2, 60)
            continue
        for update in updates:
            try:
                session.receive(update)
            except APIError:
                print("Ошибка ответа в Telegram. Повторной автоматической отправки нет.")
            except (ValueError, TypeError, AttributeError, KeyError, IndexError, Problem):
                print("Событие пропущено. При необходимости проверьте канал перед ручным повтором.")


def read_token():
    if not sys.stdin.isatty():
        raise Problem("Откройте файл запуска в обычном терминале с защищённым вводом.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass("Вставьте токен от @BotFather и нажмите Enter (ввод скрыт) → ").strip()
        except (getpass.GetPassWarning, EOFError, OSError):
            raise Problem("Не удалось включить скрытый ввод. Откройте обычный терминал.") from None


def main():
    parser = argparse.ArgumentParser(description="Post Studio · публикации в Telegram")
    parser.add_argument("--reset", action="store_true", help="Выбрать администратора и канал заново")
    parser.add_argument("--no-browser", action="store_true", help="Не открывать браузер автоматически")
    parser.add_argument("--check", action="store_true", help="Проверить комплект без сети")
    args = parser.parse_args()
    folder = Path(__file__).resolve().parent
    editor = folder / "Editor.html"
    require(editor.is_file() and (folder / "START.html").is_file(), "Распакуйте весь архив в одну папку.")
    if args.check:
        parse_message({"markdown": "# Проверка"})
        require("Post Studio" in editor.read_text(encoding="utf-8"), "Повреждён редактор.")
        print("Post Studio · файлы проверены. Сетевых запросов не было.")
        return

    print("\nPost Studio   /   Публикации в Telegram\n")
    print("Создайте нового бота через https://t.me/BotFather командой /newbot.")
    print("Добавьте его в канал администратором с правом «Публикация сообщений».")
    print("Используйте отдельного бота, которым не управляет другой сервис.")
    print("Токен остаётся в памяти программы до завершения работы.\n")
    token = read_token()
    api = Telegram(token)
    del token
    bot = check_setup(api)
    print("Подключён @" + bot["username"] + ".")
    binding = Path.home() / ".post-studio" / (str(bot["id"]) + ".json")
    saved = read_binding(binding) if binding.exists() and not args.reset else None

    def connected(record, chat):
        save_binding(binding, record)
        print("Права проверены. Можно готовить посты. Оставьте это окно открытым.")
        print("Для остановки нажмите Ctrl+C. Чтобы сменить канал, перезапустите с --reset.")
        if not args.no_browser:
            try:
                webbrowser.open(editor_url(editor, bot, chat))
            except (OSError, webbrowser.Error):
                print("Откройте Editor.html и укажите имя бота.")

    session = Publisher(api, bot, saved, connected)
    if saved:
        connected(saved, post_rights(api, saved["channel"], saved["admin"], bot["id"]))
    else:
        link = "https://t.me/" + bot["username"] + "?start=bind_" + session.pair
        print("\nТолько для вас, действует 10 минут. Не пересылайте ссылку.")
        print(link)
        print("Откройте её под своим аккаунтом, нажмите «Запустить» и выберите канал.")
        if not args.no_browser:
            try:
                webbrowser.open(link)
            except (OSError, webbrowser.Error):
                pass
    listen(session)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nБот остановлен.")
    except Problem as error:
        print("Остановка.", error)
        sys.exit(1)
    except APIError as error:
        print({401: "Проверьте токен в @BotFather.", 404: "Telegram не распознал токен.",
               409: "Кто-то уже получает обновления этого бота. Остановите второй процесс.",
               403: "Нет доступа. Проверьте права бота в канале.",
               400: "Telegram не подтвердил канал. Проверьте его и права бота.",
               429: "Telegram попросил подождать. Повторите подключение позднее."}.get(
               error.code, "Нет ответа от Telegram. Проверьте соединение и сертификаты Python."))
        sys.exit(1)
    except Exception:
        print("Запуск остановлен. Проверьте файлы комплекта и доступ к домашней папке.")
        sys.exit(1)
