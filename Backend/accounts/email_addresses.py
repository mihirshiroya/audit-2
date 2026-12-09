import re

# Match the provider rules in the Express app's validator.js 13.12.0 defaults.
GMAIL_DOMAINS = {"gmail.com", "googlemail.com"}
PLUS_ALIAS_DOMAINS = {
    "icloud.com",
    "me.com",
    "msn.com",
    "passport.com",
    "live.be",
    "live.co.uk",
    "live.com",
    "live.com.ar",
    "live.com.mx",
    "live.de",
    "live.es",
    "live.eu",
    "live.fr",
    "live.it",
    "live.nl",
}
MICROSOFT_SUFFIXES = set(
    "at be cl co.il co.nz co.th com com.ar com.au com.br com.gr com.pe com.tr com.vn cz de dk es "
    "fr hu id ie in it jp lv my ph pt sa sg sk".split()
)
HOTMAIL_EXTRA_SUFFIXES = {"ca", "co.uk", "com.mx", "kr"}
YAHOO_DOMAINS = {
    "rocketmail.com",
    "yahoo.ca",
    "yahoo.co.uk",
    "yahoo.com",
    "yahoo.de",
    "yahoo.fr",
    "yahoo.in",
    "yahoo.it",
    "ymail.com",
}
YANDEX_DOMAINS = {"yandex.ru", "yandex.ua", "yandex.kz", "yandex.com", "yandex.by", "ya.ru"}
SINGLE_DOT = re.compile(r"(?<!\.)\.(?!\.)")


def normalize_legacy_email(address):
    local, _, domain = address.lower().rpartition("@")
    if not local or not domain:
        return None

    provider, _, suffix = domain.partition(".")
    if domain in GMAIL_DOMAINS:
        local = SINGLE_DOT.sub("", local.partition("+")[0])
        domain = "gmail.com"
    elif (
        domain in PLUS_ALIAS_DOMAINS
        or (provider in {"hotmail", "outlook"} and suffix in MICROSOFT_SUFFIXES)
        or (provider == "hotmail" and suffix in HOTMAIL_EXTRA_SUFFIXES)
    ):
        local = local.partition("+")[0]
    elif domain in YAHOO_DOMAINS and "-" in local:
        local = local.rpartition("-")[0]
    elif domain in YANDEX_DOMAINS:
        domain = "yandex.ru"

    return f"{local}@{domain}" if local else None
