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
    # Retain public amounts, ages and service codes; reject likely identifiers and secrets.
    if re.search(r"password|passphrase|\btoken\b|cookie|secret|credential|\botp\b|one.time.password|account details|welcome|signed.in|(?:name|address|phone|email)\s*:|\bphone\s+\d|\b\d(?:[ -]?\d){7,}\b", value, re.I):
        return ""
    return " ".join(value.split())[:limit]


OBSERVE = """(focus = {}) => {
    const excluded = 'form,input,textarea,select,script,style,noscript,iframe,[contenteditable],[autocomplete],nav,footer,header,[role=navigation],[role=banner],[role=contentinfo],.breadcrumb,.breadcrumbs,.menu,.social-links';
    const visible = el => {
        if (!el || el.closest(excluded)) return false;
        for (let p = el; p; p = p.parentElement) {
            const s = getComputedStyle(p);
            if (p.hidden || p.getAttribute('aria-hidden') === 'true' ||
                p.style.display === 'none' || p.style.visibility === 'hidden' ||
                s.display === 'none' || s.visibility !== 'visible' || s.opacity === '0') return false;
        }
        return el.getClientRects().length > 0;
    };
    const text = el => {
        const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
        const parts = []; let n; let size = 0;
        while ((n = walker.nextNode()) && size < 1200) {
            if (visible(n.parentElement)) { parts.push(n.textContent); size += n.textContent.length; }
        }
        return parts.join(' ').replace(/\\s+/g,' ').trim().slice(0,1200);
    };
    const root = [...document.querySelectorAll('main,[role=main],article,#main-content,#mainContent,#content,.main-content')]
        .find(visible) || document.body;
    const noise = /^(search|home|menu|back|next|previous|november|january|february|march|april|may|june|july|august|september|october|december|copyright|skip to main content)$/i;
    const keywords = /document|certificate|proof|fee|charge|cost|eligib|procedure|step|licen[cs]|passport|aadhaar|apply|application|update|ஆவண|கட்டண|சான்றிதழ்/i;
    const nodes = [...root.querySelectorAll('p,li,dt,dd,tr,div')].slice(0,2000).filter(visible).filter(el =>
        el.tagName !== 'DIV' || !el.querySelector('div,p,li,tr,table'));
    const blocks = nodes.map((el,index) => {
        let value = text(el);
        if (el.tagName === 'LI') {
            const lead = el.parentElement.previousElementSibling;
            const prefix = lead && visible(lead) ? text(lead) : '';
            if (prefix && prefix.length <= 160) value = prefix + ': ' + value;
        }
        if (el.tagName === 'TR') {
            const table = el.closest('table');
            const headerCells = table.querySelectorAll('th').length ? table.querySelectorAll('th') : [...table.querySelectorAll('tr')].find(row => row.querySelectorAll('td,th').length >= 2)?.querySelectorAll('td,th') || [];
            const headers = [...headerCells].slice(0,12).map(text).join(' | ');
            value = (headers ? headers + ': ' : '') + [...el.querySelectorAll('td,th')].map(text).join(' | ');
        }
        const focused = focus.destination === 'aadhaar-update' ? /document update|proof of|update.*document|documents.*(?:submit|accepted|required)|acceptable documents|\\bpoi\\b|\\bpoa\\b|update.*charge|charge.*update/i.test(value) : false;
        const variantCode = {income: 'REV-103', community: 'REV-101', nativity: 'REV-102', residence: 'REV-116'}[focus.variant];
        return {value, index, score: (keywords.test(value) ? 10 : 0) + (focused ? 30 : 0) + (variantCode && value.includes(variantCode) ? 40 : 0) + (el.tagName === 'TR' ? 2 : 0)};
    }).filter(item => item.value && !noise.test(item.value));
    const seen = new Set();
    const relevant = blocks.sort((a,b) => b.score-a.score || a.index-b.index)
        .filter(item => { if (seen.has(item.value)) return false; seen.add(item.value); return true; }).slice(0,100);
    const elements = [...root.querySelectorAll('a[href],button')].filter(visible).slice(0,100);
    return {
        title: document.title.slice(0,500),
        headings: [...root.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(visible).slice(0,12).map(text),
        text: relevant.map(item => item.value),
        elements: elements.map(el => ({kind: el.tagName === 'A' ? 'link' : 'button', label: text(el), href: el.tagName === 'A' ? el.href : null}))
    };
}"""


def build_context(raw: dict, url: str, navigation: dict) -> PageContext:
    # URLs are supplied by the validated controller, never derived from page text.
    if url != CATALOG[navigation['destination']].url:
        raise ValueError("Context destination mismatch")
    elements = []
    for item in raw['elements'][:100]:
        label = sanitize(item['label'])
        if not label:
            continue
        destination = next((key for key, entry in CATALOG.items() if entry.url == item['href']), None)
        if len(elements) == 30:
            break
        elements.append(PublicElement(kind=item['kind'], label=label,
                                      identifier=f"catalog:{destination}" if destination else None))
    return PageContext(url=url, title=sanitize(raw['title']),
                       headings=[s for v in raw['headings'][:12] if (s := sanitize(v))],
                       text=list(dict.fromkeys(s for v in raw['text'][:100] if (s := sanitize(v, 240))))[:20],
                       elements=elements, destination=navigation['destination'],
                       can_go_back=navigation['canGoBack'], scroll_percent=navigation['scrollPercent'])
