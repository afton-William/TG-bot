import re

PHONE_REGEX = r"^\+998(9[01345789]|33|55|77|88|20|50)\d{7}$"

def is_valid_uz_phone(phone: str) -> bool:
    return bool(re.match(PHONE_REGEX, phone.strip()))
