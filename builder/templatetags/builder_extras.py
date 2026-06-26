from django import template

register = template.Library()


@register.filter
def get(mapping, key):
    """Dict lookup by variable key: {{ mymap|get:somekey }}."""
    try:
        return mapping.get(key, key)
    except AttributeError:
        return key
