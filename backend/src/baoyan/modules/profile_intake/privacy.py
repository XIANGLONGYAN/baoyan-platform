"""Remove private contact/identity fields and recognizable values at model boundaries."""
import re

PRIVATE_KEYS = {'phone', 'email', 'id_number', 'birth_date', 'birthday', 'identity_number', 'mobile', '身份证号', '出生日期', '电话', '手机', '邮箱'}


def redact_text(value, private_values=()):
    for private in sorted((str(x) for x in private_values if x), key=len, reverse=True):
        if len(private) < 5:
            value = re.sub(r'(?<![\w])' + re.escape(private) + r'(?![\w])', '【已隐藏】', value)
        else:
            value = value.replace(private, '【已隐藏】')
    value = re.sub(r'[^\s@<>"\x27,:]+@[^\s@<>"\x27,:]+\.[A-Za-z]{2,}', '【已隐藏】', value)
    value = re.sub(r'(?<!\d)(?:\+?86[ -]?)?1[3-9](?:[ -]?\d){9}(?!\d)', '【已隐藏】', value)
    value = re.sub(r'(?<!\d)\d{17}[\dXx](?!\d)', '【已隐藏】', value)
    value = re.sub(r'(出生日期|生日|birth[ _]?(?:date|day))([\s:：=]*)(?:19|20)\d{2}[年./-]\d{1,2}[月./-]\d{1,2}日?', r'\1\2【已隐藏】', value, flags=re.I)
    return value


def private_values(profile):
    basic = getattr(profile, 'basic', None)
    if basic:
        return [getattr(basic, key) for key in ('phone', 'email', 'id_number', 'birth_date')]
    contact = (profile.original_profile or {}).get('contact', {})
    return [contact.get('phone'), contact.get('email')]


def sanitize(value, values=()):
    if isinstance(value, dict):
        return {k: sanitize(v, values) for k, v in value.items() if str(k).lower() not in PRIVATE_KEYS}
    if isinstance(value, list):
        return [sanitize(x, values) for x in value]
    if isinstance(value, str):
        return redact_text(value, values)
    return value
