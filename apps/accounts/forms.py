import io

from PIL import Image, ImageOps
from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm, UserCreationForm
from django.core.files.uploadedfile import SimpleUploadedFile

from .models import Profile, User, UserSettings, validate_avatar
from .password_validation import MAX_PASSWORD_LENGTH


class RegisterForm(UserCreationForm):
    terms = forms.BooleanField(label="Я согласен с условиями и политикой конфиденциальности")

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ["username", "email"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Имя пользователя"
        self.fields["username"].widget.attrs.update({"placeholder": "Например, Umar_99", "autocomplete": "username"})
        self.fields["username"].widget.attrs.pop("autofocus", None)
        self.fields["email"].label = "Email"
        self.fields["email"].widget.attrs.update({"placeholder": "name@gmail.com", "autocomplete": "email"})
        self.fields["password1"].widget.attrs["placeholder"] = "Минимум 8 символов"
        self.fields["password2"].widget.attrs["placeholder"] = "Повторите пароль"

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Этот адрес уже используется.")
        return email

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.matching_username(username).exists():
            raise forms.ValidationError("Это имя уже занято.")
        return username


class LoginForm(forms.Form):
    identifier = forms.CharField(
        label="Email или телефон", max_length=254, widget=forms.TextInput(attrs={
            "placeholder": "name@gmail.com", "autocomplete": "username",
        }),
    )
    password = forms.CharField(label="Пароль", max_length=MAX_PASSWORD_LENGTH, strip=False, widget=forms.PasswordInput(attrs={
        "placeholder": "••••••••", "autocomplete": "current-password",
    }))
    remember = forms.BooleanField(label="Запомнить меня", required=False)


class EmailForm(forms.Form):
    email = forms.EmailField(label="Электронная почта", widget=forms.EmailInput(attrs={
        "placeholder": "name@gmail.com", "autocomplete": "email",
    }))


class CodeForm(forms.Form):
    code = forms.RegexField(
        r"^[0-9]{6}$", label="Шестизначный код", min_length=6, max_length=6,
        error_messages={"invalid": "Введите шесть цифр."},
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code", "inputmode": "numeric", "pattern": "[0-9]{6}"}),
    )


class ConfirmPasswordForm(forms.Form):
    password = forms.CharField(label="Подтвердите пароль", max_length=MAX_PASSWORD_LENGTH, strip=False, widget=forms.PasswordInput(
        attrs={"autocomplete": "current-password"}
    ))

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_password(self):
        password = self.cleaned_data["password"]
        if not self.user.check_password(password):
            raise forms.ValidationError("Неверный пароль.")
        return password


class ChangeEmailForm(ConfirmPasswordForm):
    email = forms.EmailField(label="Новая электронная почта")

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Этот адрес уже используется.")
        return email


class AccountPasswordChangeForm(PasswordChangeForm):
    old_password = forms.CharField(label="Текущий пароль", max_length=MAX_PASSWORD_LENGTH, strip=False, widget=forms.PasswordInput(
        attrs={"autocomplete": "current-password"}
    ))


class AccountSetPasswordForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_password1"].label = "Пароль"
        self.fields["new_password1"].widget.attrs["placeholder"] = "Минимум 8 символов"
        self.fields["new_password2"].label = "Подтверждение пароля"
        self.fields["new_password2"].widget.attrs["placeholder"] = "Повторите пароль"

    def clean_new_password1(self):
        password = self.cleaned_data["new_password1"]
        password_validation.validate_password(password, self.user)
        return password


class ProfileForm(forms.ModelForm):
    username = User._meta.get_field("username").formfield(required=False)
    phone = User._meta.get_field("phone").formfield(required=False)

    class Meta:
        model = Profile
        fields = ["display_name", "bio", "country", "avatar", "favorite_genres", "public", "show_join_date", "show_online"]
        widgets = {
            "bio": forms.Textarea(attrs={"rows": 5}),
            "avatar": forms.FileInput(attrs={
                "accept": "image/jpeg,image/png,image/webp",
                "form": "profile-form",
                "data-profile-avatar": "",
            }),
            "favorite_genres": forms.CheckboxSelectMultiple,
        }
        help_texts = {"avatar": "JPG, PNG или WebP. Максимальный размер 2 МБ."}

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        self.initial["username"] = user.username
        self.initial["phone"] = user.phone

    def clean_username(self):
        username = self.cleaned_data["username"] or self.user.username
        if username == self.user.username:
            return username
        User._meta.get_field("username").run_validators(username)
        if User.matching_username(username).exclude(pk=self.user.pk).exists():
            raise forms.ValidationError("Это имя уже занято.")
        return username

    def clean_phone(self):
        phone = self.cleaned_data["phone"]
        if phone == self.user.phone:
            return phone
        User._meta.get_field("phone").run_validators(phone)
        if phone and User.objects.exclude(pk=self.user.pk).filter(phone=phone).exists():
            raise forms.ValidationError("Этот телефон уже используется.")
        return phone

    def clean_avatar(self):
        uploaded = self.files.get("avatar")
        if not uploaded or not self.cleaned_data.get("avatar"):
            return self.cleaned_data["avatar"]
        validate_avatar(uploaded)
        uploaded.seek(0)
        output = io.BytesIO()
        try:
            with Image.open(uploaded) as image:
                image = ImageOps.exif_transpose(image).convert("RGBA")
                image.thumbnail((512, 512))
                image.save(output, format="WEBP", quality=90)
        except (OSError, SyntaxError) as error:
            raise forms.ValidationError("Файл не удалось прочитать как изображение.") from error
        return SimpleUploadedFile("avatar.webp", output.getvalue(), content_type="image/webp")


class SettingsForm(forms.ModelForm):
    preferred_formats = forms.MultipleChoiceField(
        label="Форматы аниме", choices=[
            (UserSettings.PreferredFormat.TV, "ТВ-сериалы"),
            (UserSettings.PreferredFormat.MOVIE, "Фильмы"),
            (UserSettings.PreferredFormat.EXTRA, "Спешлы, OVA и ONA"),
        ],
        widget=forms.CheckboxSelectMultiple, required=False,
    )

    class Meta:
        model = UserSettings
        fields = [
            "language", "date_format", "timezone", "video_quality", "audio_track", "autoplay", "skip_segments",
            "resume_playback", "default_speed", "show_favorites", "show_watch_history", "show_reviews",
            "preferred_formats", "show_spoilers",
        ]


class PrivacySettingsForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ["public", "show_online", "favorite_genres"]
        widgets = {"favorite_genres": forms.CheckboxSelectMultiple}


class NotificationSettingsForm(forms.ModelForm):
    class Meta:
        model = UserSettings
        fields = ["notify_anime", "notify_reviews", "notify_subscriptions", "notify_security"]
