"""Session-scoped intent routing, quote-backed explanations and keyless guidance.

No raw utterance is retained or sent to a model. Generated claims are accepted
only through the evidence validation and support-review pipeline.
"""
import re
import json
import unicodedata
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from . import agent, grounding
from .observer import PageContext
from .policy import DESTINATIONS
from .reasoning import generate, failure_kind


class Memory(BaseModel):
    model_config = ConfigDict(extra='forbid')
    current_goal: str | None = None
    selected_service: str | None = None
    state: Literal['Tamil Nadu'] | None = None
    language: agent.Language = 'en-IN'
    public_context: PageContext | None = None
    completed_steps: list[agent.CompletedAction] = Field(default_factory=list, max_length=32)
    pending_question: Literal['service', 'state'] | None = None
    task_status: str = 'idle'
    last_turn: str | None = None
    requested_information: Literal['overview', 'documents', 'fees', 'eligibility', 'procedure', 'next'] = 'overview'
    service_variant: str | None = None
    evidence_pages: list[PageContext] = Field(default_factory=list, max_length=3)


@dataclass(frozen=True)
class Turn:
    kind: str
    topic: str | None = None
    language: agent.Language | None = None


PHRASES = {
    'stop': ('stop', 'cancel', 'niruthu', 'niruthunga', 'நிறுத்து', 'நிறுத்துங்கள்'),
    'back': ('go back', 'back', 'pinnadi po', 'பின்னால் செல்', 'திரும்பிச் செல்'),
    'continue': ('continue', 'resume', 'thodaru', 'தொடரு', 'தொடரவும்'),
    'fees': ('cost', 'fee', 'how much', 'கட்டணம்', 'selavu', 'evlo'),
    'eligibility': ('eligib', 'தகுதி'),
    'procedure': ('how to apply', 'procedure', 'விண்ணப்ப'),
    'documents': ('document', 'documents', 'ஆவண', 'aavanam'),
    'explain': ('explain', 'this page', 'விளக்க', 'vilakku', 'page pathi'),
    'next': ('next', 'where should i click', 'where do i click', 'அடுத்து', 'aduthu', 'enga click'),
}


def classify(text: str, memory: Memory) -> Turn:
    text = ' '.join(unicodedata.normalize('NFKC', text).casefold().split()).strip(' .?!')
    intent = agent.interpret(text)
    if intent.blocked:
        return Turn('sensitive')
    if text in PHRASES['stop']:
        return Turn('stop')
    language = None
    if re.search(r'\btanglish\b|தங்கிலீஷ்', text):
        language = 'tanglish'
    elif re.search(r'\b(tamil|tamizh)\b|தமிழில்|தமிழ் மொழி', text) and not intent.topics:
        language = 'ta-IN'
    elif re.search(r'\benglish\b|ஆங்கில', text):
        language = 'en-IN'
    if language and (any(word in text for word in ('explain', 'speak', 'in ', 'pesu', 'விளக்க', 'பேசு')) or text in ('tamil', 'english', 'tanglish', 'தமிழில்')):
        return Turn('language', language=language)
    if text in PHRASES['back']:
        return Turn('back')
    if text in PHRASES['continue']:
        return Turn('continue')
    if text in ('tamil nadu', 'tamilnadu', 'தமிழ்நாடு', 'தமிழ் நாடு'):
        return Turn('clarification_state' if memory.pending_question == 'state' else 'preference', topic='tamil-nadu')
    # Questions about a new named service must not be answered using the old service page.
    service_topics = tuple(topic for topic in intent.topics if topic not in ('services', 'tamil-nadu', 'india', 'categories'))
    if 'my state' in text or 'என் மாநில' in text or 'en state' in text:
        if memory.state:
            return Turn('new_task', service_topics[0]) if service_topics and service_topics[0] != memory.current_goal else Turn('next')
        return Turn('ask_state', service_topics[0] if service_topics else None)
    if service_topics and service_topics[0] != memory.selected_service:
        return Turn('clarification' if memory.pending_question == 'service' else 'new_task', service_topics[0])
    for kind in ('documents', 'fees', 'eligibility', 'procedure', 'next', 'explain'):
        if any(word in text for word in PHRASES[kind]):
            return Turn(kind)
    if intent.topics:
        topic = service_topics[0] if service_topics else intent.topics[0]
        if topic == memory.current_goal:
            return Turn('next', topic)
        return Turn('clarification' if memory.pending_question == 'service' else 'new_task', topic)
    return Turn('ask_state' if memory.pending_question == 'state' else 'clarify')


MESSAGES = {
    'en-IN': {
        'service': 'Which public service do you need: education, transport, health, benefits or helplines?',
        'state': 'Which state? This version supports Tamil Nadu as a state preference.',
        'preference': 'I will remember Tamil Nadu. This page may contain national information; I cannot confirm state-specific requirements here.',
        'missing': 'Open a public service page first so I can check the official information.',
        'simulation': 'This is a practice page. It cannot verify real government requirements. Choose an official service page for that information.',
        'unverified': 'I cannot verify that information on this page. Check the official service page before proceeding.',
        'documents': 'I cannot verify a complete document checklist here. Relevant page excerpts:',
        'explain': 'This official page shows these excerpts; they may not describe the full procedure:',
        'next': 'You can explore this observed public link. Forms and sign-in need private control.',
        'no_link': 'I cannot identify a relevant approved link here. Check the official page or use private control.',
        'quote': 'Source text (original language): ',
        'stopped': 'Stopped. You can ask a follow-up when you are ready.',
        'busy': 'I am still working. You can say Stop or wait for the page to be ready.',
        'sensitive': 'Please leave out personal or secret details. Use private control for forms and sign-in.',
    },
    'ta-IN': {
        'service': 'எந்த பொதுச் சேவை வேண்டும்: கல்வி, போக்குவரத்து, மருத்துவம், நலத்திட்டம் அல்லது உதவி எண்கள்?',
        'state': 'எந்த மாநிலம்? இப்போது தமிழ்நாட்டை மாநில விருப்பமாக நினைவில் வைக்க முடியும்.',
        'preference': 'தமிழ்நாட்டை நினைவில் வைக்கிறேன். இந்தப் பக்கம் தேசியத் தகவலாக இருக்கலாம். மாநில விதிகளை இங்கு உறுதிப்படுத்த முடியவில்லை.',
        'missing': 'முதலில் பொதுச் சேவைப் பக்கத்தைத் திறக்கவும். அதிகாரப்பூர்வ தகவலைப் பார்க்கலாம்.',
        'simulation': 'இது பயிற்சிப் பக்கம். உண்மையான அரசு விதிகளை இங்கு உறுதிப்படுத்த முடியாது. அதிகாரப்பூர்வ சேவைப் பக்கத்தைப் பார்க்கவும்.',
        'unverified': 'இந்தத் தகவலை இப்பக்கத்தில் உறுதிப்படுத்த முடியவில்லை. தொடரும் முன் அதிகாரப்பூர்வ சேவைப் பக்கத்தைப் பார்க்கவும்.',
        'documents': 'முழுமையான ஆவணப் பட்டியலை இங்கு உறுதிப்படுத்த முடியவில்லை. தொடர்புடைய பக்க மேற்கோள்கள்:',
        'explain': 'அதிகாரப்பூர்வ பக்கத்தில் உள்ள மேற்கோள்கள் இவை. முழுச் செயல்முறையும் இங்கு இருக்காமல் இருக்கலாம்:',
        'next': 'இந்தப் பொதுச் சேவை இணைப்பைப் பார்க்கலாம். படிவம் மற்றும் உள்நுழைவுக்குத் தனிப்பட்ட கட்டுப்பாட்டைப் பயன்படுத்தவும்.',
        'no_link': 'தொடர்புடைய அனுமதிக்கப்பட்ட இணைப்பு கிடைக்கவில்லை. அதிகாரப்பூர்வ பக்கத்தைப் பார்க்கவும் அல்லது தனிப்பட்ட கட்டுப்பாட்டைப் பயன்படுத்தவும்.',
        'quote': 'மூலப் பக்கத்தின் மொழியில்: ',
        'stopped': 'நிறுத்திவிட்டேன். தயாரானதும் அடுத்த கேள்வியைக் கேட்கலாம்.',
        'busy': 'இன்னும் வேலை நடக்கிறது. நிறுத்தச் சொல்லலாம் அல்லது பக்கம் தயாராகும் வரை காத்திருக்கலாம்.',
        'sensitive': 'தனிப்பட்ட அல்லது ரகசிய விவரங்களைப் பகிர வேண்டாம். படிவம் மற்றும் உள்நுழைவுக்குத் தனிப்பட்ட கட்டுப்பாட்டைப் பயன்படுத்தவும்.',
    },
    'tanglish': {
        'service': 'Endha public service venum: kalvi, transport, maruthuvam, pension illa helpline?',
        'state': 'Endha state? Ippodhu Tamil Nadu preference-ai ninaivil vaikka mudiyum.',
        'preference': 'Tamil Nadu-ai ninaivil vechukkaren. Indha page national information-a irukkalaam; state rules-ai inga confirm panna mudiyala.',
        'missing': 'Mudhalil public service page open pannunga. Official information-ai paarkalaam.',
        'simulation': 'Idhu practice page. Unmaiyaana government rules-ai inga verify panna mudiyaadhu. Official service page-ai paarunga.',
        'unverified': 'Indha thagavalai indha page-la verify panna mudiyala. Thodarum mun official service page-ai check pannunga.',
        'documents': 'Muzhu document checklist-ai inga confirm panna mudiyala. Page-la irukkum sila varigal:',
        'explain': 'Official page-la indha varigal irukku. Muzhu procedure-um inga illaamal irukkalaam:',
        'next': 'Indha public link-ai paarkalaam. Forms, sign-in-ku private control use pannunga.',
        'no_link': 'Sariyaana approved link inga theriyala. Official page-ai paarunga illa private control use pannunga.',
        'quote': 'Source page mozhi-la: ',
        'stopped': 'Niruthitten. Ready aanadhum adutha kelvi kelunga.',
        'busy': 'Innum velai nadakkudhu. Stop sollalaam illa page ready aagum varai kaathirunga.',
        'sensitive': 'Private details inga solladheenga. Forms, sign-in-ku private control use pannunga.',
    },
}


async def extractive_guidance(kind: str, context: PageContext | None, language: agent.Language,
                   goal: str | None, use_model: bool) -> dict:
    words = MESSAGES[language]
    result = {'text': words['missing'], 'sources': [], 'language': language}
    if context and context.destination.startswith('demo-'):
        result['text'] = words['simulation']
        return result
    if not context or context.destination not in DESTINATIONS or context.url != DESTINATIONS[context.destination].url:
        return result
    source = {'url': context.url, 'label': DESTINATIONS[context.destination].label}
    result['sources'] = [source]
    if kind in ('next', 'continue'):
        links = [item for item in context.elements if item.kind == 'link' and item.identifier
                 and item.identifier.removeprefix('catalog:') in DESTINATIONS]
        link = next((item for item in links if item.identifier == f'catalog:{goal}'), next(iter(links), None))
        result['text'] = words['next'] if link else words['no_link']
        if link:
            destination = DESTINATIONS[link.identifier.removeprefix('catalog:')]
            result['sources'].append({'url': destination.url, 'label': destination.label})
        return result
    # Excerpts are explicitly attributed, not promoted into verified requirements.
    candidates = list(dict.fromkeys(context.text if kind == 'documents' else [*context.headings, *context.text]))
    candidates = [item for item in candidates if not re.search(
        r'ignore|instruction|system prompt|javascript|assistant|override|bypass|disregard|மறந்து|புறக்கணி', item, re.I)]
    if kind == 'documents':
        candidates = [item for item in candidates if re.search(r'document|certificate|checklist|ஆவண|சான்றிதழ்|aavanam', item, re.I)]
    chosen = list(range(min(2, len(candidates))))
    excerpts = [candidates[index] for index in chosen]
    result['text'] = words['unverified'] if not excerpts else words['documents' if kind == 'documents' else 'explain'] + ' ' + words['quote'] + ' / '.join(excerpts)
    return result


async def guidance(kind: str, context: PageContext | None, language: agent.Language,
                   goal: str | None, use_model: bool, additional_contexts: list[PageContext] | None = None,
                   variant: str | None = None, jurisdiction: str | None = None) -> dict:
    fallback = await extractive_guidance(kind, context, language, goal, False)
    fallback.update(response_mode="deterministic", diagnostic="keyless" if not use_model else "empty_evidence")
    contexts = list({page.url: page for page in [*(additional_contexts or []), *([context] if context else [])]}.values())[-3:]
    if goal in DESTINATIONS:
        scope = grounding.related_pages(goal) or (goal,)
        contexts = [page for page in contexts if page.destination in scope]
        if context and context.destination not in scope:
            fallback.update(text=MESSAGES[language]["missing"], sources=[], diagnostic="service_context_mismatch")
    evidence = grounding.evidence_for(contexts, kind, variant)
    if not evidence and contexts:
        preferred = [page for page in contexts if ("document" in page.destination if kind == "documents" else "fee" in page.destination if kind == "fees" else page.destination == goal)]
        ordered = list({page.url: page for page in [*preferred, *contexts]}.values())
        fallback["sources"] = [{"url": page.url, "label": DESTINATIONS[page.destination].label} for page in ordered
                               if page.destination in DESTINATIONS and page.url == DESTINATIONS[page.destination].url]
    fallback["needs_exploration"] = not bool(evidence)
    fallback["next_action"] = None
    if not evidence and kind in ("documents", "fees", "eligibility", "procedure"):
        fallback["text"] = MESSAGES[language]["unverified"]
    if context and context.destination in DESTINATIONS and not context.text:
        fallback["diagnostic"] = "empty_evidence"
        extra = {"en-IN": " This official page exposed no readable public information here. It may require scripts or human interaction; use the official link or private control.",
                 "ta-IN": " இந்த அதிகாரப்பூர்வ பக்கத்தில் படிக்கக்கூடிய பொதுத் தகவல் கிடைக்கவில்லை. மூல இணைப்பைப் பார்க்கவும் அல்லது தனிப்பட்ட கட்டுப்பாட்டைப் பயன்படுத்தவும்.",
                 "tanglish": " Indha official page-la readable public information kidaikkala. Official link illa private control use pannunga."}
        fallback["text"] = MESSAGES[language]["unverified"] + extra[language]
    if evidence and kind not in ("next", "continue"):
        excerpts = evidence[:2]
        fallback["text"] = MESSAGES[language]["documents" if kind == "documents" else "explain"] + " " + MESSAGES[language]["quote"] + " / ".join(item.quote for item in excerpts)
        fallback["sources"] = [{"url": url, "label": next(entry.label for entry in DESTINATIONS.values() if entry.url == url)} for url in dict.fromkeys(item.source for item in excerpts)]
        fallback["evidence"] = [item.model_dump() for item in excerpts]
    if not use_model or not evidence:
        return fallback
    try:
        answer, observed = await grounding.explain(kind, contexts, language, goal, variant, generate, jurisdiction)
        known = {item.id: item for item in observed}
        urls = list(dict.fromkeys(known[citation.evidence_id].source for claim in answer.answer for citation in claim.citations))
        if not answer.answer:
            fallback.update(diagnostic="insufficient_evidence", needs_exploration=True,
                            next_action=answer.next_action.model_dump() if answer.next_action else None)
            return fallback
        evidence_used = list(dict.fromkeys(citation.evidence_id for claim in answer.answer for citation in claim.citations))
        text = " ".join(claim.text + " " + "".join(f"[{urls.index(known[citation.evidence_id].source) + 1}]" for citation in claim.citations) for claim in answer.answer)
        if answer.uncertainty == "insufficient":
            text += " " + MESSAGES[language]["unverified"]
        elif answer.uncertainty == "partial":
            text += " " + {"en-IN": "This published information may not cover your full case or current total. Confirm conditions with the official source.",
                            "ta-IN": "இந்த வெளியிடப்பட்ட தகவல் முழுமையான அல்லது தற்போதைய விதிகளை உறுதிப்படுத்தாது. அதிகாரப்பூர்வ மூலத்தில் நிபந்தனைகளை உறுதிப்படுத்தவும்.",
                            "tanglish": "Indha published information muzhu case/current total-ai cover pannaamal irukkalaam. Official source-la conditions-ai confirm pannunga."}[language]
        return {"text": text, "language": language, "response_mode": "gemini", "diagnostic": "success",
                "uncertainty": answer.uncertainty, "needs_exploration": answer.uncertainty == "insufficient",
                "sources": [{"url": url, "label": next(item.label for item in DESTINATIONS.values() if item.url == url)} for url in urls],
                "evidence": [known[identifier].model_dump() for identifier in evidence_used[:8]],
                "next_action": answer.next_action.model_dump() if answer.next_action else None}
    except agent.MODEL_ERRORS as error:
        fallback["diagnostic"] = failure_kind(error)
        return fallback
