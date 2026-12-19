from django.urls import path

from . import views

app_name = "blogs"

urlpatterns = [
    path("", views.home, name="home"),
    path("setup/", views.initial_setup, name="initial_setup"),
    path("account/", views.account_settings, name="account_settings"),
    path("posts/new/", views.post_create, name="post_create"),
    path("posts/<int:pk>/", views.post_detail, name="post_detail"),
    path("posts/<int:pk>/edit/", views.post_edit, name="post_edit"),
]
