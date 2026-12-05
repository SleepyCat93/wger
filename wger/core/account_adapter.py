# This file is part of wger Workout Manager.
#
# wger Workout Manager is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# wger Workout Manager is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License

# Standard Library
from datetime import timedelta
from urllib.parse import (
    urlsplit,
    urlunsplit,
)

# Django
from django.conf import settings
from django.utils import (
    timezone,
    translation,
)

# Third Party
from allauth.account.adapter import DefaultAccountAdapter

# wger
from wger.core.models import UserProfile
from wger.utils.url import make_absolute_url


def on_site_url(url: str) -> str:
    """
    Rebuild an absolute URL on SITE_URL instead of the host of the request

    The Host header is set by the client, so links with a secret key must not
    be built from it.
    """
    parts = urlsplit(url)
    return make_absolute_url(urlunsplit(('', '', parts.path, parts.query, parts.fragment)))


LOGIN_CODE_MESSAGES = {
    'email_code_required': 'Te hemos enviado un código a tu correo.',
    'email_code_invalid': 'Código incorrecto o caducado.',
    'email_code_limit': 'Demasiados códigos enviados. Espera una hora.',
}


class WgerAccountAdapter(DefaultAccountAdapter):
    """Wger Account Adapter for allauth"""

    def get_reset_password_from_key_url(self, key):
        return on_site_url(super().get_reset_password_from_key_url(key))

    def get_email_confirmation_url(self, request, emailconfirmation):
        return on_site_url(super().get_email_confirmation_url(request, emailconfirmation))

    def pre_authenticate(self, request, **credentials):
        """
        The login needs a solved proof-of-work challenge (wger.core.login_challenge)
        when ALTCHA_HMAC_KEY is set: bots pay for every password they try.
        """
        # Django
        from django import forms

        # wger
        from wger.core import login_challenge

        super().pre_authenticate(request, **credentials)
        if not login_challenge.check_request(request):
            raise forms.ValidationError(
                'Comprobación de seguridad caducada. Vuelve a intentarlo.',
                code='login_challenge_failed',
            )

    def authenticate(self, request, **credentials):
        """
        Accounts kept to the tailnet (see wger.utils.public_access) cannot sign
        in through the public gateway: same answer as a wrong password.
        """
        # wger
        from wger.utils.public_access import refused_from_public

        user = super().authenticate(request, **credentials)
        if user is not None and refused_from_public(request, user):
            self.authentication_failed(request, **credentials)
            return None
        if user is not None:
            # Django
            from django import forms

            # wger
            from wger.core import login_code

            # Confirming the password of a session that is already signed in
            # (allauth's reauthentication, e.g. before adding a passkey) needs
            # no new email code: that session got past it at sign-in.
            reauthenticating = getattr(request, '_wger_reauthenticating', False)
            error = None if reauthenticating else login_code.verify_login(request, user)
            if error:
                raise forms.ValidationError(LOGIN_CODE_MESSAGES[error], code=error)
        return user

    def reauthenticate(self, user, password):
        # Third Party
        from allauth.core import context

        request = context.request
        request._wger_reauthenticating = True
        try:
            return super().reauthenticate(user, password)
        finally:
            request._wger_reauthenticating = False

    def pre_login(self, request, user, **kwargs):
        """
        Every way in (password, passkey) ends here: accounts kept to the
        tailnet stay out of the public gateway even with a passkey. A passkey
        login skips authenticate() above, and needs no email code: the device
        and the person's fingerprint, face or PIN are already two factors.
        """
        # Third Party
        from allauth.account.internal.stagekit import clear_login

        # wger
        from wger.utils.public_access import refused_from_public

        if refused_from_public(request, user):
            clear_login(request)
            return self.respond_user_inactive(request, user)
        return super().pre_login(request, user, **kwargs)

    def is_open_for_signup(self, request):
        return settings.WGER_SETTINGS['ALLOW_REGISTRATION']

    def save_user(self, request, user, form, commit=True):
        """
        Create the user via allauth, then pre-fill the wger profile bits the
        old registration view used to set (notification language, default gym).
        """
        # wger
        from wger.config.models import GymConfig
        from wger.gym.models import GymUserConfig
        from wger.utils.language import load_language

        user = super().save_user(request, user, form, commit=commit)
        if not commit:
            return user

        profile = user.userprofile
        profile.notification_language = load_language(translation.get_language())

        gym_config = GymConfig.objects.get(pk=1)
        if gym_config.default_gym:
            profile.gym = gym_config.default_gym
        profile.save()

        if gym_config.default_gym:
            GymUserConfig.objects.get_or_create(gym=gym_config.default_gym, user=user)

        return user

    def get_notification_language(self, context):
        """
        Return the locale code of the recipient's preferred notification
        language, or None if it can't be determined from the email context.
        """
        user = context.get('user')
        if user is None or user.pk is None:
            return None

        profile = (
            UserProfile.objects.filter(user=user).select_related('notification_language').first()
        )
        return profile.notification_language.short_name if profile else None

    def send_mail(self, template_prefix, email, context):
        """
        Add token expiration info to the email context and render the email in
        the recipient's preferred notification language.

        Note that we add this to the context of all emails, even if this
        doesn't make sense for some of them. However, this is acceptable since it's
        only the template context and we currently only use the verification email,
        which needs this information.
        """

        expire_days = settings.ACCOUNT_EMAIL_CONFIRMATION_EXPIRE_DAYS
        context['expire_hours'] = expire_days * 24
        context['expire_date'] = timezone.now() + timedelta(days=expire_days)

        # Emails without a known recipient keep the request's active language.
        language = self.get_notification_language(context)
        if language:
            with translation.override(language):
                super().send_mail(template_prefix, email, context)
        else:
            super().send_mail(template_prefix, email, context)
