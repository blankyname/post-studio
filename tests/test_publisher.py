"""Exercise the portable client and real editor archive without any HTTP requests."""
import importlib.util
import io
import json
import shutil
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("studio", BASE / "publisher.py")
bot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bot)
USER, OTHER, BOT, CHANNEL = 100, 200, 300, -400
ME = {"id": BOT, "is_bot": True, "username": "UnitTestBot"}
BINDING = {"admin": USER, "channel": CHANNEL, "bot": BOT}
GOOD = {"markdown": "# Привет\n\n**Тест**"}
FIXTURE = BASE / "tests" / "fixture.cjs"
GIF_HEADER = bytes.fromhex("47494638396101000100800000000000ffffff")
GIF_FRAME = bytes.fromhex("21f904000a0000002c0000000001000100000202440100")
GIF = GIF_HEADER + GIF_FRAME + GIF_FRAME[:-3] + bytes.fromhex("4c01003b")
VIDEO = '<video src="tg://video?id=loop"></video>'


def animation(markup=VIDEO, kind="animation"):
    return {"markdown": markup, "media": [{"id": "loop", "media": {"type": kind, "media": "attach://loop"}}]}


def bundle(obj=GOOD, others=None, compression=zipfile.ZIP_STORED):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=compression) as z:
        z.writestr("rich_message.json", json.dumps(obj) if not isinstance(obj, str) else obj)
        for k, v in (others or {}).items():
            z.writestr(k, v)
    return out.getvalue()


class FakeAPI:
    def __init__(self):
        self.calls = []
        self.roles = {BOT: ("administrator", True), USER: ("administrator", True)}
        self.live = []
        self.preview = []
        self.data = bundle()
        self.downloads = 0
        self.fail = None
        self.webhook = ""
        self.chat_type = "channel"

    def fetch(self, doc):
        self.downloads += 1
        return self.data

    def call(self, method, **params):
        self.calls.append((method, params))
        if method == "getMe":
            return ME
        if method == "getWebhookInfo":
            return {"url": self.webhook}
        if method == "getChat":
            return {"id": CHANNEL, "title": "Канал", "type": self.chat_type}
        if method == "getChatMember":
            uid = params["user_id"]
            role, allow = self.roles.get(uid, ("member", False))
            return {"user": {"id": uid}, "status": role, "can_post_messages": allow}
        if method in ("editMessageReplyMarkup", "answerCallbackQuery"):
            return True
        if method == "sendRichMessage":
            private = params["chat_id"] > 0
            (self.preview if private else self.live).append(params)
            if (private and self.fail == "preview") or (not private and self.fail == "publish"):
                raise bot.APIError()
        if method in ("sendMessage", "sendRichMessage"):
            return {"chat": {"id": params["chat_id"], "title": "Канал"}, "message_id": len(self.calls)}
        raise AssertionError("Unexpected API call " + method)


class TestPublishing(unittest.TestCase):
    def setUp(self):
        self.now, self.update = 10000, 0
        self.api = FakeAPI()
        self.p = bot.Publisher(self.api, ME, BINDING, clock=lambda: self.now)

    def send(self, text=None, uid=USER, **props):
        self.update += 1
        msg = {"date": self.now, "from": {"id": uid, "is_bot": False}, "chat": {"id": uid, "type": "private"}}
        if text:
            msg["text"] = text
        self.p.receive({"update_id": self.update, "message": {**msg, **props}})

    def upload(self, **props):
        self.send(document={"file_id": "doc", "file_name": "telegram-post (1).zip"}, **props)

    def click(self, record=None, uid=USER, action="pub", mid=None, bot_id=BOT):
        self.update += 1
        state = record or self.p.pending
        cb = {"id": "cb", "from": {"id": uid, "is_bot": False}, "data": action + ":" + state["nonce"],
              "message": {"from": {"id": bot_id}, "date": self.now, "chat": {"id": uid, "type": "private"},
                          "message_id": mid or state["mid"]}}
        self.p.receive({"update_id": self.update, "callback_query": cb})

    def test_text_post_requires_explicit_confirmation(self):
        self.send("/post\n# Привет\n\n**Тест**")
        self.assertEqual(self.api.live, [])
        self.assertEqual(self.api.preview[0]["rich_message"], GOOD)
        self.assertTrue(self.api.preview[0]["protect_content"])
        record = self.p.pending
        self.click()
        self.click(record)
        self.assertEqual(len(self.api.live), 1)
        self.assertEqual(self.api.live[0], {"chat_id": CHANNEL, "files": {}, "rich_message": GOOD})

    def test_only_channel_admin_with_post_rights_can_pair(self):
        saved = []
        self.p = bot.Publisher(self.api, ME, on_bind=lambda b, c: saved.append(b), clock=lambda: self.now)
        self.send("/start")
        self.send("/start bind_invalid")
        self.assertEqual(self.api.calls, [])
        self.send("/start bind_" + self.p.pair)
        self.send("@channelname", uid=OTHER)
        self.send(chat_shared={"request_id": -5, "chat_id": CHANNEL})
        self.assertFalse(saved)
        self.api.roles[USER] = ("administrator", False)
        self.send("@channelname")
        self.assertFalse(saved)
        self.api.roles[USER] = ("administrator", True)
        self.send(chat_shared={"request_id": self.p.request_id, "chat_id": CHANNEL})
        self.assertEqual(saved, [BINDING])
        self.assertFalse(self.p.pair)

    def test_pairing_expires(self):
        self.p = bot.Publisher(self.api, ME, clock=lambda: self.now)
        self.now += 601
        self.send("/start bind_" + self.p.pair)
        self.assertIsNone(self.p.claim)

    def test_invalid_webhook_no_override(self):
        self.api.webhook = "https://example.org/"
        with self.assertRaises(bot.Problem):
            bot.check_setup(self.api)
        self.assertEqual([n for n, _ in self.api.calls], ["getMe", "getWebhookInfo"])

    def test_other_user_stale_edited_and_forwarded_messages_ignored(self):
        self.upload(uid=OTHER)
        self.upload(date=self.now-30)
        self.upload(forward_origin={"type": "user"})
        self.upload(chat={"id": CHANNEL, "type": "channel"})
        self.p.receive({"update_id": 23, "edited_message": {"text": "/post A"}})
        self.send("/post B")
        self.assertFalse(self.api.calls)
        self.assertEqual(self.api.downloads, 0)

    def test_permissions_checked_before_download_and_publication(self):
        self.api.roles[BOT] = ("administrator", False)
        self.upload()
        self.assertFalse(self.api.downloads)
        self.api.roles[BOT] = ("administrator", True)
        self.api.roles[USER] = ("creator", False)
        self.upload()
        self.assertTrue(self.p.pending)
        self.api.roles[USER] = ("member", True)
        self.click()
        self.assertFalse(self.p.pending or self.api.live)

    def test_supergroup_rejected(self):
        self.api.chat_type = "supergroup"
        self.upload()
        self.assertEqual(self.api.downloads, 0)

    def test_duplicate_wrong_account_wrong_preview_and_cancellation(self):
        self.upload()
        old = self.p.pending
        self.send("/post новое")
        self.click(old)
        self.click(uid=OTHER)
        self.click(mid=12345)
        self.click(bot_id=999)
        self.assertFalse(self.api.live)
        record = self.p.pending
        self.click(action="drop")
        self.click(record)
        self.assertFalse(self.api.live)

    def test_expiry_and_restart(self):
        self.send("/post старое")
        stale = self.p.pending
        self.now += bot.EXPIRES
        self.click(stale)
        self.send("/post другое")
        previous = self.p.pending
        self.p = bot.Publisher(self.api, ME, BINDING, clock=lambda: self.now)
        self.click(previous)
        self.assertFalse(self.api.live)

    def test_preview_error_does_not_enable_confirm(self):
        self.api.fail = "preview"
        self.upload()
        self.assertIsNone(self.p.pending)
        self.assertFalse(self.api.live)

    def test_no_retry_when_publication_uncertain(self):
        self.api.fail = "publish"
        self.upload()
        record = self.p.pending
        self.click()
        self.click(record)
        self.assertIn("Результат неизвестен", " ".join(c.get("text", "") for _, c in self.api.calls))
        self.assertEqual(len(self.api.live), 1)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for the editor integration test")
    def test_real_editor_archive_preview_and_send(self):
        self.api.data = subprocess.check_output(["node", str(FIXTURE)], cwd=BASE)
        self.upload()
        self.assertTrue(self.p.pending)
        first = self.api.preview[0]
        self.assertEqual(set(first["files"]), {"slide1", "slide2", "slide3", "slide4"})
        self.assertIn("<tg-slideshow>", first["rich_message"]["markdown"])
        self.assertIn('type="copy_text"', first["rich_message"]["markdown"])
        self.click()
        published = self.api.live[0]
        self.assertEqual(published["rich_message"], first["rich_message"])
        self.assertEqual(published["files"], first["files"])
        self.assertNotIn("reply_markup", published)
        params = dict(published)
        files = params.pop("files")
        body, mime = bot.multipart(params, files)
        self.assertIn("multipart/form-data", mime)
        self.assertIn(b'name="rich_message"', body)
        self.assertIn(b'name="slide1"; filename="slide1.png"', body)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for the editor integration test")
    def test_gif_and_paragraphs_from_editor_to_confirmation(self):
        self.api.data = subprocess.check_output(["node", str(FIXTURE), "--gif"], cwd=BASE)
        self.upload()
        self.assertFalse(self.api.live)
        first = self.api.preview[0]
        self.assertEqual(first["files"]["loop"], ("loop.gif", "image/gif", GIF))
        payload = first["rich_message"]
        self.assertIn("First<br><br>Second<br>Line<br><br>Third\n\n<figure>" + VIDEO, payload["markdown"])
        self.assertIn("<figcaption>Two frames</figcaption></figure>\n\n<tg-slideshow>", payload["markdown"])
        self.assertIn(animation()["media"][0], payload["media"])
        self.assertEqual(len(first["files"]), 5)
        self.click()
        sent, = self.api.live
        self.assertEqual(sent["files"], first["files"])
        self.assertEqual(sent["rich_message"], payload)
        body, _ = bot.multipart({"rich_message": payload}, sent["files"])
        self.assertIn(b'name="loop"; filename="loop.gif"\r\nContent-Type: image/gif\r\n\r\n' + GIF, body)

    def test_gif_only_in_standalone_media(self):
        for tag in ("tg-slideshow", "tg-collage", "blockquote", "figcaption"):
            for markup in (VIDEO, VIDEO.replace("tg://video?id=loop", "https://example.org/a.GIF?v=1")):
                wrapped = "<" + tag + ">" + markup + "</" + tag + ">"
                obj = animation(wrapped) if markup == VIDEO else {"markdown": wrapped}
                with self.assertRaises(bot.Problem):
                    bot.parse_message(obj)
        image = '<img src="https://example.org/p.png"/>'
        for pair in (image + VIDEO, VIDEO + image):
            with self.assertRaises(bot.Problem):
                bot.parse_message(animation("<figure>" + pair + "</figure>"))
        bot.parse_message(animation(VIDEO + "\n\n" + VIDEO))
        bot.parse_message({"markdown": '<video src="https://example.org/a.gif"></video>'})

    def test_gif_rejects_mislabeled_media_and_does_not_preview(self):
        for obj, name, data in [
                (animation(), "loop.png", GIF),
                (animation(), "loop.gif", b"\x89PNG\r\n\x1a\n"),
                (animation(kind="video"), "loop.gif", GIF),
                (animation('<img src="tg://photo?id=loop"/>'), "loop.gif", GIF),
                (animation(VIDEO.replace("tg://video", "tg://photo")), "loop.gif", GIF)]:
            self.api.data = bundle(obj, {name: data})
            self.upload()
            self.assertIsNone(self.p.pending)
        self.assertFalse(self.api.live or self.api.preview)

    def test_gif_checks_frames_palette_lzw_and_trailer(self):
        bot.check_gif(GIF)
        frame = GIF_FRAME[8:]
        bot.check_gif(b"GIF87a" + GIF_HEADER[6:] + frame + b";")
        bot.check_gif(GIF_HEADER + GIF_FRAME*4096 + b";")
        for invalid in [GIF_HEADER + GIF_FRAME*4097 + b";", GIF + b"x", GIF_HEADER + b";",
                        GIF_HEADER + GIF_FRAME[:-3] + b"\x54\x01\x00;",
                        GIF_HEADER + GIF_FRAME[:-3] + b"\x04\x00\x00;",
                        GIF_HEADER + GIF_FRAME[:-3] + b"\x00\x01\x00;",
                        GIF_HEADER + frame[:1] + b"\x01" + frame[2:] + b";",
                        GIF_HEADER + b"\x21\xfe\xffabc", GIF_HEADER + GIF_FRAME[:8] + b";"]:
            with self.assertRaises(bot.Problem):
                bot.check_gif(invalid)
        for end in range(len(GIF)):
            with self.assertRaises(bot.Problem):
                bot.check_gif(GIF[:end])

    def test_gif_keeps_the_existing_mp4_path(self):
        data = b"\x00\x00\x00\x18ftypisom"
        msg = animation(kind="video")
        self.assertEqual(bot.unpack(bundle(msg, {"loop.mp4": data})),
                         (msg, {"loop": ("loop.mp4", "video/mp4", data)}))

    def test_denies_callback_markup_in_editor_and_raw_messages(self):
        for button in ('<tg-button type="callback_data" data="pub:fake">go</tg-button>',
                       '<tg-button type="url" url="javascript:x">x</tg-button>',
                       '<tg-button type="url" url="https://t.me" data="pub:f">x</tg-button>'):
            self.send("/post " + button)
            self.assertIsNone(self.p.pending)
            self.api.data = bundle({"markdown": button})
            self.upload()
            self.assertIsNone(self.p.pending)

    def test_invalid_archives(self):
        for raw in [b"invalid", bundle(GOOD, {"../x.txt": b"wrong"}), bundle({"markdown": "X", "chat_id": 314159}),
                    bundle('{"markdown":"one","markdown":"two"}'), bundle(GOOD, compression=zipfile.ZIP_DEFLATED),
                    bundle(GOOD, {"unused.png": b"PNG"}), bundle({"markdown": '<img src="tg://photo?id=p"/>'}),
                    bundle({"markdown": "X", "media": [{"id":"x","media":{"type":"photo","media":"https://example.org/x"}}]}),
                    bundle({"markdown": "<img src=\"file:///tmp/f\"/>"})]:
            with self.assertRaises(bot.Problem):
                bot.unpack(raw)

    def test_config_has_no_token_or_messages(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "test.json"
            bot.save_binding(p, {**BINDING, "token": "never", "old": ["sensitive"]})
            self.assertEqual(bot.read_binding(p), BINDING)

    def test_error_and_editor_link_do_not_leak_secret(self):
        marker = "0"*7 + ":" + "a"*30
        api = bot.Telegram(marker)
        with patch.object(api, "_request", return_value=(403, b'{"ok":false,"error_code":403}')):
            with self.assertRaises(bot.APIError) as err:
                api.call("getMe")
        self.assertNotIn(marker, str(err.exception))
        url = bot.editor_url(BASE / "Editor.html", {**ME, "token": marker}, {"title":"x & y"})
        self.assertNotIn(marker, url)
        self.assertTrue(url.endswith("#bot=UnitTestBot&channel=x+%26+y"))

    def test_token_requires_hidden_interactive_input(self):
        with patch.object(bot.sys.stdin, "isatty", return_value=False), patch.object(bot.getpass, "getpass") as prompt:
            with self.assertRaises(bot.Problem):
                bot.read_token()
            prompt.assert_not_called()
        with patch.object(bot.sys.stdin, "isatty", return_value=True):
            with patch.object(bot.getpass, "getpass", side_effect=bot.getpass.GetPassWarning):
                with self.assertRaises(bot.Problem):
                    bot.read_token()

    def test_telegram_host_only_and_no_redirect(self):
        marker = "0"*7 + ":" + "x"*30
        api = bot.Telegram(marker)
        with patch.object(bot.http.client, "HTTPSConnection") as connect:
            response = connect.return_value.getresponse.return_value
            response.status = 302
            response.read.return_value = b""
            with self.assertRaises(bot.APIError):
                api.call("getMe")
            connect.assert_called_once_with("api.telegram.org", timeout=40, context=api.ctx)
            self.assertTrue(api.ctx.check_hostname)
            self.assertEqual(api.ctx.verify_mode, bot.ssl.CERT_REQUIRED)
            connect.return_value.request.assert_called_once()
            connect.return_value.close.assert_called_once()

    def test_transport_error_does_not_print_route(self):
        marker = "0"*7 + ":" + "y"*30
        api = bot.Telegram(marker)
        with patch.object(bot.http.client, "HTTPSConnection") as connect:
            connect.return_value.request.side_effect = OSError("test /bot" + marker + "/getMe")
            with self.assertRaises(bot.APIError) as err:
                api.call("getMe")
            self.assertNotIn(marker, str(err.exception))
            self.assertTrue(err.exception.__suppress_context__)


if __name__ == "__main__":
    unittest.main(verbosity=2)
