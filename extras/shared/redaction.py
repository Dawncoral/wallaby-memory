# >>> redaction v1 >>>  (source: extras/shared/redaction.py | python3 extras/embed.py sync)
# Key shapes carry a left boundary, so words such as risk-assessment or task-scheduler stay as they are. Boundaries are
# spelled out as ASCII letters and digits, not \b or \w: in Python those count Chinese characters as word characters,
# so a key or an address written right after a Chinese word would slip past. Phone numbers, ID card numbers and bank
# card numbers are not redacted; keep them out of memory files.
_KEY = "[REDACTED_KEY]"
# A value runs to the first space, comma, semicolon, quote, Chinese character or full-width punctuation mark, so
# "password=example123，下周改" keeps "，下周改" and "密码：见 1Password" is left alone.
_VALUE = r"""[^\s,;"'“”‘’　-〿㐀-鿿豈-﫿＀-￯]"""
REDACT_RULES = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"), "[REDACTED_PRIVATE_KEY]"),
    (re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_\-]{16,}"), _KEY),
    (re.compile(r"(?<![A-Za-z0-9])(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}"), _KEY),
    (re.compile(r"(?<![A-Za-z0-9])whsec_[A-Za-z0-9]{16,}"), _KEY),
    (re.compile(r"(?<![A-Za-z0-9])(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})"), _KEY),
    (re.compile(r"(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Za-z0-9])"), _KEY),
    (re.compile(r"(?<![A-Za-z0-9])AIza[0-9A-Za-z_\-]{30,}"), _KEY),
    (re.compile(r"(?<![A-Za-z0-9])xox[abprs]-[A-Za-z0-9\-]{10,}"), _KEY),
    (re.compile(r"(?<![A-Za-z0-9])xkeysib-[A-Za-z0-9\-]{20,}"), _KEY),
    (re.compile(r"(?<![0-9])[0-9]{8,10}:AA[A-Za-z0-9_\-]{30,}"), _KEY),
    (re.compile(r"Bearer\s+[A-Za-z0-9._~+/\-]{10,}=*"), "[REDACTED_TOKEN]"),
    # name = value, name: value (a full-width colon too), "name": "value". A quoted value may hold spaces. Passwords and
    # secrets of any length; tokens and API keys from 8 characters, so "price per token: $0.30" stays readable. The
    # Chinese names: 密码 password, 口令 passphrase, 密钥 and 秘钥 secret key, 私钥 private key, 令牌 token.
    (re.compile(r"""(?i)((?:(?<![A-Za-z0-9])(?:password|passwd|pwd|secret|client[_-]?secret|secret[_-]?key)|密码|口令|密钥|秘钥|私钥)"""
                r"""["'”]?\s*[:=：]\s*)("[^"\n]*"|'[^'\n]*'|“[^”\n]*”|""" + _VALUE + r"""+)"""),
     r"\1[REDACTED]"),
    (re.compile(r"""(?i)((?:(?<![A-Za-z0-9])(?:api[_-]?key|apikey|access[_-]?token|auth[_-]?token|token)|令牌)"""
                r"""["'”]?\s*[:=：]\s*)("[^"\n]{8,}"|'[^'\n]{8,}'|""" + _VALUE + r"""{8,})"""), r"\1[REDACTED]"),
    # "数据库密码是 Abc@12345" ("the database password is ..."): 是 and 为 both mean "is". From 6 characters, so
    # "密码为 8 位" ("8 characters long") stays.
    (re.compile(r"""((?:密码|口令|密钥|秘钥|私钥|令牌)\s*[是为]\s*)(""" + _VALUE + r"""{6,})"""), r"\1[REDACTED]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[REDACTED_EMAIL]"),
    (re.compile(r"(?<![A-Za-z0-9_])\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}(?![A-Za-z0-9_])"), "[REDACTED_IP]"),
    (re.compile(r"(?<![A-Za-z0-9_:])(?:[0-9A-Fa-f]{1,4}:){7}[0-9A-Fa-f]{1,4}(?![A-Za-z0-9_:])"), "[REDACTED_IP]"),
    (re.compile(r"(?<![A-Za-z0-9_:])(?:[0-9A-Fa-f]{1,4}:){1,6}:(?:[0-9A-Fa-f]{1,4}(?::[0-9A-Fa-f]{1,4}){0,5})?"
                r"(?![A-Za-z0-9_:])"), "[REDACTED_IP]"),
    (re.compile(r"/(?:Users|home)/[^/\s]+/"), "~/"),
    (re.compile(r"(?i)(?<![A-Za-z0-9_])[A-Z]:\\Users\\[^\\\s]+\\"), r"~\\"),
]


def redact(text):
    text = str(text)
    for rx, repl in REDACT_RULES:
        text = rx.sub(repl, text)
    return text
# <<< redaction v1 <<<
