"""Vietnam mobile number format checks for the research registry."""
import re

def normalize_vn_mobile(text):
    """Accept 0XXXXXXXXX or +84XXXXXXXXX. Blank is allowed (optional field)."""
    value = re.sub(r"[\s.()-]", "", (text or "").strip())
    if not value:
        return ""
    if value.startswith("+84"):
        value = "0" + value[3:]
    elif value.startswith("84") and len(value) == 11:
        value = "0" + value[2:]
    if not re.fullmatch(r"0[35789]\d{8}", value):
        raise ValueError("Số di động Việt Nam phải gồm 10 số, bắt đầu bằng 03, 05, 07, 08 hoặc 09; có thể nhập +84.")
    return value
