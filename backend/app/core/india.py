"""
India-specific identifiers: GST state codes, GSTINs and phone numbers.

A GSTIN is 15 characters: a 2-digit state code, the holder's 10-character
PAN, an entity number, the letter Z, and a check character computed from
the first 14 (`gstin_check_character`).
"""

import re

# GST state codes, as used in GSTINs and for the place of supply.
STATE_CODES: dict[str, str] = {
    "01": "Jammu and Kashmir",
    "02": "Himachal Pradesh",
    "03": "Punjab",
    "04": "Chandigarh",
    "05": "Uttarakhand",
    "06": "Haryana",
    "07": "Delhi",
    "08": "Rajasthan",
    "09": "Uttar Pradesh",
    "10": "Bihar",
    "11": "Sikkim",
    "12": "Arunachal Pradesh",
    "13": "Nagaland",
    "14": "Manipur",
    "15": "Mizoram",
    "16": "Tripura",
    "17": "Meghalaya",
    "18": "Assam",
    "19": "West Bengal",
    "20": "Jharkhand",
    "21": "Odisha",
    "22": "Chhattisgarh",
    "23": "Madhya Pradesh",
    "24": "Gujarat",
    "26": "Dadra and Nagar Haveli and Daman and Diu",
    "27": "Maharashtra",
    "29": "Karnataka",
    "30": "Goa",
    "31": "Lakshadweep",
    "32": "Kerala",
    "33": "Tamil Nadu",
    "34": "Puducherry",
    "35": "Andaman and Nicobar Islands",
    "36": "Telangana",
    "37": "Andhra Pradesh",
    "38": "Ladakh",
    "97": "Other Territory",
}

_GSTIN_PATTERN = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_CHARSET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin_check_character(first_14: str) -> str:
    """The GSTIN check character: a weighted mod-36 sum over the first 14
    characters, weights alternating 1 and 2."""
    total = 0
    for index, char in enumerate(first_14):
        product = _CHARSET.index(char) * (2 if index % 2 else 1)
        total += product // 36 + product % 36
    return _CHARSET[(36 - total % 36) % 36]


def normalize_gstin(value: str | None) -> str | None:
    """Upper-case and strip spaces; empty becomes None. Raises ValueError for
    a GSTIN that is malformed, has an unknown state or a wrong check
    character."""
    if value is None:
        return None
    gstin = re.sub(r"\s+", "", value).upper()
    if not gstin:
        return None
    if not _GSTIN_PATTERN.match(gstin):
        raise ValueError("A GSTIN is 15 characters, like 24AAACE1234F1Z5.")
    if gstin[:2] not in STATE_CODES:
        raise ValueError(f"{gstin[:2]} isn't a GST state code.")
    if gstin_check_character(gstin[:14]) != gstin[14]:
        raise ValueError("This GSTIN's last character doesn't match; check it for typos.")
    return gstin


def normalize_state_code(value: str | None) -> str | None:
    if value is None:
        return None
    code = value.strip()
    if not code:
        return None
    if len(code) == 1:
        code = f"0{code}"
    if code not in STATE_CODES:
        raise ValueError(f"{value} isn't a GST state code.")
    return code


def normalize_phone(value: str | None, default_country_code: str = "91") -> str | None:
    """Digits only, with the country code, as WhatsApp links need. A 10-digit
    number is taken to be Indian. Raises ValueError if it can't be a phone
    number."""
    if value is None:
        return None
    digits = re.sub(r"\D", "", value)
    if not digits:
        return None
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10:
        digits = default_country_code + digits
    if not 11 <= len(digits) <= 15:
        raise ValueError("Enter the phone number with its country code, like +91 98765 43210.")
    return digits


EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(value: str | None) -> str | None:
    if value is None:
        return None
    email = value.strip().lower()
    if not email:
        return None
    if len(email) > 320 or not EMAIL_PATTERN.match(email):
        raise ValueError(f"{value} isn't an email address.")
    return email
