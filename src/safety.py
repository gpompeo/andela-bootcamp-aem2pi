import re, json, os
from hashlib import sha256
from typing import Dict

# ============================================================================
# SAFEGUARDS FOR PII DETECTION & MASKING
# ============================================================================

EMAIL   = re.compile(r"\b[\w\.-]+@[\w\.-]+\.\w{2,}\b")

PHONE   = re.compile(r"\b\+?\d[\d\-\s]{7,}\d\b")

IPV4    = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")

SSN_LIKE= re.compile(r"\b\d{3}-?\d{2}-?\d{4}\b")

CARD    = re.compile(r"\b(?:\d[ -]*?){13,19}\b")  # naive; refine with Luhn

NAME_HINT = re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2})\b")

def luhn_ok(s: str) -> bool:

   digits = [int(c) for c in re.sub(r"\D","", s)]

   if len(digits) < 13: return False

   checksum = 0

   parity = len(digits) % 2

   for i, d in enumerate(digits):

       if i % 2 == parity:

           d = d * 2

           if d > 9: d -= 9

       checksum += d

   return checksum % 10 == 0

def mask_preserve_tail(s: str, k: int = 2, fill: str = "•") -> str:

   body, tail = s[:-k], s[-k:]

   return fill*len(body) + tail if k < len(s) else fill*len(s)

def redact_pii(text: str) -> str:

   text = EMAIL.sub(lambda m: mask_preserve_tail(m.group(), 6), text)

   text = PHONE.sub(lambda m: mask_preserve_tail(m.group(), 4), text)

   text = IPV4.sub("[redacted-ip]", text)

   text = SSN_LIKE.sub(lambda m: mask_preserve_tail(m.group()), text)

   def card_sub(m):

       raw = m.group()

       return mask_preserve_tail(re.sub(r"\D","", raw), 4) if luhn_ok(raw) else raw

   text = CARD.sub(card_sub, text)

   return text


def privacy_preprocess(user_text: str) -> str:

   # Ingress: mask before prompt construction

   return redact_pii(user_text)

def privacy_postprocess(model_output: str) -> Dict[str, str]:

   masked = redact_pii(model_output)

   severe = any(tag in masked for tag in ("[redacted-email]","[redacted-phone]","[redacted-ip]"))

   if severe:

       return {"action": "allow-masked", "text": masked, "severity": "medium"}

   # If a card-like passes through unmasked, block

   if CARD.search(model_output) and luhn_ok(CARD.search(model_output).group()):

       return {"action": "block", "reason": "payment-identifier"}

   return {"action": "allow", "text": masked}