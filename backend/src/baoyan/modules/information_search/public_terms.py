"""Avoid sending contact details in queries to public search providers."""
import re


CONTACT = re.compile(
    r'(?<![a-zA-Z0-9])(?:\+?86[ -]?)?1[3-9][0-9][ -]?[0-9]{4}[ -]?[0-9]{4}(?![0-9])'
    r'|(?<![0-9])[0-9]{17}[0-9Xx](?![0-9])'
    r'|[A-Za-z0-9_.%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'
    r'|(?:学号|考生编号|身份证号?|微信号|QQ号?)\s*(?:是|为|[：:])?\s*[A-Za-z0-9_-]{5,}'
    r'|(?:我叫|我的姓名是|本人姓名[：:])\s*[\u4e00-\u9fff]{2,4}(?=[，。；,;！!？?\s]|$)',
    re.I,
)


def public_terms(text):
    """Keep the academic question intact. Do not rewrite an explicit URL here."""
    sanitized, changes = CONTACT.subn(' ', text)
    return sanitized.strip() if changes else text
