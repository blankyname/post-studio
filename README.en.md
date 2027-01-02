<p align="right"><a href="README.md">Русский</a> &nbsp;·&nbsp; <strong>English</strong></p>

<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/en/cover-dark.png">
    <img src="docs/images/en/cover-light.png" width="100%" alt="Post Studio — Post editor for Telegram">
  </picture>
</h1>

<p align="center">
  <strong><a href="https://github.com/blankyname/post-studio/releases/latest/download/post-studio.zip">Download&nbsp;ZIP</a></strong>
  &nbsp;·&nbsp; <a href="#quick-start">Quick&nbsp;start</a>
  &nbsp;·&nbsp; <a href="#publish-with-your-own-bot">Bot&nbsp;setup</a>
</p>

Write a post in your browser and preview it as you go. Copy the formatted text into Telegram, or use your own bot to publish a post with a carousel and buttons. You approve the post in a private chat before it goes live.

[![Post Studio editor with text, three illustrations, and two buttons on the left. The preview on the right shows the first slide of Architecture in Detail.](docs/images/en/editor.png)](docs/images/en/editor.png)

## Quick start

The editor and bot currently use Russian. This guide includes the Russian labels so you can find each control.

1. [Download the ZIP for Windows, macOS, or Linux](https://github.com/blankyname/post-studio/releases/latest/download/post-studio.zip), extract it, and open **`Editor.html`** in your browser. You can start editing without Python or a bot.
2. Choose **New post** (Новый пост) or **Drafts → Example** (Черновики → Пример). Select text to format it. Use the controls below the text to add photos, GIFs, videos, a carousel, or buttons.
3. In the preview, choose **With bot** (С ботом) to browse the slides and try the buttons. Switch to **Paste** (Вставка) to see which formatting survives a copy and paste.

For a text post, click **Copy text** (Скопировать текст) and paste it into Telegram. In this mode, buttons become links or plain text. Attach any photos or videos separately.

### GIFs and paragraphs

Choose **Media → From device** (Медиа → С устройства), select a GIF and add an optional caption. Click **Insert block** (Вставить блок) to see the animation in the preview. Give each GIF its own block. Carousels and collages support photos and videos. Each GIF can have up to 4,096 frames. The entire post ZIP must fit within 19 MiB.

In body text, **Enter** starts a new paragraph with a blank line. **Shift+Enter** starts a new line in the same paragraph. When pasting text, leave a blank line between paragraphs. In lists, tables, quotes and code, Enter still inserts a single line break.

Upgrading from 1.0? Export your drafts as JSON, update the editor and bot together, then restart the bot. For existing drafts, use **To Telegram** (В Telegram) to generate a fresh post ZIP.

## Light and dark previews

The screenshots show slides two and three of *Architecture in Detail*. Click the moon or sun icon to switch themes. Use the arrows on the illustration to move between slides.

<p align="center">
  <a href="docs/images/en/preview-light.png"><img src="docs/images/en/preview-light.png" width="372" alt="Light preview of the second slide, a staircase against a turquoise sky."></a>
  &nbsp;
  <a href="docs/images/en/preview-dark.png"><img src="docs/images/en/preview-dark.png" width="372" alt="Dark preview of the third slide, a view of the sea through a window."></a>
</p>

<details>
<summary><strong>How to make the “Copy palette” button</strong></summary>

Click **Buttons** (Кнопки) and choose **Copy text** (Скопировать текст) as the action. Enter a label for readers and the text to copy to their clipboard. You can use this for a color palette, a discount code, or a command.

```text
#FF582D #FFF1D2 #3F8686 #176267 #182829
```

<p align="center">
  <a href="docs/images/en/copy-button.png"><img src="docs/images/en/copy-button.png" width="424" alt="Button settings with Copy palette as the label and five hex colors in the text field."></a>
</p>

Click **Save** (Сохранить), then test the button in the **With bot** (С ботом) preview.

</details>

## Publish with your own bot

The bot runs on your computer. Each instance serves one channel and one administrator. Keep the terminal window open while you use the bot. You don’t need a separate server.

### 1. Connect your channel

- Open **`START.html`** in the extracted folder. Install [Python 3.9 or later](https://www.python.org/downloads/). The bot uses only the Python standard library.
- Send `/newbot` to [@BotFather](https://t.me/BotFather) to create a dedicated bot. Add it to your channel as an administrator with permission to post messages. Your account also needs permission to post.
- Launch the bot from the extracted folder.

| System | Launch |
| --- | --- |
| Windows | Open `Start.cmd` |
| macOS | Open `Start.command` or run `sh Start.command` in Terminal |
| Linux | Run `sh Start.command` in a terminal |

**Enter the bot token only in your local terminal.** The terminal hides what you type. Open the one-time link with your own Telegram account within 10 minutes. Tap **Start**, then **Choose channel** (Выбрать канал). Keep both the token and the link to yourself.

In the editor, check the bot username and channel, then click **Save** (Сохранить). If your browser doesn’t open automatically, open `Editor.html` and click **To Telegram** (В Telegram).

### 2. Review the post in a private chat

1. Click **To Telegram** (В Telegram). For a short text post, send your bot `/post` followed by the markup. For a post with attachments, download **`telegram-post.zip`** and send it to the bot as a document. Leave the archive zipped. The size limit is 19 MiB, including attachments.
2. Open the preview in your private chat with the bot. Check the channel name, text, slides, and buttons. To try the workflow without publishing, choose **Cancel** (Отмена).
3. When you’re ready, click **Publish** (Опубликовать). The confirmation works once and expires after 10 minutes. Sending a new post, using `/cancel`, or restarting the bot cancels the previous confirmation.

If Telegram doesn’t confirm delivery, check the channel before trying again. The bot won’t automatically resend the post.

## Help

<details>
<summary><strong>Where does Post Studio store drafts and credentials?</strong></summary>

- Drafts stay in your browser. Before clearing browser data or switching devices, download the draft as a JSON file with its attachments. To restore it, choose **Drafts → Open file** (Черновики → Открыть файл).
- Enter the token each time you launch the bot. The bot keeps it in memory and uses it for HTTPS requests to `api.telegram.org`. The editor never receives the token.
- The `.post-studio` folder in your home directory stores only the numeric IDs of the bot, channel, and administrator.
- When you load media from a URL, your browser contacts the site hosting that file. Documents and previews you send remain in Telegram. Check the files and their metadata before sending them.

</details>

<details>
<summary><strong>How do I switch channels or reconnect?</strong></summary>

Stop the bot with `Ctrl+C` and restart it with `--reset`. Run `Start.cmd --reset` on Windows or `sh Start.command --reset` on macOS and Linux. Follow the steps to connect your channel again.

The bot checks permissions during setup, before downloading an archive, and before publishing. Run only one instance per token. If a webhook is already configured, the bot stops at startup. Create a dedicated bot with [@BotFather](https://t.me/BotFather).

</details>

<details>
<summary><strong>How do I check the installation and run tests without Telegram?</strong></summary>

Open a terminal in the extracted folder and run the package check.

```sh
python3 -I -B publisher.py --check
```

To run the full test suite, download the [source code](https://github.com/blankyname/post-studio/archive/refs/heads/main.zip). You’ll need Node.js 20 or later. The tests use sample data and simulate Telegram responses. One test uses the code in `Editor.html` to build a ZIP with four images and checks how the bot handles it.

```sh
node --test tests/editor.test.cjs
python3 -I -B tests/test_publisher.py
```

On Windows, you can use `py -3` in place of `python3`. The licenses for the Onest and IBM Plex Mono fonts and the Lucide icons are at the end of the `Editor.html` source file.

</details>

[All Post Studio releases](https://github.com/blankyname/post-studio/releases)
