from django.contrib import admin

from .models import BlogPost, UserProfile


@admin.register(BlogPost)
class BlogPostAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "date_added")
    list_filter = ("owner",)
    search_fields = ("title", "text", "owner__username")
    date_hierarchy = "date_added"
    ordering = ("-date_added", "-pk")


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ("nickname", "user", "gender", "birth_date")
    search_fields = ("nickname", "user__username")
    list_filter = ("gender",)
