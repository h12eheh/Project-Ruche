"""Tiny OpenAI-compatible chat client using only the standard library."""
import json
import urllib.error
import urllib.request


class ProviderError(Exception):
    pass


class AuthError(ProviderError):
    pass


class RateLimited(ProviderError):
    def __init__(self, retry_after=60.0, msg="rate limited"):
        super().__init__(msg)
        self.retry_after = retry_after


def _retry_after(headers, default=60.0):
    raw = headers.get("Retry-After") if headers else None
    try:
        return max(float(raw), 1.0)
    except (TypeError, ValueError):
        return default


def chat(provider, secret, model, messages, max_tokens=2048, temperature=0.3, timeout=120):
    url = provider["base_url"].rstrip("/") + "/chat/completions"
    body = json.dumps({
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }).encode()
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {secret}",
            "Content-Type": "application/json",
            "User-Agent": "ruche/0.1",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        if e.code == 429:
            raise RateLimited(_retry_after(e.headers), detail) from None
        if e.code == 402:
            raise RateLimited(6 * 3600.0, "out of credits") from None
        if e.code in (401, 403):
            raise AuthError(f"HTTP {e.code}: {detail}") from None
        raise ProviderError(f"HTTP {e.code}: {detail}") from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ProviderError(f"{type(e).__name__}: {e}") from None
    try:
        text = data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        raise ProviderError(f"unexpected response: {str(data)[:200]}") from None
    return {"text": text, "tokens": (data.get("usage") or {}).get("total_tokens", 0)}
