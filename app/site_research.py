
import ipaddress
import re
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
import certifi

from html.parser import HTMLParser


MAX_BYTES = 1_000_000
MAX_TEXT = 8_000
TIMEOUT = 12
MAX_CONTACT_PAGES = 4

USER_AGENT = "AcquisitionOS/1.0 (public business website research)"

CONTACT_KEYWORDS = (
    "contact", "about", "team", "get-in-touch",
    "appointment", "location", "reach-us",
)

EMAIL_PATTERN = re.compile(
    r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
    re.IGNORECASE,
)

PHONE_PATTERN = re.compile(
    r"(?<!\w)(?:\+?\d[\d\s().-]{7,}\d)(?!\w)"
)

BLOCKED_INSTAGRAM_PATHS = {
    "p", "reel", "reels", "stories", "explore",
    "accounts", "direct", "about", "developer",
}


class WebsiteParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = []
        self.description = ""
        self.headings = []
        self.text = []
        self.links = []
        self.emails = []
        self.phones = []
        self.in_title = False
        self.heading_level = 0
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)

        if tag in ("script", "style", "noscript", "svg"):
            self.skip_depth += 1
            return

        if tag == "title":
            self.in_title = True

        if tag in ("h1", "h2", "h3"):
            self.heading_level = int(tag[1])

        if tag == "meta":
            if (attrs.get("name") or "").lower() == "description":
                self.description = attrs.get("content", "")

        if tag == "a":
            href = (attrs.get("href") or "").strip()

            if href:
                self.links.append(href)

                if href.lower().startswith("mailto:"):
                    address = href[7:].split("?")[0].strip()
                    if address:
                        self.emails.append(address)

                if href.lower().startswith("tel:"):
                    number = href[4:].split("?")[0].strip()
                    if number:
                        self.phones.append(number)

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg"):
            self.skip_depth = max(0, self.skip_depth - 1)

        if tag == "title":
            self.in_title = False

        if tag in ("h1", "h2", "h3"):
            self.heading_level = 0

    def handle_data(self, data):
        value = " ".join(data.split())

        if not value or self.skip_depth:
            return

        if self.in_title:
            self.title.append(value)

        if self.heading_level:
            self.headings.append(value)

        self.text.append(value)


def _validate_url(url):
    parsed = urllib.parse.urlparse(url)

    if parsed.scheme not in ("http", "https"):
        raise ValueError("Only HTTP and HTTPS websites are supported.")

    if not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Invalid website URL.")

    host = parsed.hostname.lower()

    if host == "localhost" or host.endswith(".local"):
        raise ValueError("Local websites are not allowed.")

    addresses = socket.getaddrinfo(
        host,
        parsed.port or (443 if parsed.scheme == "https" else 80),
        type=socket.SOCK_STREAM,
    )

    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if not ip.is_global:
            raise ValueError("Private or reserved IP addresses are not allowed.")

    return parsed


class SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        _validate_url(new_url)
        return super().redirect_request(
            request, response, code, message, headers, new_url
        )


def _normalise_email(value):
    value = urllib.parse.unquote(value or "").strip()
    value = value.strip(".,;:<>[](){}'\"")

    if not EMAIL_PATTERN.fullmatch(value):
        return None

    if ".." in value:
        return None

    return value.lower()


def _normalise_instagram(value):
    try:
        parsed = urllib.parse.urlparse(value)
    except Exception:
        return None

    if parsed.scheme not in ("http", "https"):
        return None

    if (parsed.hostname or "").lower() not in {
        "instagram.com", "www.instagram.com"
    }:
        return None

    parts = [part for part in parsed.path.split("/") if part]

    if not parts:
        return None

    username = parts[0].lower()

    if username in BLOCKED_INSTAGRAM_PATHS:
        return None

    if not re.fullmatch(r"[a-z0-9._]{1,30}", username):
        return None

    return f"https://www.instagram.com/{username}/"


def _normalise_phone(value):
    value = re.sub(r"[^\d+]", "", value or "")

    digits = re.sub(r"\D", "", value)

    if len(digits) < 8 or len(digits) > 15:
        return None

    return value


def _fetch_page(url, opener):
    _validate_url(url)

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html",
        },
    )

    with opener.open(request, timeout=TIMEOUT) as response:
        final_url = response.geturl()
        _validate_url(final_url)

        content_type = response.headers.get("Content-Type", "")

        if "text/html" not in content_type.lower():
            raise ValueError("Page did not return HTML.")

        raw = response.read(MAX_BYTES + 1)

        if len(raw) > MAX_BYTES:
            raw = raw[:MAX_BYTES]

        encoding = response.headers.get_content_charset() or "utf-8"
        html = raw.decode(encoding, errors="replace")

    parser = WebsiteParser()
    parser.feed(html)

    return parser, final_url


def _is_same_host(url, base_url):
    try:
        return (
            urllib.parse.urlparse(url).hostname or ""
        ).lower() == (
            urllib.parse.urlparse(base_url).hostname or ""
        ).lower()
    except Exception:
        return False


def _contact_page_candidates(parser, base_url):
    candidates = []

    for href in parser.links:
        absolute = urllib.parse.urljoin(base_url, href)
        parsed = urllib.parse.urlparse(absolute)

        if parsed.scheme not in ("http", "https"):
            continue

        if not _is_same_host(absolute, base_url):
            continue

        path = parsed.path.lower()

        if any(keyword in path for keyword in CONTACT_KEYWORDS):
            clean_url = urllib.parse.urlunparse((
                parsed.scheme,
                parsed.netloc,
                parsed.path,
                "",
                "",
                "",
            ))

            if clean_url not in candidates:
                candidates.append(clean_url)

    return candidates[:MAX_CONTACT_PAGES]


def _extract_contacts(parser, page_url, results):
    text = " ".join(parser.text)

    found_emails = list(parser.emails)
    found_emails.extend(EMAIL_PATTERN.findall(text))

    for email in found_emails:
        email = _normalise_email(email)

        if email and email not in results["emails"]:
            results["emails"].append(email)
            results["email_sources"][email] = page_url

    for href in parser.links:
        absolute = urllib.parse.urljoin(page_url, href)
        instagram = _normalise_instagram(absolute)

        if instagram and instagram not in results["instagram_profiles"]:
            results["instagram_profiles"].append(instagram)
            results["instagram_sources"][instagram] = page_url

    found_phones = list(parser.phones)
    found_phones.extend(PHONE_PATTERN.findall(text))

    for phone in found_phones:
        phone = _normalise_phone(phone)

        if phone and phone not in results["phones"]:
            results["phones"].append(phone)
            results["phone_sources"][phone] = page_url


def research_website(url):
    url = (url or "").strip()

    empty_result = {
        "success": False,
        "url": url,
        "title": "",
        "description": "",
        "headings": [],
        "text": "",
        "emails": [],
        "instagram_profiles": [],
        "phones": [],
        "email_sources": {},
        "instagram_sources": {},
        "phone_sources": {},
        "pages_checked": [],
        "error": "",
    }

    if not url:
        empty_result["error"] = "No website URL supplied."
        return empty_result

    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    empty_result["url"] = url

    try:
        ssl_context = ssl.create_default_context(
            cafile=certifi.where()
        )

        opener = urllib.request.build_opener(
            SafeRedirectHandler,
            urllib.request.HTTPSHandler(context=ssl_context),
        )

        homepage, final_url = _fetch_page(url, opener)

        results = {
            "emails": [],
            "instagram_profiles": [],
            "phones": [],
            "email_sources": {},
            "instagram_sources": {},
            "phone_sources": {},
            "pages_checked": [final_url],
        }

        _extract_contacts(homepage, final_url, results)

        contact_pages = _contact_page_candidates(
            homepage, final_url
        )

        for page_url in contact_pages:
            try:
                page, actual_url = _fetch_page(page_url, opener)

                if actual_url not in results["pages_checked"]:
                    results["pages_checked"].append(actual_url)

                _extract_contacts(page, actual_url, results)

            except Exception:
                # A failed contact page should not discard homepage findings.
                continue

        return {
            "success": True,
            "url": final_url,
            "title": " ".join(homepage.title),
            "description": homepage.description,
            "headings": homepage.headings[:15],
            "text": " ".join(homepage.text)[:MAX_TEXT],
            **results,
            "error": "",
        }

    except Exception as error:
        empty_result["error"] = f"{type(error).__name__}: {error}"
        return empty_result
