"""文章表单、首次初始化表单与账号设置表单。"""

import copy

from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.forms import UsernameField
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import BlogPost, UserProfile, validate_birth_date


def birth_date_field():
    return forms.DateField(
        label="出生日期",
        widget=forms.DateInput(
            format="%Y-%m-%d",
            attrs={
                "type": "date",
                "autocomplete": "bday",
            }
        ),
    )


def gender_field():
    return forms.ChoiceField(
        label="性别",
        choices=[("", "请选择"), *UserProfile.GENDER_CHOICES],
    )


def validate_password_pair(cleaned_data, user):
    password1 = cleaned_data.get("password1")
    password2 = cleaned_data.get("password2")
    if password1 or password2:
        if password1 != password2:
            raise ValidationError("两次输入的密码不一致。")
        if password2:
            password_validation.validate_password(password2, user=user)


class BlogPostForm(forms.ModelForm):
    """文章新建和编辑共用的字段定义，owner 不暴露给客户端。"""

    class Meta:
        model = BlogPost
        fields = ("title", "text")
        labels = {
            "title": "标题",
            "text": "正文",
        }
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "placeholder": "给这篇文章起一个标题",
                    "autocomplete": "off",
                }
            ),
            "text": forms.Textarea(
                attrs={
                    "placeholder": "写下完整正文……",
                    "rows": 14,
                }
            ),
        }


class BlogPostCreateForm(BlogPostForm):
    pass


class BlogPostEditForm(BlogPostForm):
    pass


class InitialSetupForm(forms.Form):
    """空数据库首次启动时创建第一位管理员的表单。"""

    username = UsernameField(
        label="用户名",
        max_length=150,
        validators=[UnicodeUsernameValidator()],
        widget=forms.TextInput(
            attrs={
                "autocomplete": "username",
                "placeholder": "用于登录的用户名",
                "autofocus": True,
            }
        ),
    )
    password1 = forms.CharField(
        label="密码",
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "autocomplete": "new-password",
                "placeholder": "至少 8 位，避免常见或纯数字密码",
            }
        ),
        help_text="至少 8 位，避免常见密码、纯数字密码或与用户名过于相似。",
    )
    password2 = forms.CharField(
        label="确认密码",
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "autocomplete": "new-password",
                "placeholder": "再次输入密码",
            }
        ),
    )
    nickname = forms.CharField(
        label="昵称",
        max_length=50,
        widget=forms.TextInput(
            attrs={
                "placeholder": "将作为文章署名显示",
                "autocomplete": "nickname",
            }
        ),
    )
    gender = gender_field()
    birth_date = birth_date_field()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["birth_date"].widget.attrs["max"] = (
            timezone.localdate().isoformat()
        )

    def clean_username(self):
        username = get_user_model().normalize_username(
            self.cleaned_data["username"].strip()
        )
        if get_user_model().objects.filter(username__iexact=username).exists():
            raise ValidationError("这个用户名已被使用。")
        return username

    def clean_birth_date(self):
        value = self.cleaned_data["birth_date"]
        validate_birth_date(value)
        return value

    def clean(self):
        cleaned_data = super().clean()
        # 用即将保存的用户名和昵称检查密码与账号信息是否过于相似。
        user = get_user_model()(
            username=cleaned_data.get("username", ""),
            first_name=cleaned_data.get("nickname", ""),
        )
        try:
            validate_password_pair(cleaned_data, user)
        except ValidationError as error:
            self.add_error("password2", error)
        return cleaned_data

    def save(self):
        data = self.cleaned_data
        user = get_user_model().objects.create_superuser(
            username=data["username"],
            email="",
            password=data["password1"],
            first_name=data["nickname"],
        )
        UserProfile.objects.create(
            user=user,
            nickname=data["nickname"],
            gender=data["gender"],
            birth_date=data["birth_date"],
        )
        return user


class AccountSettingsForm(forms.Form):
    """登录用户修改用户名、昵称、资料及可选密码的表单。"""

    username = UsernameField(
        label="用户名",
        max_length=150,
        validators=[UnicodeUsernameValidator()],
        widget=forms.TextInput(
            attrs={
                "autocomplete": "username",
                "placeholder": "用于登录的用户名",
            }
        ),
    )
    nickname = forms.CharField(
        label="昵称",
        max_length=50,
        widget=forms.TextInput(
            attrs={
                "placeholder": "将作为文章署名显示",
                "autocomplete": "nickname",
            }
        ),
    )
    gender = gender_field()
    birth_date = birth_date_field()
    current_password = forms.CharField(
        label="当前密码",
        required=False,
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "autocomplete": "current-password",
                "placeholder": "仅在修改密码时需要",
            }
        ),
    )
    new_password1 = forms.CharField(
        label="新密码",
        required=False,
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "autocomplete": "new-password",
                "placeholder": "留空则保持原密码",
            }
        ),
        help_text="如需修改密码，请填写至少 8 位的新密码。",
    )
    new_password2 = forms.CharField(
        label="确认新密码",
        required=False,
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "autocomplete": "new-password",
                "placeholder": "再次输入新密码",
            }
        ),
    )

    def __init__(self, *args, user, profile=None, **kwargs):
        self.user = user
        self.profile = profile
        kwargs.setdefault(
            "initial",
            {
                "username": user.username,
                "nickname": (
                    profile.nickname
                    if profile
                    else (user.get_full_name() or user.username)
                ),
                "gender": profile.gender if profile else "",
                "birth_date": profile.birth_date if profile else None,
            },
        )
        super().__init__(*args, **kwargs)
        self.password_changed = False
        self.fields["birth_date"].widget.attrs["max"] = (
            timezone.localdate().isoformat()
        )

    def clean_username(self):
        username = get_user_model().normalize_username(
            self.cleaned_data["username"].strip()
        )
        if (
            get_user_model()
            .objects.filter(username__iexact=username)
            .exclude(pk=self.user.pk)
            .exists()
        ):
            raise ValidationError("这个用户名已被使用。")
        return username

    def clean_birth_date(self):
        value = self.cleaned_data["birth_date"]
        validate_birth_date(value)
        return value

    def clean(self):
        cleaned_data = super().clean()
        new_password1 = cleaned_data.get("new_password1")
        new_password2 = cleaned_data.get("new_password2")
        current_password = cleaned_data.get("current_password")

        if new_password1 or new_password2:
            if new_password1 != new_password2:
                self.add_error("new_password2", "两次输入的新密码不一致。")
            # 只有填写新密码时才要求验证当前密码，避免普通资料修改被阻塞。
            if not current_password:
                self.add_error("current_password", "修改密码时需要填写当前密码。")
            elif not self.user.check_password(current_password):
                self.add_error("current_password", "当前密码不正确。")
            if new_password2:
                # 复制真实用户对象，保留 email、last_name 等相似度检查属性。
                candidate = copy.copy(self.user)
                candidate.username = cleaned_data.get("username", "")
                candidate.first_name = cleaned_data.get("nickname", "")
                try:
                    password_validation.validate_password(
                        new_password2,
                        user=candidate,
                    )
                except ValidationError as error:
                    self.add_error("new_password2", error)
        return cleaned_data

    def save(self):
        data = self.cleaned_data
        user_model = get_user_model()
        user = user_model.objects.select_for_update().get(pk=self.user.pk)
        user.username = data["username"]
        user.first_name = data["nickname"]
        self.password_changed = bool(data.get("new_password1"))
        update_fields = ["username", "first_name"]
        if self.password_changed:
            user.set_password(data["new_password1"])
            update_fields.append("password")
        user.save(update_fields=update_fields)
        # 与 user 写入处于同一外层事务；失败时两者一起回滚。
        UserProfile.objects.update_or_create(
            user=user,
            defaults={
                "nickname": data["nickname"],
                "gender": data["gender"],
                "birth_date": data["birth_date"],
            },
        )
        self.user = user
        return user
