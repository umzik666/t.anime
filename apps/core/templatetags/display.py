from django import template
from django.utils.formats import number_format

register = template.Library()


@register.filter
def counted(number, forms):
    """Выбирает окончание по числу, например 1 серия, 2 серии, 11 серий."""
    one, few, many = forms.split(",")
    value = abs(int(number or 0))
    if 11 <= value % 100 <= 14:
        return many
    if value % 10 == 1:
        return one
    return few if 2 <= value % 10 <= 4 else many


@register.filter
def grouped(value):
    return number_format(value or 0, force_grouping=True)
