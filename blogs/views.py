"""博客页面视图：首次初始化、文章阅读、作者操作与账号设置。"""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import (
    sensitive_post_parameters,
    sensitive_variables,
)

from .forms import (
    AccountSettingsForm,
    BlogPostCreateForm,
    BlogPostEditForm,
    InitialSetupForm,
)
from .models import BlogPost, UserProfile


class BlogLoginView(LoginView):
    """没有用户时先进入初始化，已有用户时沿用 Django 登录流程。"""

    template_name = "registration/login.html"
    redirect_authenticated_user = True

    def dispatch(self, request, *args, **kwargs):
        # 空数据库还没有可登录账号，先进入首次初始化。
        if not get_user_model().objects.exists():
            return redirect("blogs:initial_setup")
        return super().dispatch(request, *args, **kwargs)


@never_cache
@sensitive_post_parameters("password1", "password2")
@sensitive_variables("form", "user")
def initial_setup(request):
    """仅在数据库没有任何用户时开放，创建 superuser 并自动登录。"""

    if get_user_model().objects.exists():
        raise Http404("初始化已经完成。")

    form = InitialSetupForm(
        request.POST if request.method == "POST" else None
    )
    if request.method == "POST" and form.is_valid():
        # 在事务内再次检查，防止并发请求重复创建第一位管理员。
        try:
            with transaction.atomic():
                if get_user_model().objects.exists():
                    raise Http404("初始化已经完成。")
                user = form.save()
        except IntegrityError:
            if get_user_model().objects.exists():
                raise Http404("初始化已经完成。")
            form.add_error(None, "创建管理员失败，请重试。")
        else:
            login(
                request,
                user,
                backend="django.contrib.auth.backends.ModelBackend",
            )
            messages.success(request, "初始化完成，欢迎来到晚风索引。")
            return redirect("blogs:home")
    return render(
        request,
        "blogs/initial_setup.html",
        {"form": form},
    )


def home(request):
    """公开首页；按创建时间倒序展示文章，空库时转初始化。"""

    if not get_user_model().objects.exists():
        return redirect("blogs:initial_setup")
    posts = BlogPost.objects.select_related("owner__profile").order_by(
        "-date_added", "-pk"
    )
    return render(
        request,
        "blogs/home.html",
        {
            "posts": posts,
            "display_name": settings.BLOG_DISPLAY_NAME,
            "writing_topics": settings.BLOG_WRITING_TOPICS,
        },
    )


def post_detail(request, pk):
    """公开文章全文页面。"""

    post = get_object_or_404(
        BlogPost.objects.select_related("owner__profile"),
        pk=pk,
    )
    return render(request, "blogs/post_detail.html", {"post": post})


@login_required
def post_create(request):
    """登录用户新建文章，服务端强制把 owner 写为当前用户。"""

    form = BlogPostCreateForm(
        request.POST if request.method == "POST" else None
    )
    if request.method == "POST" and form.is_valid():
        post = form.save(commit=False)
        post.owner = request.user
        post.save()
        return redirect(post)
    return render(request, "blogs/post_create.html", {"form": form})


@login_required
def post_edit(request, pk):
    """只有作者能编辑自己的文章，其他登录用户直接得到 403。"""

    post = get_object_or_404(BlogPost, pk=pk)
    # 权限检查必须先于表单绑定和校验，非作者无论提交什么都只能得到 403。
    if post.owner_id != request.user.pk:
        raise PermissionDenied("只有文章作者可以编辑这篇文章。")

    form = BlogPostEditForm(
        request.POST if request.method == "POST" else None,
        instance=post,
    )
    if request.method == "POST" and form.is_valid():
        post = form.save()
        return redirect(post)
    return render(
        request,
        "blogs/post_edit.html",
        {"form": form, "post": post},
    )


@never_cache
@login_required
@sensitive_post_parameters(
    "current_password",
    "new_password1",
    "new_password2",
)
@sensitive_variables("form", "user")
def account_settings(request):
    """登录用户维护账号资料，并在改密后保持当前会话有效。"""

    profile = UserProfile.objects.filter(user=request.user).first()
    form = AccountSettingsForm(
        request.POST if request.method == "POST" else None,
        user=request.user,
        profile=profile,
    )
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                user = form.save()
        except IntegrityError:
            username = form.cleaned_data.get("username")
            username_exists = (
                get_user_model()
                .objects.filter(username__iexact=username)
                .exclude(pk=request.user.pk)
                .exists()
            )
            if username_exists:
                form.add_error("username", "这个用户名已被使用。")
            else:
                form.add_error(None, "保存失败，请重试，原资料未改变。")
        else:
            if form.password_changed:
                # 改密后刷新当前会话哈希，避免用户被立即登出。
                update_session_auth_hash(request, user)
                messages.success(request, "账号资料和密码已更新。")
            else:
                messages.success(request, "账号资料已更新。")
            return redirect("blogs:account_settings")
    return render(
        request,
        "blogs/account_settings.html",
        {
            "form": form,
            "profile": profile,
        },
    )
