def rapikan(nomor: str) -> str:
    digits = "".join(c for c in nomor if c.isdigit()).lstrip("0")
    return "+62 " + digits
