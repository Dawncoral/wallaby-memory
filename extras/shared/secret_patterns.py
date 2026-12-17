# >>> secret_patterns v1 >>>  (source: extras/shared/secret_patterns.py | python3 extras/embed.py sync)
# Key shapes carry a left boundary, so words such as risk-assessment or task-scheduler stay as they are. Boundaries are
# spelled out as ASCII letters and digits, not \b or \w: in Python those count Chinese characters as word characters,
# so a key or an address written right after a Chinese word would slip past. Phone numbers, ID card numbers and bank
# card numbers are not redacted; keep them out of memory files.
_KEY = "[REDACTED_KEY]"
# A value runs to the first space, comma, semicolon, quote, Chinese character or full-width punctuation mark, so
# "password=example123，下周改" keeps "，下周改" and "密码：见 1Password" is left alone.
_VALUE = r"""[^\s,;"'“”‘’　-〿㐀-鿿豈-﫿＀-￯]"""
SECRET_RULES = [
    ("private key block", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)"), "[REDACTED_PRIVATE_KEY]"),
    ("generic API key (sk-…)", re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_\-]{16,}"), _KEY),
    ("Stripe key", re.compile(r"(?<![A-Za-z0-9])(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}"), _KEY),
    ("Stripe webhook secret", re.compile(r"(?<![A-Za-z0-9])whsec_[A-Za-z0-9]{16,}"), _KEY),
    ("GitHub token", re.compile(r"(?<![A-Za-z0-9])(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})"), _KEY),
    ("AWS access key", re.compile(r"(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Za-z0-9])"), _KEY),
    ("Google API key", re.compile(r"(?<![A-Za-z0-9])AIza[0-9A-Za-z_\-]{30,}"), _KEY),
    ("Slack token", re.compile(r"(?<![A-Za-z0-9])xox[abprs]-[A-Za-z0-9\-]{10,}"), _KEY),
    ("Brevo key", re.compile(r"(?<![A-Za-z0-9])xkeysib-[A-Za-z0-9\-]{20,}"), _KEY),
    ("Telegram bot token", re.compile(r"(?<![0-9])[0-9]{8,10}:AA[A-Za-z0-9_\-]{30,}"), _KEY),
    ("bearer token", re.compile(r"Bearer\s+[A-Za-z0-9._~+/\-]{10,}=*"), "[REDACTED_TOKEN]"),
    # name = value, name: value (a full-width colon too), "name": "value". A quoted value may hold spaces. Passwords and
    # secrets of any length; tokens and API keys from 8 characters, so "price per token: $0.30" stays readable. The
    # Chinese names: 密码 password, 口令 passphrase, 密钥 and 秘钥 secret key, 私钥 private key, 令牌 token.
    ("password written out", re.compile(r"""(?i)((?:(?<![A-Za-z0-9])(?:password|passwd|pwd|secret|client[_-]?secret|secret[_-]?key)|密码|口令|密钥|秘钥|私钥)"""
                r"""["'”]?\s*[:=：]\s*)("[^"\n]*"|'[^'\n]*'|“[^”\n]*”|""" + _VALUE + r"""+)"""),
     r"\1[REDACTED]"),
    ("token written out", re.compile(r"""(?i)((?:(?<![A-Za-z0-9])(?:api[_-]?key|apikey|access[_-]?token|auth[_-]?token|token)|令牌)"""
                r"""["'”]?\s*[:=：]\s*)("[^"\n]{8,}"|'[^'\n]{8,}'|""" + _VALUE + r"""{8,})"""), r"\1[REDACTED]"),
    # 是 and 为 both mean "is". Match a written-out value from 6 characters, so
    # "密码为 8 位" ("8 characters long") stays.
    ("password written out", re.compile(r"""((?:密码|口令|密钥|秘钥|私钥|令牌)\s*[是为]\s*)(""" + _VALUE + r"""{6,})"""), r"\1[REDACTED]"),
]

# These names identify credential files even in a project without a memory index.
_CREDENTIAL_FILE = (r"\.credentials(?:/|$)|\.env(?:\.[^/]*)?$|\.(?:netrc|pgpass|npmrc|pypirc)$"
                    r"|id_(?:rsa|dsa|ecdsa|ed25519)|[^/]*\.(?:pem|key|p12|pfx|jks|keystore|ppk)$")
SECRET_PATH_RX = re.compile(r"(?:^|/)(?:" + _CREDENTIAL_FILE + r")", re.I)
# Readers also avoid suggestive names. A file about token budgets is still readable.
SECRET_NAME_RE = re.compile(
    r"secret|credential|password|passwd|private[_-]?key|api[_-]?key|access[_-]?key"
    r"|^(?:" + _CREDENTIAL_FILE + r")"
    r"|(?:access|auth|bearer|refresh|github|gh|npm|pypi|hf|slack|bot)[_-]?tokens?\b", re.I)
# <<< secret_patterns v1 <<<
