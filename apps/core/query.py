from django.db.models import Q
from django.db.models.functions import Collate, Upper
from django.db.models.lookups import Contains


def contains_text(text, *fields):
    needle = text.upper()
    condition = Q()
    for field in fields:
        condition |= Q(Contains(Upper(Collate(field, "und-x-icu")), needle))
    return condition
