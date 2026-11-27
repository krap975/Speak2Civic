from dataclasses import dataclass
from urllib.parse import urlsplit

from .demo import DEMO_HOME, DEMO_SERVICES, DEMO_SIGNIN


@dataclass(frozen=True)
class Destination:
    label: str
    url: str


INDIA = "https://www.india.gov.in"
DESTINATIONS = {
    "india": Destination("National Portal of India", f"{INDIA}/"),
    "services": Destination("Public services directory", f"{INDIA}/services"),
    "categories": Destination("Browse topics", f"{INDIA}/category"),
    "education": Destination("Education and learning", f"{INDIA}/category/education-learning"),
    "health": Destination("Health and wellness", f"{INDIA}/category/health-wellness"),
    "transport": Destination("Driving and transport", f"{INDIA}/category/driving-transport"),
    "benefits": Destination("Benefits and social development", f"{INDIA}/category/benefits-social-development"),
    "helplines": Destination("Public helplines", f"{INDIA}/directory/helpline"),
    "tamil-nadu": Destination("Tamil Nadu Government", "https://www.tn.gov.in/"),
}

DEMO_DESTINATIONS = {
    "demo-home": Destination("Practice portal", DEMO_HOME),
    "demo-services": Destination("Practice services directory", DEMO_SERVICES),
    "demo-signin": Destination("Practice sign-in", DEMO_SIGNIN),
}
CATALOG = DESTINATIONS | DEMO_DESTINATIONS

APPROVED_HOSTS = frozenset(urlsplit(item.url).hostname for item in DESTINATIONS.values())
APPROVED_URLS = frozenset(item.url for item in DESTINATIONS.values())


class PolicyViolation(Exception):
    pass


def approved_url(url: str) -> str:
    # Exact matches exclude credentials, other ports, URL encodings and queries.
    if url not in APPROVED_URLS or urlsplit(url).hostname not in APPROVED_HOSTS:
        raise PolicyViolation("This destination is outside the approved public pages.")
    return url
