"""Minimal OpenAI-compatible chat client built on the standard library.

No third-party dependency is required: requests go through urllib.request.
Configuration (environment variables, first match wins):
  WX_DIGEST_API_KEY / OPENAI_API_KEY
  WX_DIGEST_API_BASE / OPENAI_BASE_URL   default: https://api.openai.com/v1
  WX_DIGEST_MODEL / OPENAI_MODEL         default: gpt-4o-mini
  WX_DIGEST_TIMEOUT                      default: 120 (seconds)
  WX_DIGEST_RETRIES                      default: 2
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

DEFAULT_BASE = 'https://api.openai.com/v1'
DEFAULT_MODEL = 'gpt-4o-mini'


def load_env_file(path):
    """Load KEY=VALUE pairs from a .env file without overriding real environment variables."""
    path = os.fspath(path)
    if not os.path.isfile(path):
        return {}
    loaded = {}
    with open(path, 'r', encoding='utf-8-sig') as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, value = line.split('=', 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
                loaded[key] = value
    return loaded


class LLMConfig:
    def __init__(self, key='', base=DEFAULT_BASE, model=DEFAULT_MODEL, timeout=120, retries=2):
        self.key = key or ''
        self.base = (base or DEFAULT_BASE).rstrip('/')
        self.model = model or DEFAULT_MODEL
        self.timeout = float(timeout)
        self.retries = int(retries)

    @property
    def available(self):
        return bool(self.key)


def from_env():
    def pick(*names, default=''):
        for name in names:
            value = os.environ.get(name)
            if value:
                return value.strip()
        return default

    timeout = pick('WX_DIGEST_TIMEOUT', default='120')
    retries = pick('WX_DIGEST_RETRIES', default='2')
    try:
        timeout = float(timeout)
    except ValueError:
        timeout = 120.0
    try:
        retries = int(retries)
    except ValueError:
        retries = 2
    return LLMConfig(
        key=pick('WX_DIGEST_API_KEY', 'OPENAI_API_KEY'),
        base=pick('WX_DIGEST_API_BASE', 'OPENAI_BASE_URL', default=DEFAULT_BASE),
        model=pick('WX_DIGEST_MODEL', 'OPENAI_MODEL', default=DEFAULT_MODEL),
        timeout=timeout, retries=retries)


def chat(prompt, max_tokens=800, config=None, opener=None):
    """Send one chat completion request and return the assistant text.

    Raises RuntimeError with a readable message on failure. Never echoes the API key.
    """
    config = config or from_env()
    if not config.available:
        raise RuntimeError('未配置模型 Key（WX_DIGEST_API_KEY 或 OPENAI_API_KEY）')
    url = config.base + '/chat/completions'
    body = json.dumps({
        'model': config.model,
        'messages': [{'role': 'user', 'content': prompt}],
        'max_tokens': int(max_tokens),
        'temperature': 0.2,
    }).encode('utf-8')
    headers = {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + config.key}
    opener = opener or urllib.request.urlopen
    last_error = None
    for attempt in range(config.retries + 1):
        req = urllib.request.Request(url, data=body, headers=headers, method='POST')
        try:
            with opener(req, timeout=config.timeout) as resp:
                payload = json.loads(resp.read().decode('utf-8', 'replace'))
            choices = payload.get('choices') or []
            if not choices:
                raise RuntimeError('模型返回为空（choices 为空）')
            content = (choices[0].get('message') or {}).get('content') or ''
            if not content.strip():
                raise RuntimeError('模型未返回文本内容')
            return content.strip()
        except urllib.error.HTTPError as e:
            detail = ''
            try:
                detail = e.read().decode('utf-8', 'replace')[:300]
            except Exception:
                pass
            last_error = RuntimeError('模型接口返回 HTTP %s：%s' % (e.code, detail))
            if e.code in (400, 401, 403, 404):
                break
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            last_error = RuntimeError('模型接口调用失败：%s' % e)
        if attempt < config.retries:
            time.sleep(min(2 ** attempt, 8))
    raise last_error or RuntimeError('模型接口调用失败')
