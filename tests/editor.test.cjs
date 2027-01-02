'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { engineSource, engine, files } = require('./load-editor.cjs');
const { runInNewContext } = require('node:vm');
const { compile, edit, inlineHTML, textHTML, validURL } = engine;

const txt = text => ({ type: 'text', id: 'body', text });
const post = text => compile([txt(text)]);
const media = (url, kind = 'photo') => ({ url, kind });
const button = (label, value, kind = 'url', style = '') => ({ label, value, kind, style });
const buttons = (...items) => ({ type: 'buttons', id: 'cta', align: 'right', items });
const again = (result, action) => edit(result.text, result.start, result.end, action);
const selection = r => r.text.slice(r.start, r.end);

test('classic script works without CommonJS or a DOM', () => {
  const context = { window: {}, URL };
  runInNewContext(engineSource, context);
  assert.equal(context.window.PostEngine.textHTML('# Заголовок'), '<h1>Заголовок</h1>');
  assert.equal(context.window.PostEngine.compile([txt('Текст')]).html, '<p>Текст</p>');
});

test('inline formatting, Unicode, escapes and rich client fallbacks', () => {
  const markdown = '**раз *два*** ~~три~~ ||четыре|| ==пять== `код` <u>шесть</u> 🚀';
  const result = post(markdown);
  assert.deepEqual(result.issues, []);
  assert.equal(result.markdown, markdown);
  assert.equal(result.html, '<p><b>раз <i>два</i></b> <s>три</s> <tg-spoiler>четыре</tg-spoiler> <mark>пять</mark> <code>код</code> <u>шесть</u> 🚀</p>');
  assert.equal(result.plain, 'раз два три четыре пять код шесть 🚀');
  assert.equal(result.chars, Array.from(result.plain).length);
  assert.doesNotMatch(result.clipboard, /tg-|<button/);
  assert.match(inlineHTML(markdown), /<button [^>]*class="spoiler"[^>]*>четыре<\/button>/);
  assert.equal(inlineHTML('Цена \\* 3, a_b_c, `**x**`'), 'Цена * 3, a_b_c, <code>**x**</code>');
  assert.equal(inlineHTML('__bold__ _italic_'), '<b>bold</b> <i>italic</i>');
  assert.equal(inlineHTML('**не закрыт'), '**не закрыт');
});

test('URL policy and links with parentheses, HTML-sensitive characters and nested formatting', () => {
  for (const value of ['https://пример.рф/путь', 'HTTP://host:8000/x', 'https://t.me/a?q=1&b=2', 'https://[::1]/']) {
    assert.ok(validURL(value), value);
  }
  for (const value of ['', 'data:text/html,a', 'javascript:alert(1)', '//host', 'file:///etc', 'tg://x', 'asset:abc',
    'https:/host', 'https://', 'https://?x', 'https://a b', 'https://a" onclick="x', 'https://a\nb',
    'https://example.org:70000/', 'https://user@example.invalid', 'https://\\evil.org', null, {}]) {
    assert.equal(validURL(value), false, String(value));
  }
  const url = 'https://example.org/a(b)?x=1&test=2';
  const result = post('[**Страница**](' + url + ')');
  assert.equal(result.html, '<p><a href="https://example.org/a(b)?x=1&amp;test=2"><b>Страница</b></a></p>');
  assert.equal(result.plain, 'Страница (' + url + ')');
  assert.equal(result.chars, 8);
  assert.ok(result.clientMarkdown.includes('**Страница**'));
  assert.ok(validURL("https://test.org/a'b"));
  assert.ok(post("[x](https://test.org/a'b)").html.includes('a&#39;b'));
});

test('source HTML, fake Telegram tags, bad schemes and attributes stay inert', () => {
  const source = '<script>evil()</script> <img src=x onerror=boom> <u onclick="x">not safe</u> ' +
    '<tg-button type="url" url="https://evil.org">X</tg-button> [плохо](javascript:alert(1)) ' +
    '![x](data:image/svg+xml,abc) [x](https://a" onload=x)';
  const result = post(source);
  for (const value of [result.html, result.markdown, result.clipboard, inlineHTML(source), textHTML(source)]) {
    assert.doesNotMatch(value, /<(?:script|img|tg-button|u\s|a\s)/);
    assert.doesNotMatch(value, /\]\((?:javascript|data):/i);
    assert.match(value, /&lt;script&gt;/);
  }
  assert.equal(result.issues[0].id, 'body');
  assert.match(result.plain, /плохо/);
});

test('blocks, line breaks, quotes, ordered and unordered lists, divider and fenced code', () => {
  const source = '# Раз\r\n## Два\n### Три\n\nПривет\nМир\n> Да\n> Нет\n\n- Один\n* Два\n3. Три\n4. Четыре\n---\n```js\nx < y && alert("**")\n```';
  const result = post(source);
  assert.deepEqual(result.issues, []);
  assert.match(result.html, /<h1>Раз<\/h1>\n<h2>Два<\/h2>\n<h3>Три<\/h3>/);
  assert.match(result.html, /<p>Привет<br>Мир<\/p>/);
  assert.match(result.html, /<blockquote><p>Да<br>Нет<\/p><\/blockquote>/);
  assert.match(result.html, /<ul><li>Один<\/li><li>Два<\/li><\/ul>/);
  assert.match(result.html, /<ol start="3"><li>Три<\/li><li>Четыре<\/li><\/ol>/);
  assert.match(result.html, /<hr\/>/);
  assert.match(result.html, /<pre><code class="language-js">x &lt; y &amp;&amp; alert\(&quot;\*\*&quot;\)<\/code><\/pre>/);
  assert.match(result.plain, /3\. Три\n4\. Четыре/);
  assert.match(result.clientMarkdown, /```js\nx < y && alert\("\*\*"\)\n```/);
  assert.equal(post('```\n**это код**\n```').markdown, '```\n**это код**\n```');
  assert.equal(post('```\n</pre><script>').issues[0].id, 'body');
  assert.doesNotMatch(post('```\n</pre><script>').html, /<script>/);
});

test('prose gaps survive Telegram rendering, clipboard, and native Markdown export', () => {
  const result = compile([txt('**Раз**\r\n\r\nДва\nстрока'), txt('Три\u2029Четыре\u2028строка')]);
  assert.deepEqual(result.issues, []);
  assert.equal(result.markdown, '**Раз**<br><br>Два<br>строка<br><br>Три<br><br>Четыре<br>строка');
  assert.equal(result.plain, 'Раз\n\nДва\nстрока\n\nТри\n\nЧетыре\nстрока');
  assert.equal(result.clientMarkdown, result.plain.replace('Раз', '**Раз**'));
  assert.equal(result.chars, Array.from(result.plain).length);
  assert.equal(result.blockCount, 4);
  assert.equal(textHTML('Раз\n\nДва\nстрока'), '<p>Раз</p>\n<p>Два<br>строка</p>');
  assert.equal(result.clipboard, '<p><b>Раз</b><br><br>Два<br>строка<br><br>Три<br><br>Четыре<br>строка</p>');
  assert.equal(result.html, result.clipboard);
  assert.match(post('я'.repeat(32766) + '\n\nя').issues[0].message, /32 768/);
});

test('gaps only join neighboring prose and never swallow structured Telegram blocks', () => {
  const source = '# Заголовок\n\nА\n\nБ\n\n- Раз\n- Два\n\n> Цитата\n\n```\nкод\n\nтут\n```\n\nВ';
  const photo = {type:'photo', items:[media('asset:pic')], caption:''};
  const result = compile([txt(source), photo, txt('Г\n \n\nД'), txt('## Конец')]);
  assert.deepEqual(result.issues, []);
  assert.equal(result.markdown, source.replace('А\n\nБ','А<br><br>Б') +
    '\n\n<img src="tg://photo?id=pic"/>\n\nГ<br><br>Д\n\n## Конец');
  assert.equal(post('А\n\n<br>\n\nБ').markdown, 'А<br><br>&lt;br&gt;<br><br>Б');
  assert.ok(!result.html.includes('</p><br>'));
});

test('only Enter in ordinary prose adds a paragraph', () => {
  const atEnd = line => engine.wantsParagraph(line, line.length);
  assert.equal(atEnd('Один'), true);
  assert.equal(atEnd('||Спойлер||'), true);
  for (const line of ['- Пункт', '> Цитата', '1. Пункт', '| a | b |', '```js\nline', '# Title', ''])
    assert.equal(atEnd(line), false);
  assert.equal(engine.wantsParagraph('A\nB', 1), false);
});

test('standalone GIFs use a video reference and an animation attachment', () => {
  const item = media('asset:loop', 'animation');
  const blocks = [{ type:'photo', items:[item], caption:'Two frames' }];
  const result = compile(blocks);
  assert.deepEqual(result.issues, []);
  assert.equal(result.markdown, '<figure><video src="tg://video?id=loop"></video><figcaption>Two frames</figcaption></figure>');
  const link = media('https://example.org/a.GIF?version=1', 'animation');
  assert.equal(compile([{type:'photo', items:[link]}]).markdown, '<video src="https://example.org/a.GIF?version=1"></video>');
  for (const type of ['slideshow', 'collage']) {
    for (const first of [item, link, media(link.url)]) {
      const bad = compile([{type, items:[first, media('asset:pic')]}]);
      assert.match(bad.issues[0].message, /GIF/);
    }
  }
});

test('GIF export removes only spurious LZW padding and preserves the original draft', () => {
  // Three pixels. The end code finishes exactly at the end of the second byte.
  const prefix = '47494638396103000100800000000000ffffff2c00000000030001000002';
  const data = tail => 'data:image/gif;base64,' + Buffer.from(prefix + tail + '003b', 'hex').toString('base64');
  const blocks = [{ type:'photo', items:[media('asset:anim','animation')], caption:'' }];
  const correct = data('024450');
  for (const tail of ['024450', '03445000', '0244500100']) {
    const original = Object.freeze({data:data(tail)});
    const [file] = files.packageFiles(blocks, () => original, true);
    assert.deepEqual(file, {id:'anim', type:'animation', name:'anim.gif', src:correct});
    assert.equal(original.data, data(tail));
    const result = files.richPayload(compile(blocks), [file]);
    assert.deepEqual(result.media, [{id:'anim', media:{type:'animation', media:'attach://anim'}}]);
  }
});

test('GFM tables render alignments and keep escaped pipes', () => {
  const source = '| Столбец | Значение |\n|:---|---:|\n| **Цена** | 3 \\| 4 |\n\nДалее';
  const result = post(source);
  assert.equal(result.blockCount, 4);
  assert.match(result.html, /<th align="left">Столбец<\/th>/);
  assert.match(result.html, /<td align="right">3 \| 4<\/td>/);
  assert.match(result.plain, /Цена\t3 \| 4/);
  assert.match(textHTML(source), /class="table-wrap"/);
  assert.equal(result.issues.length, 0);
  assert.match(result.markdown, /3 \\\| 4/);
  const columns = n => post(Array(n).fill('a').join('|') + '\n' + Array(n).fill('---').join('|'));
  assert.deepEqual(columns(20).issues, []);
  assert.match(columns(21).issues[0].message, /20/);
});

test('local and remote media retain kind and caption, manual fallback has no media URLs', () => {
  const blocks = [
    { type: 'photo', id: 'one', items: [media('asset:Image_1')], caption: '**Кадр**' },
    { type: 'slideshow', id: 'show', items: [media('https://example.org/x?a=b&c=d'), media('asset:clip-2', 'video')], caption: 'Старт' },
    { type: 'collage', id: 'album', items: [media('https://example.org/clip.mp4', 'video'), media('asset:B')], caption: 'Текст' }
  ];
  const result = compile(blocks);
  assert.deepEqual(result.issues, []);
  assert.equal(result.mediaCount, 5);
  assert.equal(result.blockCount, 7);
  assert.match(result.html, /<figure><img src="tg:\/\/photo\?id=Image_1"\/><figcaption><b>Кадр<\/b><\/figcaption><\/figure>/);
  assert.match(result.markdown, /<tg-slideshow><img src="https:\/\/example\.org\/x\?a=b&amp;c=d"\/><video src="tg:\/\/video\?id=clip-2"><\/video>/);
  assert.match(result.html, /<tg-collage>/);
  assert.equal(result.clientMarkdown, '**Кадр**\n\nСтарт\n\nТекст');
  assert.match(result.plain, /Кадр\n\nСтарт\nhttps:\/\/example\.org\/x\?a=b&c=d/);
  assert.doesNotMatch(result.plain + result.clipboard, /asset:|tg:\/\/|<img|<video/);
  assert.match(result.clipboard, /<a href="https:\/\/example\.org\/clip\.mp4"/);
  const onlyLocal = compile([{ type: 'photo', id: 'image', items: [media('asset:' + 'a'.repeat(64))], caption: '' }]);
  assert.deepEqual(onlyLocal.issues, []);
  assert.equal(onlyLocal.plain + onlyLocal.clipboard + onlyLocal.clientMarkdown, '');
});

test('media and button field errors have IDs and never turn into unsafe attributes', () => {
  const invalid = [
    { type: 'photo', id: 'asset', items: [media('asset:' + 'b'.repeat(65))], caption: 'Подпись' },
    { type: 'photo', id: 'path', items: [media('asset:../X')] },
    { type: 'collage', id: 'empty', items: [] },
    { type: 'slideshow', id: 'url', items: [media('javascript:boom')] },
    buttons(button('bad', 'data:text/html,test'), button('', 'https://t.me'), button('x', '', 'copy_text'))
  ];
  const result = compile(invalid);
  assert.deepEqual(new Set(result.issues.map(i => i.id)), new Set(['asset', 'path', 'empty', 'url', 'cta']));
  assert.doesNotMatch(result.html + result.markdown + result.clipboard, /data:|asset:|javascript:|tg:\/\//);
  assert.match(result.plain, /Подпись/);
});

test('button attributes, copy text and fallbacks', () => {
  const result = compile([buttons(
    button('Открыть & читать', 'https://t.me/example?ab=a&b=2', 'url', 'primary'),
    button('Скопировать', 'A<"Q">&B', 'copy_text', 'success')
  )]);
  assert.deepEqual(result.issues, []);
  assert.match(result.html, /<tg-button-row align="right">/);
  assert.match(result.html, /<tg-button type="url" style="primary" url="https:\/\/t.me\/example\?ab=a&amp;b=2">Открыть &amp; читать<\/tg-button>/);
  assert.match(result.html, /<tg-button type="copy_text" style="success" text="A&lt;&quot;Q&quot;&gt;&amp;B">Скопировать<\/tg-button>/);
  assert.equal(result.markdown, result.html);
  assert.match(result.plain, /Скопировать — A<"Q">&B/);
  assert.match(result.clipboard, /<a href=/);
  assert.match(result.clientMarkdown, /\[Открыть & читать\]\(https:\/\/t.me\/example\?ab=a&b=2\)/);
  assert.doesNotMatch(result.clipboard + result.clientMarkdown, /tg-button/);
  assert.match(compile([buttons(button('x', 'https://t.me', 'url', 'link'))]).issues[0].message, /link/);
  const count = n => compile([buttons(...Array(n).fill(button('x', 'https://t.me')))]);
  assert.equal(count(8).issues.length, 0);
  assert.match(count(9).issues[0].message, /8/);
  assert.equal(compile([buttons(button('x', '😀'.repeat(256), 'copy_text'))]).issues.length, 0);
  assert.match(compile([buttons(button('x', '😀'.repeat(257), 'copy_text'))]).issues[0].message, /256/);
});

test('details serialize nested blocks with independent fallback', () => {
  const details = { type: 'details', id: 'fold', title: '**Вопрос**', text: '## Ответ\n- Раз\n- Два', open: true };
  const result = compile([details]);
  assert.deepEqual(result.issues, []);
  assert.match(result.html, /^<details open><summary><b>Вопрос<\/b><\/summary><h2>Ответ<\/h2>\n<ul>/);
  assert.match(result.markdown, /^<details open><summary>\*\*Вопрос\*\*<\/summary>\n\n## Ответ/);
  assert.equal(result.clientMarkdown, '**Вопрос**\n\n## Ответ\n\n- Раз\n- Два');
  assert.doesNotMatch(result.clipboard, /details|summary/);
  assert.equal(compile([{ ...details, title: '', text: '' }]).issues.length, 2);
  assert.match(compile([{ ...details, open: false }]).html, /^<details>/);
});

test('document, depth and attachment limits include nested blocks and Unicode', () => {
  assert.equal(post('😀'.repeat(32768)).issues.length, 0);
  assert.match(post('Я'.repeat(32769)).issues[0].message, /32 768/);
  assert.equal(post(Array(500).fill('a').join('\n\n')).issues.length, 0);
  const nested = compile([{ type: 'details', id: 'nested', title: 'Заголовок', text: Array(500).fill('a').join('\n\n') }]);
  assert.equal(nested.blockCount, 501);
  assert.match(nested.issues[0].message, /500/);
  assert.match(post('>'.repeat(17) + 'Цитата').issues[0].message, /16/);
  assert.match(post('<u>'.repeat(18) + 'Слово' + '</u>'.repeat(18)).issues[0].message, /16/);
  const album = count => compile([{ type: 'collage', items: Array(count).fill(media('asset:x')), caption: '' }]);
  assert.deepEqual(album(50).issues, []);
  assert.match(album(51).issues[0].message, /50/);
  assert.equal(compile([]).issues.length, 1);
  assert.equal(post('  \n').issues.length, 1);
});

test('toolbar inline formats preserve UTF-16 selection, unwrap and insert Russian examples', () => {
  const source = '🙂 Привет! Финиш';
  for (const action of ['bold', 'italic', 'underline', 'strike', 'spoiler', 'mark', 'code']) {
    const result = edit(source, 3, 9, action);
    assert.equal(selection(result), 'Привет');
    assert.deepEqual(again(result, action), { text: source, start: 3, end: 9 });
    assert.match(selection(edit(source, 3, 3, action)), /[А-Яа-я]/);
  }
  assert.equal(edit('**жирно**', 0, 9, 'bold').text, 'жирно');
  const combo = again(edit('Текст', 0, 5, 'bold'), 'italic');
  assert.equal(inlineHTML(combo.text), '<b><i>Текст</i></b>');
  assert.equal(again(combo, 'italic').text, '**Текст**');
});

test('toolbar block formats are reversible and keep content', () => {
  const source = 'Один\nДва';
  for (const action of ['h1', 'h2', 'quote', 'ul', 'ol', 'pre']) {
    const result = edit(source, 0, source.length, action);
    assert.equal(again(result, action).text, source);
    assert.match(selection(edit('', 0, 0, action)), /[А-Яа-я]/);
  }
  assert.equal(edit(source, 0, source.length, 'ol').text, '1. Один\n2. Два');
  assert.equal(edit('## Тест', 3, 7, 'h1').text, '# Тест');
  const table = edit('Деталь', 0, 6, 'table');
  assert.match(textHTML(table.text), /<table>/);
  assert.equal(again(table, 'table').text, 'Деталь');
  assert.match(selection(edit('', 0, 0, 'table')), /[А-Яа-я]/);
  const divider = edit('', 0, 0, 'divider');
  assert.equal(again(divider, 'divider').text, '');
  assert.match(edit(source, 0, source.length, 'divider').text, /^Один\nДва\n\n---$/);
  assert.equal(again(edit('Код\n```', 0, 7, 'pre'), 'pre').text, 'Код\n```');
});

test('client copy keeps punctuation and standard links without Telegram wrappers', () => {
  const source = 'Да! Ссылка https://t.me/example_channel?q=1&ref=20.\nЦена 500$';
  assert.equal(post(source).clientMarkdown, source);
  assert.equal(post('> Первая\n> Вторая').clientMarkdown, '> Первая\n> Вторая');
  const result = post('<tg-button>Чужая кнопка</tg-button> <u>Пример</u>');
  assert.doesNotMatch(result.clientMarkdown, /<\/?(?:tg-|u>)/);
  assert.equal(post('[Х](https://t.me/x\\(v2\\))').plain, 'Х (https://t.me/x(v2))');
});

test('empty text elements are reported in the authoring block', () => {
  for (const source of ['# ', '> ', '- ', '1. ', '```js\n```', '[метка]()', '[](https://t.me)']) {
    assert.equal(post(source).issues[0]?.id, 'body', source);
  }
});

test('spoiler inside a table stays in its cell and does not affect the following columns', () => {
  const source = '| Раз | Два |\n|---|---|\n| ||Спойлер|| | 2 |';
  const result = post(source);
  assert.deepEqual(result.issues, []);
  assert.match(result.html, /<td><tg-spoiler>Спойлер<\/tg-spoiler><\/td><td>2<\/td>/);
  assert.match(result.markdown, /\| <tg-spoiler>Спойлер<\/tg-spoiler> \| 2 \|/);
  assert.match(result.clientMarkdown, /\| \|\|Спойлер\|\| \| 2 \|/);
});

test('repeating an edit keeps original spaces, line breaks, embedded pipes and backticks', () => {
  for (const action of ['h1', 'h2', 'ul', 'ol', 'pre', 'table', 'code']) {
    for (const text of ['Первая\nВторая', 'Пример `кода`', 'Часть |B', 'a\n', ' Пример ', 'Привет\n\nмир']) {
      const result = edit(text, 0, text.length, action);
      assert.equal(again(result, action).text, text, action + ' ' + text);
    }
  }
  const code = 'Пример `кода`';
  const result = edit(code, 0, code.length, 'code');
  assert.equal(inlineHTML(result.text), '<code>Пример `кода`</code>');
  assert.equal(inlineHTML(edit(' слово ', 0, 7, 'bold').text), ' <b>слово</b> ');
});

test('compile is deterministic and leaves caller-owned data intact', () => {
  const blocks = Object.freeze([
    Object.freeze(txt('**Вступление**')),
    Object.freeze({ id: 'cover', type: 'photo', items: Object.freeze([Object.freeze(media('asset:cover'))]), caption: 'Обложка' }),
    Object.freeze(buttons(Object.freeze(button('Читать', 'https://example.org/'))))
  ]);
  const result = compile(blocks);
  assert.deepEqual(result, compile(blocks));
  assert.equal(result.clientMarkdown, '**Вступление**\n\nОбложка\n\n[Читать](https://example.org/)');
});

test('incomplete destinations, unclosed formatting and malformed input remain safe', () => {
  for (const source of ['[' + ']('.repeat(12000), '[]('.repeat(8000), '<u>'.repeat(2000)]) {
    assert.ok(post(source).html);
  }
  assert.doesNotMatch(post('[](javascript:alert(1))').html, /javascript:/i);
  const result = compile([null, {}, { id: 'z', type: 'buttons', items: [null] }]);
  assert.ok(result.issues.length >= 3);
});
