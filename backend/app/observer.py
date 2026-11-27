"""Bounded public DOM projection. No attributes, values, HTML or browser storage."""
import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .policy import CATALOG


class PublicElement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["link", "button"]
    label: str = Field(max_length=160)
    identifier: str | None = None


class PageContext(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str
    title: str = Field(max_length=160)
    headings: list[str] = Field(max_length=12)
    text: list[str] = Field(max_length=20)
    elements: list[PublicElement] = Field(max_length=30)
    destination: str
    can_go_back: bool
    scroll_percent: int = Field(ge=0, le=100)


def sanitize(value: str, limit: int = 160) -> str:
    value = unicodedata.normalize("NFKC", value)
    value = re.sub(r"[\w.+-]+@[\w.-]+|https?://\S+|\b\S{32,}\b", "[redacted]", value)
    # Drop potentially personalized or secret-bearing lines rather than retaining fragments.
    if re.search(r"\d|password|passphrase|token|cookie|secret|credential|otp|aadhaar|account|address|phone|email|welcome|signed.in|name\s*:", value, re.I):
        return ""
    return " ".join(value.split())[:limit]


OBSERVE = """() => {
    const visible = el => {
        for (let p = el; p; p = p.parentElement) {
            const s = getComputedStyle(p);
            if (p.hidden || p.getAttribute('aria-hidden') === 'true' ||
                s.display === 'none' || s.visibility !== 'visible' || s.opacity === '0') return false;
        }
        return el.getClientRects().length > 0 && !el.closest(
            'form,input,textarea,select,script,style,noscript,iframe,[contenteditable], [autocomplete]');
    };
    const text = el => [...el.childNodes].filter(n => n.nodeType === Node.TEXT_NODE)
        .map(n => n.textContent).join(' ').slice(0, 500);
    const collect = (selector, count) => [...document.querySelectorAll(selector)]
        .filter(visible).slice(0,count);
    return {
        title: document.title.slice(0,500),
        headings: collect('h1,h2,h3,h4,h5,h6',12).map(text),
        text: collect('p,li,dt,dd',20).map(text),
        elements: collect('a[href],button',30).map(el => ({
            kind: el.tagName === 'A' ? 'link' : 'button', label: text(el),
            href: el.tagName === 'A' ? el.href : null
        }))
    };
}"""


def build_context(raw: dict, url: str, navigation: dict) -> PageContext:
    # URLs are supplied by the validated controller, never derived from page text.
    if url != CATALOG[navigation['destination']].url:
        raise ValueError("Context destination mismatch")
    elements = []
    for item in raw['elements'][:30]:
        label = sanitize(item['label'])
        if not label:
            continue
        destination = next((key for key, entry in CATALOG.items() if entry.url == item['href']), None)
        elements.append(PublicElement(kind=item['kind'], label=label,
                                      identifier=f"catalog:{destination}" if destination else None))
    return PageContext(url=url, title=sanitize(raw['title']),
                       headings=[s for v in raw['headings'][:12] if (s := sanitize(v))],
                       text=[s for v in raw['text'][:20] if (s := sanitize(v, 240))],
                       elements=elements, destination=navigation['destination'],
                       can_go_back=navigation['canGoBack'], scroll_percent=navigation['scrollPercent'])
