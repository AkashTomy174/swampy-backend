from rest_framework.exceptions import ValidationError


def int_param(params, name, default=None, most=None):
    """A whole number from the address, or a 400 instead of a crash."""
    raw = params.get(name)
    if not raw:
        return default
    if not (raw.isascii() and raw.isdigit() and len(raw) < 16):
        raise ValidationError({name: 'Must be a whole number.'})
    return min(int(raw), most) if most else int(raw)
