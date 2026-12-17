from django.conf import settings


def contacts(request):
    return {"site_contact_email": settings.SITE_CONTACT_EMAIL}
