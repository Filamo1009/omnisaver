"""Shared submission and Telegram inbox regression checks (no live downloads)."""
import asyncio
import os
import sqlite3
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from services import db


CASES = [
    ('https://mobile.twitter.com/a/status/1234567890123456789?ref=x', 'tweet'),
    ('https://youtu.be/abcdefghijk?t=10', 'youtube'),
    ('https://www.xiaohongshu.com/explore/65aabcde123456789abcdef0', 'xhs'),
    ('https://mp.weixin.qq.com/s/ABC123', 'wechat'),
    ('https://www.douyin.com/video/7123456789012345678', 'douyin'),
    ('https://www.tiktok.com/@user/video/7123456789012345678', 'douyin'),
    ('https://weibo.com/123456/AbCdEf', 'weibo'),
    ('https://www.instagram.com/p/ABC123/', 'instagram'),
    ('https://www.bilibili.com/video/BV1xx411c7mD', 'bilibili'),
    ('https://www.kuaishou.com/short-video/ABC123', 'kuaishou'),
    ('https://www.zhihu.com/question/12345678/answer/98765432', 'zhihu'),
    ('https://www.reddit.com/r/Python/comments/abc123/title/', 'reddit'),
    ('https://www.pinterest.com/pin/99360735500167749/', 'pinterest'),
    ('https://www.threads.net/@user/post/ABC123', 'threads'),
    ('https://docs.feishu.cn/docx/ABC123', 'feishu'),
    ('https://example.com/article', 'webpage'),
]


@pytest.mark.parametrize('url,content_type', CASES)
def test_classification(url, content_type):
    from services.submission_service import detect_submission
    assert detect_submission(url)['content_type'] == content_type


def test_canonical_equivalence():
    from services.submission_service import detect_submission
    assert detect_submission('https://twitter.com/alice/status/1234567890123456789?s=20')['canonical_key'] == detect_submission('https://x.com/bob/status/1234567890123456789')['canonical_key']
    assert detect_submission('https://youtu.be/abcdefghijk?t=1')['canonical_key'] == detect_submission('https://www.youtube.com/watch?v=abcdefghijk&feature=share')['canonical_key']


def test_extract_all_urls_and_tags():
    from services.submission_service import extract_all_urls, parse_tags
    text = 'Look https://x.com/a/status/1234567890123456789, and (https://example.com/a). #AI #Agents #AI'
    assert extract_all_urls(text) == ['https://x.com/a/status/1234567890123456789', 'https://example.com/a']
    assert parse_tags(text) == ['AI', 'Agents']


@pytest.fixture
def archive_db(monkeypatch):
    with tempfile.TemporaryDirectory() as tmp:
        monkeypatch.setattr(db, 'DATA_DIR', tmp)
        db.init_db()
        yield tmp


def test_duplicate_and_tags_survive_restart(archive_db):
    from services.submission_service import submit_url
    with patch('services.background.enqueue_task') as enqueue:
        first = submit_url('https://youtu.be/abcdefghijk', tags=['AI'], source='telegram')
        second = submit_url('https://youtube.com/watch?v=abcdefghijk', source='web')
    assert first['success'] and not first['duplicate']
    assert second['duplicate'] and second['task_id'] == first['task_id']
    enqueue.assert_called_once()
    db.init_db()
    with db.get_db_connection() as conn:
        assert conn.execute('SELECT tag FROM task_tags WHERE task_id=?', (first['task_id'],)).fetchone()[0] == 'AI'
        assert conn.execute('SELECT content_type FROM tasks WHERE id=?', (first['task_id'],)).fetchone()[0] == 'youtube'


def test_web_rest_telegram_same_pipeline(archive_db):
    import app
    from services.submission_service import submit_url
    app.app.config['TESTING'] = True
    with patch.object(app, 'init_services', return_value=True), patch.object(app, 'start_background_thread'), patch('services.background.enqueue_task'), app.app.test_client() as client:
        with client.session_transaction() as sess:
            sess['logged_in'] = True
        web = client.post('/submit', data={'url': 'https://redd.it/abc123'}).get_json()
        api = client.post('/api/submit', json={'url': 'https://redd.it/abc123'}).get_json()
        tg = app._telegram_submit('https://redd.it/abc123')
    for item in (web, api, tg):
        assert item['task_id'] == web['task_id']
        assert item['content_type'] == 'reddit'
        assert item['normalized_url'] == web['normalized_url']
    assert api['duplicate'] and tg['duplicate']


def test_telegram_owner_and_multi_url(archive_db, monkeypatch):
    from services import telegram_bot as bot
    from services.submission_service import submit_url
    owner_file = os.path.join(archive_db, 'owner.json')
    monkeypatch.setattr(bot, 'OWNER_FILE', owner_file)
    replies = []
    async def reply(text):
        replies.append(text)
    def update(user_id, text=''):
        return SimpleNamespace(effective_user=SimpleNamespace(id=user_id, username='tester', first_name='Test'), message=SimpleNamespace(text=text, caption=None, reply_text=reply))
    start, _, message = bot._make_handlers(lambda url, **kw: submit_url(url, **kw))
    with patch('services.background.enqueue_task'):
        asyncio.run(start(update(7), None))
        asyncio.run(message(update(8, 'https://example.com/secret'), None))
        assert len(replies) == 1
        asyncio.run(message(update(7, 'https://x.com/a/status/1234567890123456789\nhttps://youtu.be/abcdefghijk\nhttps://redd.it/abc123\nhttps://example.com/post\n#AI #Research'), None))
    assert len(replies) == 2
    with db.get_db_connection() as conn:
        rows = conn.execute('SELECT id, content_type FROM tasks ORDER BY id').fetchall()
        assert [r['content_type'] for r in rows] == ['tweet', 'youtube', 'reddit', 'webpage']
        assert conn.execute('SELECT COUNT(*) FROM task_tags').fetchone()[0] == 8
    assert '4' in replies[-1] or replies[-1].count('task #') == 4


def test_legacy_db_migration_keeps_archive_and_backup(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DATA_DIR', str(tmp_path))
    db_path = tmp_path / 'twitter_saver.db'
    with sqlite3.connect(db_path) as conn:
        conn.execute('CREATE TABLE tasks (id INTEGER PRIMARY KEY, url TEXT, status TEXT, save_path TEXT, content_type TEXT, tweet_id TEXT, author_username TEXT, author_name TEXT, next_retry_time TEXT, retry_count INTEGER)')
        conn.execute("INSERT INTO tasks (id, url, status, save_path, content_type) VALUES (7, 'https://twitter.com/a/status/1234567890123456789', 'completed', '/archive/untouched', 'tweet')")
    db.init_db()
    with db.get_db_connection() as conn:
        row = conn.execute('SELECT id, save_path, canonical_key FROM tasks').fetchone()
        assert tuple(row) == (7, '/archive/untouched', 'x:status:1234567890123456789')
        assert conn.execute('PRAGMA user_version').fetchone()[0] == 1
    assert db_path.with_name('twitter_saver.db.before-submission-v1.bak').exists()
    db.init_db()
    with db.get_db_connection() as conn:
        assert conn.execute('SELECT COUNT(*) FROM tasks').fetchone()[0] == 1


def test_reject_local_url_and_delete_cascades_tags(archive_db):
    from services.submission_service import submit_url
    assert submit_url('http://127.0.0.1/private')['success'] is False
    with patch('services.background.enqueue_task'):
        task = submit_url('https://example.com/safe', tags=['AI'])
    with db.get_db_connection() as conn:
        conn.execute('DELETE FROM tasks WHERE id=?', (task['task_id'],))
        conn.commit()
        assert conn.execute('SELECT COUNT(*) FROM task_tags').fetchone()[0] == 0

def test_telegram_admin_api_requires_login(tmp_path, monkeypatch):
    import app
    monkeypatch.chdir(tmp_path)
    app.app.config['TESTING'] = True
    with patch.object(app, 'init_services', return_value=True), patch.object(app, 'start_background_thread'), app.app.test_client() as client:
        for method, path, data in (
            ('get', '/api/telegram/status', None),
            ('post', '/api/telegram/config', {'token': 'not-a-real-token'}),
            ('post', '/api/telegram/toggle', {'enabled': False}),
            ('post', '/api/telegram/reset-owner', {}),
        ):
            response = getattr(client, method)(path, json=data)
            assert response.status_code == 302
            assert response.location.startswith('/login?')
        assert not (tmp_path / 'config.ini').exists()
