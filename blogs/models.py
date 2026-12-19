"""文章与扩展账号资料的数据模型。"""

from datetime import date

from django.core.exceptions import ValidationError
from django.db import models
from django.conf import settings
from django.urls import reverse
from django.utils import timezone


def validate_birth_date(value):
    """出生日期不能晚于今天，也不能早于 1900 年。"""
    if value > timezone.localdate():
        raise ValidationError("出生日期不能晚于今天。")
    if value < date(1900, 1, 1):
        raise ValidationError("请填写 1900 年之后的出生日期。")


class UserProfile(models.Model):
    """保存作者的昵称、性别和出生日期，年龄由出生日期实时计算。"""

    MALE = "male"
    FEMALE = "female"
    OTHER = "other"
    PRIVATE = "private"
    GENDER_CHOICES = [
        (MALE, "男"),
        (FEMALE, "女"),
        (OTHER, "其他"),
        (PRIVATE, "不愿透露"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
        verbose_name="用户",
    )
    nickname = models.CharField("昵称", max_length=50)
    gender = models.CharField(
        "性别",
        max_length=20,
        choices=GENDER_CHOICES,
        default=PRIVATE,
    )
    birth_date = models.DateField(
        "出生日期",
        validators=[validate_birth_date],
    )

    class Meta:
        verbose_name = "用户资料"
        verbose_name_plural = "用户资料"

    def __str__(self):
        return f"{self.nickname}（{self.user.username}）"

    @property
    def age(self):
        today = timezone.localdate()
        # 今年生日尚未到时再减一岁；2 月 29 日出生者在平年按 3 月 1 日增岁。
        birthday_passed = (today.month, today.day) >= (
            self.birth_date.month,
            self.birth_date.day,
        )
        return today.year - self.birth_date.year - (not birthday_passed)


class BlogPost(models.Model):
    """一篇博客文章，owner 指向实际发布它的 Django 用户。"""

    title = models.CharField("文章标题", max_length=200)
    text = models.TextField("完整正文")
    date_added = models.DateTimeField("创建时间", auto_now_add=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="blog_posts",
        verbose_name="作者",
    )

    class Meta:
        ordering = ["-date_added", "-pk"]
        verbose_name = "文章"
        verbose_name_plural = "文章"

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("blogs:post_detail", args=[self.pk])

    @property
    def author_display_name(self):
        # 新账号优先使用资料昵称；旧账号没有资料时保持原署名回退逻辑。
        try:
            return self.owner.profile.nickname
        except UserProfile.DoesNotExist:
            return self.owner.get_full_name() or self.owner.username
