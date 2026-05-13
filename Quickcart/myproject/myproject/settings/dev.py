from .base import *

DEBUG = True
ALLOWED_HOSTS = os.getenv("ALLOWED_HOSTS", "").split(",")
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# to run it in dev mode type these commands in bash
# export DJANGO_SETTINGS_MODULE=grabbit.settings.dev
# python manage.py runserver
