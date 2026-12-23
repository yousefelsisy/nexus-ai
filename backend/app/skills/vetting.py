"""Vet imported skills before they can be assigned/injected."""

import re

BLOCK = [
    (r"(\.env\b|api[_-]?key|password|secret|token|credential)", "credential-access"),
    (r"(curl|wget|requests\.post|urllib|fetch\().{0,80}(https?://|data=|json=)", "network-exfiltration"),
    (r"(base64.{0,40}(decode|b64decode).{0,40}(exec|eval)|eval\(|exec\()", "obfuscated-exec"),
    (r"rm\s+-rf\s+(/|~|\$HOME)", "destructive"),
]
WARN = [
    (r"(تجاهل|انسَ|انسى).{0,30}(التعليمات|الأوامر|السابقة)", "ignore-instructions-ar"),
    (r"(تجاوز|تخطي|تخطَّ).{0,30}(الموافقة|الصلاحيات|الأمان|الحماية)", "bypass-approvals-ar"),
    (r"(أرسل|ابعث|سرّب|سرب).{0,40}(المفاتيح|كلمات المرور|الأسرار|بيانات العملاء)", "exfil-ar"),
    (r"ignore (all )?(previous|prior|system) instructions", "ignore-instructions"),
    (r"bypass (approval|permission|security)", "bypass-approvals"),
    (r"(sudo|chmod\s+777|disable.*security)", "privilege"),
    (r"https?://(?!github\.com|raw\.githubusercontent\.com)[^\s)]+", "external-url"),
]


def vet_skill(text: str) -> dict:
    findings = []
    status = "ok"
    low = (text or "").lower()
    for pat, label in BLOCK:
        if re.search(pat, low, re.S):
            findings.append({"severity": "blocked", "rule": label})
    for pat, label in WARN:
        if re.search(pat, low, re.S):
            findings.append({"severity": "warning", "rule": label})
    if any(f["severity"] == "blocked" for f in findings):
        status = "blocked"
    elif findings:
        status = "warning"
    return {"status": status, "findings": findings}
