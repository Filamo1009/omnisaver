"""One classification, dedupe and queue path for Web, REST and Telegram."""
import ipaddress
import re
from urllib.parse import parse_qs, urlsplit, urlunsplit

from services.db import get_db_connection, get_current_time, format_time_for_db

_URL_RE = re.compile(r'https?://[^\s<>"\'`]+', re.I)
_TAG_RE = re.compile(r'(?<!\S)#([^\s#]{1,64})', re.U)


def extract_all_urls(text):
    return [m.group(0).rstrip('.,;:!?)]}，。！') for m in _URL_RE.finditer(text or '')]


def parse_tags(text):
    without_urls = _URL_RE.sub('', text or '')
    return list(dict.fromkeys(m.group(1) for m in _TAG_RE.finditer(without_urls)))


def canonical_key_for(url, content_type=''):
    """Stable identity without network requests; also usable to index legacy rows."""
    p = urlsplit(url)
    host = (p.hostname or '').lower()
    if content_type in ('tweet', 'article') or host in ('x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com', 'm.twitter.com', 'fxtwitter.com', 'fixupx.com'):
        m = re.search(r'/(status|article)/(\d+)(?:/|$)', p.path)
        if m:
            return f'x:{m.group(1)}:{m.group(2)}'
    if content_type == 'youtube' or host in ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtu.be'):
        video_id = p.path.strip('/').split('/')[0] if host == 'youtu.be' else (parse_qs(p.query).get('v', [''])[0] if p.path == '/watch' else p.path.rstrip('/').split('/')[-1])
        if re.fullmatch(r'[\w-]{11}', video_id):
            return f'youtube:{video_id}'
    if content_type == 'reddit' or host.endswith('reddit.com') or host == 'redd.it':
        m = re.search(r'/comments/([a-z0-9]+)', p.path, re.I)
        post_id = m.group(1) if m else (p.path.strip('/') if host == 'redd.it' else '')
        if post_id:
            return f'reddit:{post_id.lower()}'
    if content_type == 'pinterest':
        m = re.search(r'/pin/(\d+)', p.path)
        if m:
            return f'pinterest:{m.group(1)}'
    if content_type == 'threads':
        m = re.search(r'/post/([\w-]+)', p.path)
        if m:
            return f'threads:{m.group(1)}'
    if content_type == 'xhs':
        m = re.search(r'/(?:explore|discovery/item)/([a-f0-9]+)', p.path)
        if m:
            return f'xhs:{m.group(1)}'
    return urlunsplit(('https', p.netloc.lower(), p.path.rstrip('/') or '/', p.query, ''))


def detect_submission(text_or_url):
    from services.xhs_service import XHSService
    from services.youtube_service import YoutubeService
    from services.douyin_service import DouyinService
    from services.weibo_service import WeiboService
    from services.bilibili_service import BilibiliService
    from services.kuaishou_service import KuaishouService
    from services.instagram_service import InstagramService
    from services.zhihu_service import ZhihuService
    from services.pinterest_service import PinterestService
    from services.reddit_service import RedditService
    from services.threads_service import ThreadsService
    from services.feishu_service import FeishuService
    from services.wechat_service import WechatService
    from utils.url_parser import TwitterURLParser

    urls = extract_all_urls(text_or_url)
    if not urls:
        return None
    url = urls[0]
    p = urlsplit(url)
    host = (p.hostname or '').lower()
    if not host or p.username or p.password or host == 'localhost' or host.endswith('.localhost'):
        return None
    try:
        if not ipaddress.ip_address(host).is_global:
            return None
    except ValueError:
        if '.' not in host:
            return None
    # Match whole host, not a platform URL embedded in another URL's query.
    checks = (
        ('douyin', DouyinService.extract_url_from_share_text),
        ('weibo', WeiboService.extract_url_from_share_text),
        ('bilibili', BilibiliService.extract_url_from_share_text),
        ('kuaishou', KuaishouService.extract_url_from_share_text),
        ('instagram', InstagramService.extract_url_from_share_text),
        ('zhihu', ZhihuService.extract_url_from_share_text),
        ('pinterest', PinterestService.extract_url_from_share_text),
        ('reddit', RedditService.extract_url_from_share_text),
        ('threads', ThreadsService.extract_url_from_share_text),
    )
    content_type = None
    for kind, extract in checks:
        matched = extract(url)
        if matched and (urlsplit(matched).hostname == host or
                        (kind == 'threads' and host in ('threads.net', 'www.threads.net'))):
            content_type = kind
            break
    if not content_type:
        if FeishuService.is_valid_feishu_url(url) and (host.endswith('.feishu.cn') or host.endswith('.larksuite.com')):
            content_type = 'feishu'
        elif YoutubeService.is_valid_youtube_url(url) and host in ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtu.be'):
            content_type = 'youtube'
        elif (XHSService.is_valid_xhs_url(url) or XHSService.is_xhslink(host)) and (host.endswith('.xiaohongshu.com') or host.startswith('xhslink.') or '.xhslink.' in host):
            content_type = 'xhs'
        elif WechatService.is_valid_wechat_url(url) and host == 'mp.weixin.qq.com':
            content_type = 'wechat'
        elif TwitterURLParser.is_valid_twitter_url(url) and host in ('x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com', 'm.twitter.com', 'fxtwitter.com', 'fixupx.com'):
            content_type = 'tweet'
        else:
            content_type = 'webpage'
    if content_type == 'xhs':
        if XHSService.is_xhslink(url):
            url = XHSService.resolve_xhslink(url)
        url = XHSService.normalize_xhs_url(url)
    elif content_type == 'zhihu':
        url = ZhihuService.normalize_zhihu_url(url)
    elif content_type == 'tweet':
        url = TwitterURLParser.normalize_url(url) or url
    elif content_type == 'youtube':
        url = f'https://www.youtube.com/watch?v={YoutubeService.extract_video_id(url)}'
    elif content_type == 'pinterest' and not host == 'pin.it':
        url = PinterestService._normalize_pin_url(url)
    elif content_type == 'threads':
        url = ThreadsService.extract_url_from_share_text(url)
    elif content_type == 'douyin':
        url = DouyinService.normalize_url(url)
    return {'platform': 'x' if content_type == 'tweet' else ('tiktok' if 'tiktok.com' in host else content_type),
            'content_type': content_type, 'normalized_url': url,
            'canonical_key': canonical_key_for(url, content_type)}


def submit_url(url, *, source=None, tags=None):
    submission = detect_submission(url)
    if not submission:
        return {'success': False, 'error': 'invalid_url'}
    normalized = submission['normalized_url']
    key = submission['canonical_key']
    conn = get_db_connection()
    try:
        conn.execute('BEGIN IMMEDIATE')
        existing = conn.execute('SELECT id, status FROM tasks WHERE canonical_key=? ORDER BY id LIMIT 1', (key,)).fetchone()
        if existing:
            task_id, status = existing['id'], existing['status']
        else:
            cursor = conn.execute('INSERT INTO tasks (url, canonical_key, status, created_at, content_type) VALUES (?, ?, ?, ?, ?)',
                                  (normalized, key, 'pending', format_time_for_db(get_current_time()), submission['content_type']))
            task_id, status = cursor.lastrowid, 'pending'
        for tag in dict.fromkeys(tags or ()):
            if isinstance(tag, str) and 0 < len(tag) <= 64 and not any(c.isspace() for c in tag):
                conn.execute('INSERT OR IGNORE INTO task_tags (task_id, tag) VALUES (?, ?)', (task_id, tag))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    if not existing:
        from services.background import enqueue_task
        enqueue_task(task_id, normalized)
    return {'success': True, 'duplicate': bool(existing), 'task_id': task_id, 'status': status, 'source': source,
            'url': normalized, **submission}
