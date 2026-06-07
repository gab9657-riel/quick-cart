from django import template

register = template.Library()


@register.filter
def get_item(dictionary, key):
    return dictionary.get(key, [])


@register.filter
def mask_phone(phone):
    phone = str(phone)
    if len(phone) < 6:
        return phone
    return phone[:6] + "****" + phone[-2:]
