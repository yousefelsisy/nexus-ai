"""Memory Service: CRUD, access control, search, retention, and secret detection."""

import re
import unicodedata
from datetime import UTC, datetime
from uuid import uuid4

import structlog
from fastapi import HTTPException
from sqlalchemy import delete as sql_delete
from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.employee import Employee
from app.models.memory import Memory, MemoryScope, MemorySource
from app.models.task import Task

logger = structlog.get_logger()

# Secret patterns to reject on write
_KEYWORD = (
    r"(api[\s._-]?key|apikey|(?:secret|private|access)[\s_-]?key|secret|"
    r"pass\s*word|passwd|passphrase|pwd|token|"
    r"auth[_-]?token|access[_-]?token|bearer|account[_-]?key|"
    r"shared[_-]?access[_-]?key|credentials?|login\s+(?:details?|info(?:rmation)?))"
)
SECRET_PATTERNS = [
    re.compile(_KEYWORD + r"[\s=:]+[\"']?[\w\-]{12,}", re.IGNORECASE),
    # "my password is <long value>" prose form (long value avoids
    # matching "password is required ..." documentation text)
    re.compile(_KEYWORD + r"\s+(?:is|are)\s+[\"']?[\w\-]{12,}", re.IGNORECASE),
    # "credentials are admin / hunter2hunter2" / "login details:
    # user@example.com / hunter2hunter2" — a user/password pair after
    # a credentials label (cycle hunt 2026-12-30 23:33). Benign prose
    # ("credentials are required ...", "login details are in the
    # vault") has no slash pair and still passes.
    re.compile(
        r"(?:credentials?|login\s+(?:details?|info(?:rmation)?))"
        r"\s*(?:is|are|:|=)\s*[\"']?[\w.@\-]{1,64}\s*/\s*[\"']?[\w\-]{6,}",
        re.IGNORECASE,
    ),
    # Any PEM private-key header: RSA/EC/DSA/OPENSSH/PGP/ENCRYPTED/...
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY( BLOCK)?-----", re.IGNORECASE),
    # OpenAI-style keys. 20+ (not 32+) after the prefix: shorter
    # legacy/project keys slipped under both this rule and the
    # generic 32-char long-token rule (2026-12-30 19:54 sweep).
    # The word boundary keeps words ending in "sk-" (e.g. "task-…")
    # from matching.
    re.compile(r"\bsk-[a-zA-Z0-9]{20,}"),
    re.compile(r"\b(?:sk|rk)_(?:live|test)_[a-zA-Z0-9]{16,}"),  # Stripe-style
    re.compile(r"xox[baprs]-[a-zA-Z0-9\-]{10,}"),  # Slack tokens
    re.compile(r"gh[pousr]_[a-zA-Z0-9]{36,}"),  # GitHub tokens
    re.compile(r"github_pat_[a-zA-Z0-9_]{20,}"),  # GitHub fine-grained PAT
    re.compile(r"\bglpat-[a-zA-Z0-9_\-]{16,}"),  # GitLab PAT
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),  # AWS access key id
    re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"),  # Google API key
    re.compile(r"\beyJ[a-zA-Z0-9_\-]{10,}\.[a-zA-Z0-9_\-]{10,}\."),  # JWT
    # Password embedded in a URL: scheme://user:password@host, and
    # the empty-user form scheme://:password@host (Redis style).
    # The lookbehind + bounded scheme/userinfo keep this linear: the
    # unbounded form rescanned the scheme at every offset of a long
    # word-character run, so a 2 MB provider reply froze the whole
    # server for ~60 s in the auto-capture secret scan (2026-12-30
    # 10:54 sweep).
    re.compile(
        r"(?<![A-Za-z0-9+.\-])[a-zA-Z][a-zA-Z0-9+.\-]{0,31}://"
        r"[^\s/:@]{0,128}:[^\s/@]{6,512}@"
    ),
    # Sentry DSN: the key in the userinfo slot allows submitting
    # events against the project's quota.
    re.compile(r"https://[0-9a-f]{32}@[^\s/]*sentry\.io/", re.IGNORECASE),
    # HTTP Basic credentials header
    re.compile(r"authorization\s*:\s*basic\s+[a-zA-Z0-9+/=]{12,}", re.IGNORECASE),
    re.compile(r"\bpypi-[a-zA-Z0-9_\-]{16,}"),  # PyPI API token
    # Square access token (sq0atp- + 22 chars; too short for the
    # generic long-token rule) and OAuth secret.
    re.compile(r"\bsq0(?:atp|csp)-[a-zA-Z0-9_\-]{16,}"),
    # Slack incoming-webhook URL (the path itself is the credential)
    re.compile(r"hooks\.slack\.com/services/T[A-Z0-9]+/B[A-Z0-9]+/[a-zA-Z0-9]{16,}"),
    # Password as a URL query parameter (JDBC/connection strings):
    # "...?user=root&password=<value>" — shorter values count here
    # because the parameter name is unambiguous.
    re.compile(r"[?&;](?:password|passwd|pwd)=[^\s&;]{6,}", re.IGNORECASE),
    # Session cookie in a Set-Cookie header. The bounded lazy span
    # keeps many "set-cookie:" mentions on one long line linear
    # (unbounded it rescanned to end-of-line per mention).
    re.compile(
        r"set-cookie\s*:[^\n]{0,1024}?(?:session|token|auth)[\w\-]*=[\w\-]{12,}",
        re.IGNORECASE,
    ),
    # private_key / private_key_id assignment (e.g. a GCP service
    # account JSON fragment). The bare 40-hex value would otherwise
    # pass as a git-SHA-shaped reference; the label makes it a
    # credential identifier. Prose like "private key is in the
    # vault" has no [:=] assignment and still passes.
    re.compile(
        r"private[\s_-]?key(?:[\s_-]?id)?\s*[\"']?\s*[:=]\s*[\"']?[\w\-]{8,}",
        re.IGNORECASE,
    ),
    # Other GitLab token families beside glpat-: runner auth (glrt-),
    # deploy token (gldt-), SCIM (glsoat-), CI job (glcbt-), agent
    # (glagent-). The runner token found in the 2026-12-30 08:54
    # sweep was short enough to slip under the generic long-token
    # rule.
    re.compile(r"\bgl(?:rt|dt|soat|cbt|agent)-[a-zA-Z0-9_\-]{16,}"),
    # Labeled crypto recovery phrase: the label plus a run of 8+
    # short lowercase words. Prose ("the seed phrase is in the
    # vault") has no [:=] assignment and still passes.
    re.compile(
        r"(?:seed\s*phrase|mnemonic(?:\s*phrase)?|recovery\s*phrase)"
        r"\s*[:=]\s*(?:[a-z]{3,8}\s+){7,}[a-z]{3,8}",
        re.IGNORECASE,
    ),
    # Bare "pass: <value>" label (cycle hunt 2026-12-30 23:54). Only
    # the colon/equals form: "pass" is a common verb, so the prose
    # form ("the pass is valid ...") must keep passing.
    re.compile(r"\bpass\s*[:=]\s*[\"']?[\w\-]{12,}", re.IGNORECASE),
    # Arabic secret labels (cycle hunt 2026-12-30 23:54): the scan
    # only knew English labels, so «كلمة السر هي …», «كلمة المرور: …»
    # and «الباسورد …» were stored while the English forms were
    # refused. The value must contain a digit or Latin letter, so
    # benign Arabic prose («كلمة السر مطلوبة للدخول», «الباسورد عند
    # المدير») still passes; a purely Arabic-word password after the
    # label is the accepted trade-off.
    re.compile(
        r"(?:كلم[ةه]\s+(?:السر|المرور|الدخول)|الباسورد|باسورد)"
        r"(?:\s+(?:هي|هو)\s+|\s*[:\uff1a=]\s*)"
        r"[\"'«]?(?=[\w\-]*[0-9A-Za-z])[\w\-]{6,}"
    ),
    re.compile(
        r"(?:كلم[ةه]\s+(?:السر|المرور|الدخول)|الباسورد|باسورد)"
        r"\s+[\"'«]?(?=[\w\-]*[0-9A-Za-z])[\w\-]{8,}"
    ),
    # Symbol/dotted values after a label (cycle hunt 2026-12-31
    # 00:21): "password: Abc!def#12345" and "api_key:
    # abc.def.ghi.jkl" were stored because the value class was
    # [\w-] only, so each symbol broke the run below 12. A value of
    # 8+ non-space chars containing a digit or symbol after an
    # explicit label assignment counts; plain prose words after the
    # label ("password: required") still pass.
    re.compile(
        _KEYWORD
        + r"(?:\s*[:=]\s*|\s+(?:is|are)\s+)[\"']?"
        r"(?=[^\s\"']*[0-9!@#$%^&*._+\-/])[^\s\"']{8,}",
        re.IGNORECASE,
    ),
    # PIN / OTP / verification & recovery codes (same cycle): the
    # label plus a short digit/grouped code. Prose without a code
    # ("the pin is required", «كود التحقق مطلوب») still passes.
    re.compile(
        r"\b(?:pin|otp|verification\s+code|recovery\s+codes?|backup\s+codes?"
        r")\s*(?:[:=]|\s+(?:is|are)\s+)\s*[\"']?"
        r"(?:\d{4,8}|[A-Za-z0-9]{4}(?:-[A-Za-z0-9]{4}){1,3})\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bsecret\s+answer\s*(?:[:=]|\s+(?:is|are)\s+)\s*[\"']?"
        r"(?:(?=[^\s\"']*[0-9])[^\s\"']{6,}|[\w\-]{12,})",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:كود\s+التحقق|الرمز\s+السري|رمز\s+التحقق)"
        r"(?:\s+(?:هي|هو)\s+|\s*[:\uff1a=]\s*)[\"'«]?\d{4,8}\b"
    ),
    # «باسورد الحساب: …» — a qualifier word between the Arabic label
    # and the colon slipped past the label patterns above.
    re.compile(
        r"(?:الباسورد|باسورد)(?:\s+\S+)?\s*[:\uff1a=]\s*"
        r"[\"'«]?(?=[\w\-]*[0-9A-Za-z])[\w\-]{6,}"
    ),
    # Other-language / transliterated-Arabic password labels (same
    # cycle): French, Spanish, German, and Franco-Arabic spellings
    # were stored while the English/Arabic forms were refused.
    # Benign prose ("mot de passe requis…") has no assignment/value
    # shape and still passes.
    re.compile(
        r"(?:mot\s+de\s+passe|contrase(?:ñ|n)a|passwort"
        r"|kalemat\s+(?:el|al)\s+(?:ser|sirr|moroor|murur)"
        r"|el\s+password\s+beta3(?:\s+\S+){0,3}?)"
        r"(?:\s*[:=]\s*|\s+(?:is|are|hiya|huwa)\s+|\s+)"
        r"[\"']?(?=[\w\-]*[0-9A-Za-z])[\w\-]{8,}",
        re.IGNORECASE,
    ),
    # Short labeled values + more languages + code/session/wifi
    # labels (mega sweep 2026-12-31, cycle A): "password: Hunter2",
    # "passwd=abc123", "senha: ...", "пароль: ...", "totp: 123456",
    # "cvv: 123", "session_id=...", "wifi key: ..." were stored
    # because values under 8-12 chars (or unknown labels) slipped
    # every rule. An explicit assignment after a strong label is a
    # secret even when short; prose values ("password: required",
    # "password is in the vault") are stopworded/short and pass.
    re.compile(
        r"(?:pass\s*word|passwd|passphrase|pwd|api[\s._-]?key|apikey"
        r"|(?:secret|private|access)[\s_-]?key|auth[_-]?token"
        r"|access[_-]?token|account[_-]?key|shared[_-]?access[_-]?key"
        r"|senha|wachtwoord|kennwort|passwort|contrase(?:ñ|n)a|clave"
        r"|mot\s*de\s*passe|parola(?:\s+d'ordine)?|şifre|sifre"
        r"|пароль|парола|лозинка|hasło|haslo|heslo|lozinka|geslo"
        r"|jelszó|salasana|adgangskode|lösenord|passord|parolă|parola"
        r"|slaptažodis|parole|parool|contrasenya|pasahitza"
        r"|κωδικός|κωδικος|סיסמה|رمز\s+عبور|گذرواژه|पासवर्ड"
        r"|รหัสผ่าน|密码|密碼|パスワード|비밀번호|암호"
        r"|kata\s+sandi|mật\s+khẩu|mat\s+khau|পাসওয়ার্ড|پاس\s*ورڈ)"
        r"\s*(?:[:=]|->|=>|→|\s+(?:is|are|hiya|huwa|é|es|ist|est)\s+)\s*"
        r"[\"'«]?(?!(?:required|mandatory|needed|missing|changed|reset"
        r"|expired|invalid|correct|incorrect|forgotten|unknown|empty"
        r"|none|null|enabled|disabled|policy|manager|vault|stored"
        r"|hidden|redacted|placeholder|example|field|prompt|hint"
        r"|recovery|strength|length|format|rules?|check|validation"
        r"|entry|login|screen|page|form|input|box|label|text)\b)"
        r"[^\s\"'«»]{4,}",
        re.IGNORECASE,
    ),
    # Spaced-out label letters: "p a s s w o r d: Hunter2".
    re.compile(
        r"\bp\s+a\s+s\s+s\s*w\s*o\s*r\s*d\s*(?:[:=]|->|=>|→)\s*"
        r"[\"']?[^\s\"']{4,}",
        re.IGNORECASE,
    ),
    # One-time / authenticator / card codes.
    re.compile(
        r"\b(?:totp|authenticator(?:\s+code)?|2fa(?:\s+code)?"
        r"|mfa(?:\s+code)?|one[\s-]?time(?:\s+(?:code|password|pin))?"
        r"|security\s+code|cvv2?|cvc|card\s+pin|atm\s+pin"
        r"|access\s+code|login\s+code|confirmation\s+code|sms\s+code"
        r"|رمز\s+الدخول|كود\s+الدخول)"
        r"\s*(?:[:=]|->|=>|→|\s+(?:is|are)\s+)?\s*[\"']?"
        r"(?:\d{3,8}|[A-Za-z0-9]{4}(?:-[A-Za-z0-9]{4}){1,3})\b",
        re.IGNORECASE,
    ),
    # Session identifiers / cookies.
    re.compile(
        r"\b(?:session[_-]?id|sessionid|connect\.sid|phpsessid"
        r"|jsessionid|auth[_-]?cookie|session[_-]?cookie"
        r"|csrf[_-]?token|xsrf[_-]?token)"
        r"\s*[:=]\s*[\"']?[^\s\"';,]{4,}",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:cookie|session)\s*[:=]\s*[\"']?"
        r"(?=[^\s\"';,]*\d)[^\s\"';,]{6,}",
        re.IGNORECASE,
    ),
    # Wi-Fi / network keys ("wifi key: ...", "network key: ...",
    # "wpa psk: ..."); a bare "network: office" still passes.
    re.compile(
        r"\b(?:wi-?fi|wlan|network|router|ssid|wpa2?|wpa3)"
        r"(?:\s+(?:password|passphrase|key|psk))?"
        r"\s*(?:[:=]|->|=>|→)\s*[\"']?"
        r"(?=[^\s\"']*\d)[^\s\"']{4,}",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:wi-?fi|wlan|network|router|wpa2?|wpa3)"
        r"\s+(?:password|passphrase|key|psk)"
        r"\s*(?:[:=]|->|=>|→|\s+(?:is|are)\s+)\s*[\"']?[^\s\"']{4,}",
        re.IGNORECASE,
    ),
    re.compile(r"\bpsk\s*[:=]\s*[\"']?[^\s\"']{4,}", re.IGNORECASE),
    # Quoted / JSON-style labels (mega sweep 2026-12-31, cycle B):
    # "'password': 'hunter2'" and '{"client_secret": "abc123"}'
    # slipped every rule because the quote sat between label and
    # colon. The quoted value is unambiguous, so even a short one
    # counts; stopword values still pass.
    re.compile(
        r"[\"'](?:pass\s*word|passwd|passphrase|pwd|pass|secret|token"
        r"|api[\s._-]?key|apikey|client[\s_-]?secret"
        r"|consumer[\s_-]?secret|auth[_-]?token|access[_-]?token"
        r"|refresh[_-]?token|private[\s_-]?key)[\"']\s*[:=]\s*"
        r"[\"'](?!(?:required|mandatory|needed|missing|changed|reset"
        r"|expired|invalid|unknown|empty|none|null|redacted"
        r"|placeholder|example)[\"'])[^\"'\s]{4,}[\"']",
        re.IGNORECASE,
    ),
    # Short values after ambiguous labels (same cycle): "pass:
    # hunter2", "secret: hunter2", "token: hunter2" were stored
    # (only 12+ char values counted). These labels have benign
    # prose uses ("secret: recipe", "token: expired"), so a short
    # value must carry a digit or symbol; client_secret and kin
    # are unambiguous and any 4+ value counts.
    re.compile(
        r"\b(?:pass|secret|token)\s*(?:[:=]|->|=>|→)\s*[\"'«]?"
        r"(?!(?:required|mandatory|needed|missing|changed|reset"
        r"|expired|invalid|correct|incorrect|forgotten|unknown|empty"
        r"|none|null|enabled|disabled|policy|manager|vault|stored"
        r"|hidden|redacted|placeholder|example|field|prompt|hint"
        r"|recovery|strength|length|format|rules?|check|validation"
        r"|entry|login|screen|page|form|input|box|label|text)\b)"
        r"(?=[^\s\"'«»]*[0-9!@#$%^&*._+\-/])[^\s\"'«»]{4,}",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:client[\s_-]?secret|consumer[\s_-]?secret"
        r"|app[\s_-]?secret|webhook[\s_-]?secret|signing[\s_-]?secret"
        r"|encryption[\s_-]?key|master[\s_-]?key|seed[\s_-]?key)"
        r"\s*(?:[:=]|->|=>|→|\s+(?:is|are)\s+)\s*[\"'«]?"
        r"(?!(?:required|mandatory|needed|missing|changed|reset"
        r"|expired|invalid|unknown|empty|none|null|redacted"
        r"|placeholder|example)\b)[^\s\"'«»]{4,}",
        re.IGNORECASE,
    ),
    # Arabic label with no separator at all (same cycle): the
    # Arabic password label glued to a Latin value — the Latin/digit value
    # glued straight onto the label. Benign Arabic prose always
    # has a space or an Arabic word after the label, so this
    # cannot false-positive on it.
    re.compile(
        r"(?:كلم[ةه]\s+(?:السر|المرور|الدخول)|الباسورد|باسورد)"
        r"(?:\s+(?:هي|هو))?(?=[A-Za-z0-9])"
        r"(?=[\w\-]*[0-9A-Za-z])[\w\-]{6,}"
    ),
    # Entry/access codes (mega sweep 2026-12-31, cycle C):
    # "passcode: 1234", "door code: 1234", «الرقم السري: 1234»
    # were stored. A code label plus a digit/grouped value is a
    # credential; prose without a value still passes.
    re.compile(
        r"\b(?:passcode|pass\s+code|door\s+code|alarm\s+code|gate\s+code"
        r"|entry\s+code|unlock\s+code|key\s+code|access\s+code"
        r"|safe\s+combination|combination)"
        r"\s*(?:[:=]|->|=>|→|\s+(?:is|are)\s+)\s*[\"'«]?"
        r"(?:\d{3,8}|\d{2,4}(?:-\d{2,4}){1,3}"
        r"|(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{4,})"
        r"(?=[\s\"'«».,;]|$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:الرقم\s+السري|رمز\s+الدخول|كود\s+الدخول|رمز\s+الباب)"
        r"(?:\s+(?:هي|هو)\s+|\s*[:\uff1a=]\s*)[\"'«]?\d{3,8}\b"
    ),
    # Bank identifiers with their labels (same cycle): account /
    # routing / sort-code numbers. Prose ("account number is
    # required") has no digit run and passes.
    re.compile(
        r"\b(?:account\s+(?:number|no\.?|#)|routing\s+(?:number|no\.?)"
        r"|sort\s+code|iban)\s*(?:[:=]|->|=>|→|\s+(?:is|are)\s+)\s*"
        r"[\"'«]?(?:\d[\d\s\-]{5,}\d|[A-Za-z]{2}\d{2}[\w\s\-]{8,})",
        re.IGNORECASE,
    ),
    # Short bearer tokens (same cycle): "Authorization: Bearer
    # abc123xyz" slipped because only Basic auth and 12+ char
    # keyword values counted.
    re.compile(
        r"\bauthorization\s*:\s*bearer\s+[A-Za-z0-9._\-]{6,}",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bbearer\s+(?=[A-Za-z0-9._\-]*\d)[A-Za-z0-9._\-]{8,}",
        re.IGNORECASE,
    ),
    # License / activation / recovery / product / serial /
    # redemption / gift-card keys (mega sweep 2026-12-31, cycle D):
    # short labeled keys ("license key: AB12-CD34", "recovery key:
    # ABCD-1234", «مفتاح الترخيص: …») were stored. The value must
    # carry a digit or a grouped shape, so prose ("license key is
    # required", "recovery key is in the vault") still passes.
    # Coupon/promo codes are deliberately not blocked: they are
    # meant to be shared.
    re.compile(
        r"\b(?:license|licence|activation|recovery|product|serial"
        r"|redemption|gift[\s-]?card|registration)"
        r"(?:\s+(?:key|code|number|no\.?))?\s*(?:[:=]|->|=>|\u2192|\s+(?:is|are)\s+)\s*"
        r"[\"'\u00ab]?(?=[A-Za-z0-9\-]*\d)[A-Za-z0-9]{3,}"
        r"(?:-[A-Za-z0-9]{3,})*\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:\u0645\u0641\u062a\u0627\u062d\s+(?:\u0627\u0644\u062a\u0631\u062e\u064a\u0635|\u0627\u0644\u0627\u0633\u062a\u0631\u062f\u0627\u062f|\u0627\u0644\u062a\u0641\u0639\u064a\u0644)"
        r"|\u0643\u0648\u062f\s+(?:\u0627\u0644\u0627\u0633\u062a\u0631\u062f\u0627\u062f|\u0627\u0644\u062a\u0641\u0639\u064a\u0644|\u0627\u0644\u062a\u0631\u062e\u064a\u0635))"
        r"(?:\s+(?:\u0647\u064a|\u0647\u0648)\s+|\s*[:\uff1a=]\s*)"
        r"[\"'\u00ab]?(?=[A-Za-z0-9\-]*\d)[A-Za-z0-9]{3,}"
        r"(?:-[A-Za-z0-9]{3,})*\b"
    ),
    # Identity documents, bank account, signing key, Docker PAT
    # and leetspeak password labels (mega sweep 2026-12-31,
    # cycle E): "ssn: 123-45-6789", "passport: A1234567",
    # the Arabic national-id label, "tax id: ...",
    # "bank account: 123456789", "signing key: ...",
    # "dckr_pat_..." and "p@ssw0rd: ..." were all stored. The
    # identity/bank values must carry a digit, so prose
    # ("passport is required for travel", "bank account is
    # required", "signing key is in the vault") still passes.
    re.compile(
        r"\b(?:ssn|social\s+security(?:\s+(?:number|no\.?))?"
        r"|passport(?:\s+(?:number|no\.?|#))?"
        r"|tax\s+(?:id|identification(?:\s+number)?)"
        r"|national\s+(?:id|identification)(?:\s+(?:number|no\.?))?"
        r"|driver'?s?\s+licen[cs]e(?:\s+(?:number|no\.?))?)"
        r"\s*(?:[:=]|->|=>|\u2192|\s+(?:is|are)\s+)\s*[\"'\u00ab]?"
        r"(?=[A-Za-z0-9\-]*\d)[A-Za-z0-9][A-Za-z0-9\-]{4,}\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:\u0627\u0644\u0631\u0642\u0645\s+\u0627\u0644\u0642\u0648\u0645\u064a|\u0631\u0642\u0645\s+\u0642\u0648\u0645\u064a"
        r"|\u0628\u0637\u0627\u0642\u0629\s+\u0627\u0644\u0631\u0642\u0645\u064a?\s+\u0627\u0644\u0642\u0648\u0645\u064a"
        r"|\u0631\u0642\u0645\s+\u062c\u0648\u0627\u0632\s+\u0627\u0644\u0633\u0641\u0631|\u062c\u0648\u0627\u0632\s+\u0627\u0644\u0633\u0641\u0631)"
        r"(?:\s+(?:\u0647\u064a|\u0647\u0648)\s+|\s*[:\uff1a=]\s*)[\"'\u00ab]?"
        r"(?=[A-Za-z0-9\-]*\d)[A-Za-z0-9][A-Za-z0-9\-]{4,}\b"
    ),
    re.compile(
        r"\bbank\s+account(?:\s+(?:number|no\.?|#))?"
        r"\s*(?:[:=]|->|=>|\u2192|\s+(?:is|are)\s+)\s*"
        r"[\"'\u00ab]?(?:\d[\d\s\-]{5,}\d|[A-Za-z]{2}\d{2}[\w\s\-]{8,})",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bsigning[\s_-]?key\s*(?:[:=]|->|=>|\u2192|\s+(?:is|are)\s+)\s*"
        r"[\"'\u00ab]?(?!(?:required|mandatory|needed|missing|changed|reset"
        r"|expired|invalid|unknown|empty|none|null|redacted"
        r"|placeholder|example|vault|stored|hidden)\b)[^\s\"'\u00ab\u00bb]{4,}",
        re.IGNORECASE,
    ),
    re.compile(r"\bdckr_pat_[A-Za-z0-9_\-]{8,}"),  # Docker Hub PAT
    # Leetspeak password label: p@ssw0rd / p455w0rd / passw0rd /
    # pa55word with an assignment or "is".
    re.compile(
        r"\bp(?:@|4|a)(?:s|5|\$){2}w(?:o|0)rd"
        r"\s*(?:[:=]|->|=>|\u2192|\s+(?:is|are)\s+)\s*"
        r"[\"'\u00ab]?(?!(?:required|mandatory|needed|missing|changed|reset"
        r"|expired|invalid|correct|incorrect|forgotten|unknown|empty"
        r"|none|null|enabled|disabled|policy|manager|vault|stored"
        r"|hidden|redacted|placeholder|example|field|prompt|hint"
        r"|recovery|strength|length|format|rules?|check|validation"
        r"|entry|login|screen|page|form|input|box|label|text)\b)"
        r"[^\s\"'\u00ab\u00bb]{4,}",
        re.IGNORECASE,
    ),
    # sshpass with an inline password and htpasswd/crypt password
    # hashes (real-use sweep 2026-12-31 05:54 backend): both were
    # stored verbatim. "sshpass is a tool" (no -p value) and prose
    # about htpasswd files still pass.
    re.compile(r"\bsshpass\s+-p\s*[^\s]{4,}"),
    re.compile(
        r"\$(?:apr1|1|5|6|7|y)\$(?:rounds=\d+\$)?[./0-9A-Za-z]{1,16}\$[./0-9A-Za-z]{10,}"
        r"|\{SHA\}[A-Za-z0-9+/=]{20,}"
    ),
]

# Arabic diacritics (tashkeel) and tatweel: «كلمة السرّ» / «كلمةـ
# السر» must scan like the plain spelling, so they are stripped
# before matching (cycle hunt 2026-12-31 00:21).
_ARABIC_MARKS = re.compile(r"[ً-ٰٟـ]")

_IBAN = re.compile(
    r"\b[A-Za-z]{2}\d{2}(?:[ ]?[A-Za-z0-9]{4}){2,7}(?:[ ]?[A-Za-z0-9]{1,3})?\b"
)
# AWS secret access key shape: exactly 40 base64-ish chars including a
# "/" or "+", mixed case. The lookarounds keep it from
# matching a slice of a longer token or a URL path segment.
_AWS_SECRET = re.compile(r"(?<![A-Za-z0-9/+=])[A-Za-z0-9/+=]{40}(?![A-Za-z0-9/+=])")


def _iban_ok(candidate: str) -> bool:
    compact = candidate.replace(" ", "").upper()
    if not (15 <= len(compact) <= 34):
        return False
    rearranged = compact[4:] + compact[:4]
    numeric = "".join(
        ch if ch.isdigit() else str(ord(ch) - 55) for ch in rearranged
    )
    return int(numeric) % 97 == 1

_GENERIC_LONG = re.compile(r"[a-zA-Z0-9_\-]{32,}")
_UUID = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
# Lowercase hyphenated slug / filename stem, e.g.
# "quarterly-business-review-presentation-final-v2" — words, not a token.
_SLUG = re.compile(r"^[a-z]+(?:-[a-z]+)+(?:-[a-z]?\d{1,3})?$")
_CARD = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")


def _luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
    return total % 10 == 0


_ZERO_WIDTH = re.compile(
    "[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]"
)
_ARABIC_INDIC_DIGITS = str.maketrans(
    "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"
)


def _normalize_for_scan(text: str) -> str:
    """Fold lookalike spellings so labels cannot hide behind them:
    fullwidth letters/colons (NFKC), zero-width/bidi characters
    inside a label, Arabic-Indic digits in a code, and Arabic
    diacritics/tatweel (mega sweep 2026-12-31, cycle A)."""
    text = unicodedata.normalize("NFKC", text)
    # Markdown emphasis around a label ("**password:** hunter2")
    # must scan like the plain label (cycle C).
    text = text.replace("**", "").replace("__", "")
    text = _ZERO_WIDTH.sub("", text)
    text = text.translate(_ARABIC_INDIC_DIGITS)
    return _ARABIC_MARKS.sub("", text)


def contains_secret(text: str) -> bool:
    """Check if text contains potential secrets."""
    text = _normalize_for_scan(text)
    if any(pattern.search(text) for pattern in SECRET_PATTERNS):
        return True
    # Payment-card numbers (Luhn-valid, so order/phone numbers pass).
    for match in _CARD.finditer(text):
        digits = re.sub(r"\D", "", match.group())
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            return True
    # IBANs (mod-97 valid, so lookalike references pass).
    if any(_iban_ok(m.group()) for m in _IBAN.finditer(text)):
        return True
    # AWS-secret-shaped standalone tokens.
    for match in _AWS_SECRET.finditer(text):
        candidate = match.group()
        if (
            ("/" in candidate or "+" in candidate)
            and any(ch.isupper() for ch in candidate)
            and any(ch.islower() for ch in candidate)
        ):
            return True
    # Generic long token-like strings, minus UUIDs, word slugs and
    # 40-char hex digests (git commit SHAs are references, not
    # credentials; longer hex such as 64-char private keys still
    # counts).
    for match in _GENERIC_LONG.finditer(text):
        candidate = match.group()
        if _UUID.match(candidate) or _SLUG.match(candidate):
            continue
        if len(candidate) == 40 and all(
            ch in "0123456789abcdefABCDEF" for ch in candidate
        ):
            continue
        # A hex digest explicitly labeled as a checksum (release
        # SHA256SUMS, file md5) is a reference, not a credential;
        # the same 64-hex unlabeled still counts (private keys).
        if len(candidate) in (32, 64) and all(
            ch in "0123456789abcdefABCDEF" for ch in candidate
        ):
            prefix = text[max(0, match.start() - 24) : match.start()].lower()
            if re.search(
                r"(sha-?256|sha-?1|md5|checksum|digest)[\s:=]{0,4}$", prefix
            ):
                continue
        return True
    return False


class MemoryService:
    """Service for memory operations with access control."""

    @staticmethod
    async def create_memory(
        session: AsyncSession,
        owner_user_id: str,
        title: str,
        content: str,
        scope: str,
        company_id: str | None = None,
        employee_id: str | None = None,
        task_id: str | None = None,
        pinned: bool = False,
        expires_at: datetime | None = None,
        source: str = MemorySource.MANUAL.value,
    ) -> Memory:
        """Create a new memory with access validation."""
        # Validate scope
        try:
            memory_scope = MemoryScope(scope)
        except ValueError:
            raise HTTPException(400, f"Invalid scope: {scope}") from None

        # Secret detection
        if contains_secret(title) or contains_secret(content):
            raise HTTPException(400, "Content appears to contain secrets. Memory creation rejected.")

        # Validate scope-specific requirements FIRST (before access validation)
        if memory_scope == MemoryScope.COMPANY and not company_id:
            raise HTTPException(400, "company_id required for company scope")
        if memory_scope == MemoryScope.EMPLOYEE and not employee_id:
            raise HTTPException(400, "employee_id required for employee scope")
        if memory_scope == MemoryScope.TASK and not task_id:
            raise HTTPException(400, "task_id required for task scope")
        if memory_scope == MemoryScope.USER:
            # User scope: no company/employee/task required
            pass

        memory = Memory(
            id=str(uuid4()),
            owner_user_id=owner_user_id,
            company_id=company_id,
            employee_id=employee_id,
            task_id=task_id,
            scope=scope,
            title=title,
            content=content,
            pinned=pinned,
            archived=False,
            expires_at=(
                expires_at.astimezone(UTC).replace(tzinfo=None)
                if expires_at is not None and expires_at.tzinfo is not None
                else expires_at
            ),
            source=source,
        )
        session.add(memory)
        await session.flush()
        await session.refresh(memory)
        return memory

    @staticmethod
    async def get_memory(
        session: AsyncSession,
        memory_id: str,
        user_id: str,
    ) -> Memory | None:
        """Get a memory by ID with access check."""
        stmt = select(Memory).where(Memory.id == memory_id)
        result = await session.execute(stmt)
        memory = result.scalar_one_or_none()

        if not memory:
            return None

        # Access check
        if not await MemoryService._can_read_memory(session, memory, user_id):
            raise HTTPException(403, "Not authorized to read this memory")

        return memory

    @staticmethod
    async def _can_read_memory(session: AsyncSession, memory: Memory, user_id: str) -> bool:
        """Check if user can read a memory.

        - Company scope: any member (viewer+) of the company
        - Employee scope: any member (viewer+) of the employee's company
        - Task scope: any member (viewer+) of the task's company
        - User scope: only the owning user
        """
        # Owner can always read
        if memory.owner_user_id == user_id:
            return True

        if memory.scope == MemoryScope.COMPANY:
            # Company members (viewer+) can read
            if memory.company_id:
                from app.collab.permissions import CompanyRole, get_user_role_in_company

                role = await get_user_role_in_company(session, memory.company_id, user_id)
                return role is not None and role in (
                    CompanyRole.VIEWER,
                    CompanyRole.MEMBER,
                    CompanyRole.ADMIN,
                    CompanyRole.OWNER,
                )

        elif memory.scope == MemoryScope.EMPLOYEE:
            # Employee's company members (viewer+) can read
            if memory.employee_id:
                stmt = select(Employee).options(selectinload(Employee.company)).where(Employee.id == memory.employee_id)
                result = await session.execute(stmt)
                employee = result.scalar_one_or_none()
                if employee and employee.company:
                    from app.collab.permissions import CompanyRole, get_user_role_in_company

                    role = await get_user_role_in_company(session, employee.company.id, user_id)
                    return role is not None and role in (
                        CompanyRole.VIEWER,
                        CompanyRole.MEMBER,
                        CompanyRole.ADMIN,
                        CompanyRole.OWNER,
                    )

        elif memory.scope == MemoryScope.TASK:
            # Task's company members (viewer+) can read
            if memory.task_id:
                stmt = select(Task).options(selectinload(Task.company)).where(Task.id == memory.task_id)
                result = await session.execute(stmt)
                task = result.scalar_one_or_none()
                if task and task.company:
                    from app.collab.permissions import CompanyRole, get_user_role_in_company

                    role = await get_user_role_in_company(session, task.company.id, user_id)
                    return role is not None and role in (
                        CompanyRole.VIEWER,
                        CompanyRole.MEMBER,
                        CompanyRole.ADMIN,
                        CompanyRole.OWNER,
                    )

        elif memory.scope == MemoryScope.USER:
            # User scope: only the owning user
            return memory.owner_user_id == user_id

        return False

    @staticmethod
    async def list_memories(
        session: AsyncSession,
        user_id: str,
        scope: str | None = None,
        company_id: str | None = None,
        employee_id: str | None = None,
        task_id: str | None = None,
        include_archived: bool = False,
        pinned_only: bool = False,
    ) -> list[Memory]:
        """List memories accessible to user with filters."""
        # Build query based on filters
        stmt = select(Memory)

        if company_id:
            stmt = stmt.where(Memory.company_id == company_id)
        elif not employee_id and not task_id:
            # Scoped employee/task memories belong to the company, not
            # to whoever created them: filtering by owner here hid
            # them from injection when another member ran the task.
            # _can_read_memory below still enforces access.
            stmt = stmt.where(Memory.owner_user_id == user_id)

        if employee_id:
            stmt = stmt.where(Memory.employee_id == employee_id)

        if task_id:
            stmt = stmt.where(Memory.task_id == task_id)

        if scope:
            stmt = stmt.where(Memory.scope == scope)

        if not include_archived:
            stmt = stmt.where(Memory.archived == False)
            # Expired memories are dead even before retention runs.
            stmt = stmt.where(
                or_(Memory.expires_at.is_(None), Memory.expires_at >= datetime.now(UTC).replace(tzinfo=None))
            )

        if pinned_only:
            stmt = stmt.where(Memory.pinned == True)

        stmt = stmt.order_by(Memory.pinned.desc(), Memory.updated_at.desc())
        result = await session.execute(stmt)
        memories = result.scalars().all()

        # Filter by access (read check)
        accessible = []
        for mem in memories:
            if await MemoryService._can_read_memory(session, mem, user_id):
                accessible.append(mem)

        return accessible

    @staticmethod
    async def update_memory(
        session: AsyncSession,
        memory_id: str,
        user_id: str,
        title: str | None = None,
        content: str | None = None,
        pinned: bool | None = None,
        archived: bool | None = None,
        expires_at: datetime | None = None,
        clear_expires_at: bool = False,
    ) -> Memory:
        """Update a memory with access check."""
        memory = await MemoryService.get_memory(session, memory_id, user_id)
        if not memory:
            raise HTTPException(404, "Memory not found")

        # Write access check:
        # - Company/Employee/Task scope: member+ of the company
        # - User scope: only the owner
        can_update = False
        if memory.scope == MemoryScope.USER.value:
            can_update = memory.owner_user_id == user_id
        else:
            # For company-scoped memories, need member+ role in the company
            if memory.company_id:
                from app.collab.permissions import CompanyRole, get_user_role_in_company

                role = await get_user_role_in_company(session, memory.company_id, user_id)
                can_update = role in (CompanyRole.MEMBER, CompanyRole.ADMIN, CompanyRole.OWNER)
            elif memory.employee_id:
                stmt = select(Employee).options(selectinload(Employee.company)).where(Employee.id == memory.employee_id)
                result = await session.execute(stmt)
                employee = result.scalar_one_or_none()
                if employee and employee.company:
                    from app.collab.permissions import CompanyRole, get_user_role_in_company

                    role = await get_user_role_in_company(session, employee.company.id, user_id)
                    can_update = role in (CompanyRole.MEMBER, CompanyRole.ADMIN, CompanyRole.OWNER)
            elif memory.task_id:
                stmt = select(Task).options(selectinload(Task.company)).where(Task.id == memory.task_id)
                result = await session.execute(stmt)
                task = result.scalar_one_or_none()
                if task and task.company:
                    from app.collab.permissions import CompanyRole, get_user_role_in_company

                    role = await get_user_role_in_company(session, task.company.id, user_id)
                    can_update = role in (CompanyRole.MEMBER, CompanyRole.ADMIN, CompanyRole.OWNER)

        if not can_update:
            raise HTTPException(403, "Not authorized to update this memory")

        # Secret detection on update
        if title and contains_secret(title):
            raise HTTPException(400, "Title appears to contain secrets")
        if content and contains_secret(content):
            raise HTTPException(400, "Content appears to contain secrets")

        if title is not None:
            memory.title = title
        if content is not None:
            memory.content = content
        if pinned is not None:
            memory.pinned = pinned
        if archived is not None:
            memory.archived = archived
        if clear_expires_at:
            memory.expires_at = None
        elif expires_at is not None:
            memory.expires_at = (
                expires_at.astimezone(UTC).replace(tzinfo=None)
                if expires_at.tzinfo is not None
                else expires_at
            )

        memory.updated_at = datetime.now(UTC).replace(tzinfo=None)
        session.add(memory)
        await session.flush()
        await session.refresh(memory)
        return memory

    @staticmethod
    async def delete_memory(
        session: AsyncSession,
        memory_id: str,
        user_id: str,
    ) -> bool:
        """Delete a memory with access check."""
        memory = await MemoryService.get_memory(session, memory_id, user_id)
        if not memory:
            raise HTTPException(404, "Memory not found")

        # Write access check (same as update)
        can_delete = False
        if memory.scope == MemoryScope.USER.value:
            can_delete = memory.owner_user_id == user_id
        else:
            if memory.company_id:
                from app.collab.permissions import CompanyRole, get_user_role_in_company

                role = await get_user_role_in_company(session, memory.company_id, user_id)
                can_delete = role in (CompanyRole.MEMBER, CompanyRole.ADMIN, CompanyRole.OWNER)
            elif memory.employee_id:
                stmt = select(Employee).options(selectinload(Employee.company)).where(Employee.id == memory.employee_id)
                result = await session.execute(stmt)
                employee = result.scalar_one_or_none()
                if employee and employee.company:
                    from app.collab.permissions import CompanyRole, get_user_role_in_company

                    role = await get_user_role_in_company(session, employee.company.id, user_id)
                    can_delete = role in (CompanyRole.MEMBER, CompanyRole.ADMIN, CompanyRole.OWNER)
            elif memory.task_id:
                stmt = select(Task).options(selectinload(Task.company)).where(Task.id == memory.task_id)
                result = await session.execute(stmt)
                task = result.scalar_one_or_none()
                if task and task.company:
                    from app.collab.permissions import CompanyRole, get_user_role_in_company

                    role = await get_user_role_in_company(session, task.company.id, user_id)
                    can_delete = role in (CompanyRole.MEMBER, CompanyRole.ADMIN, CompanyRole.OWNER)

        if not can_delete:
            raise HTTPException(403, "Not authorized to delete this memory")

        result = await session.execute(sql_delete(Memory).where(Memory.id == memory.id))
        if result.rowcount != 1:
            raise HTTPException(404, "Memory not found")
        await session.flush()
        return True

    @staticmethod
    async def pin_memory(
        session: AsyncSession,
        memory_id: str,
        user_id: str,
        pinned: bool = True,
    ) -> Memory:
        """Pin or unpin a memory."""
        return await MemoryService.update_memory(session, memory_id, user_id, pinned=pinned)

    @staticmethod
    async def search_memories(
        session: AsyncSession,
        user_id: str,
        query: str,
        scope: str | None = None,
        company_id: str | None = None,
        employee_id: str | None = None,
        limit: int = 20,
    ) -> list[Memory]:
        """Search memories using FTS5 (bm25 ranked), then verify access."""
        # Quote each term so user input cannot break FTS5 syntax.
        terms = [t.replace('"', '""') for t in query.split() if t.strip()]
        if terms:
            fts_match = " ".join(f'"{t}"' for t in terms)
            try:
                rows = await session.execute(
                    text(
                        """
                        SELECT memory_id FROM memories_fts
                        WHERE memories_fts MATCH :q
                        ORDER BY bm25(memories_fts)
                        LIMIT :limit
                        """
                    ),
                    {"q": fts_match, "limit": limit * 4},
                )
                ids = [r[0] for r in rows]
            except Exception:
                ids = []
            if ids:
                stmt = select(Memory).where(
                    Memory.id.in_(ids),
                    Memory.archived == False,
                    or_(
                        Memory.expires_at.is_(None),
                        Memory.expires_at >= datetime.now(UTC).replace(tzinfo=None),
                    ),
                )
                if scope:
                    stmt = stmt.where(Memory.scope == scope)
                if company_id:
                    stmt = stmt.where(Memory.company_id == company_id)
                if employee_id:
                    stmt = stmt.where(Memory.employee_id == employee_id)
                result = await session.execute(stmt)
                by_id = {m.id: m for m in result.scalars().all()}
                accessible = []
                for mid in ids:  # preserve bm25 ranking
                    mem = by_id.get(mid)
                    if mem and await MemoryService._can_read_memory(session, mem, user_id):
                        accessible.append(mem)
                    if len(accessible) >= limit:
                        break
                return accessible

        # Fallback: LIKE-based search
        _like = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = select(Memory).where(
            or_(
                Memory.title.ilike(_like, escape="\\"),
                Memory.content.ilike(_like, escape="\\"),
            )
        )

        if scope:
            stmt = stmt.where(Memory.scope == scope)
        if company_id:
            stmt = stmt.where(Memory.company_id == company_id)
        if employee_id:
            stmt = stmt.where(Memory.employee_id == employee_id)

        stmt = (
            stmt.where(
                Memory.archived == False,
                or_(
                    Memory.expires_at.is_(None),
                    Memory.expires_at >= datetime.now(UTC).replace(tzinfo=None),
                ),
            )
            .order_by(Memory.pinned.desc(), Memory.updated_at.desc())
            .limit(limit * 4)
        )

        result = await session.execute(stmt)
        memories = result.scalars().all()

        # Filter by access
        accessible = []
        for mem in memories:
            if await MemoryService._can_read_memory(session, mem, user_id):
                accessible.append(mem)
            if len(accessible) >= limit:
                break

        return accessible

    @staticmethod
    async def run_retention(
        session: AsyncSession,
        user_id: str,
        company_id: str | None = None,
        policy: str = "archive",  # "archive" or "delete"
    ) -> int:
        """Run retention purge: archive or delete expired memories."""
        stmt = select(Memory).where(
            Memory.expires_at.is_not(None),
            Memory.expires_at < datetime.now(UTC).replace(tzinfo=None),
            Memory.archived == False,
        )

        if company_id:
            # Verify user has admin+ access to the company
            from app.collab.permissions import CompanyRole, get_user_role_in_company

            role = await get_user_role_in_company(session, company_id, user_id)
            if role not in (CompanyRole.ADMIN, CompanyRole.OWNER):
                raise HTTPException(403, "Not authorized for this company")
            stmt = stmt.where(Memory.company_id == company_id)
        else:
            stmt = stmt.where(Memory.owner_user_id == user_id)

        # Archived-company freeze: retention without company_id
        # filters by owner only, so it deleted/archived expired
        # memories inside a frozen company (mega sweep 2026-12-31,
        # cycle A). Exclude anything belonging to an archived
        # company, directly or via its employee/task.
        from sqlalchemy import not_ as _not

        from app.models.company import Company as _Company

        _archived_ids = select(_Company.id).where(
            _Company.status == "archived"
        )
        stmt = stmt.where(
            _not(Memory.company_id.in_(_archived_ids)),
            _not(
                Memory.employee_id.in_(
                    select(Employee.id).where(
                        Employee.company_id.in_(_archived_ids)
                    )
                )
            ),
            _not(
                Memory.task_id.in_(
                    select(Task.id).where(
                        Task.company_id.in_(_archived_ids)
                    )
                )
            ),
        )

        result = await session.execute(stmt)
        expired_memories = result.scalars().all()

        count = 0
        for mem in expired_memories:
            if policy == "delete":
                await session.delete(mem)
            else:
                mem.archived = True
                mem.updated_at = datetime.now(UTC).replace(tzinfo=None)
                session.add(mem)
            count += 1

        await session.flush()
        return count


# Import for fallback search
