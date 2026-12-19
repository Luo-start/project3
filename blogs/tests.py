from datetime import date, datetime, timedelta
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from blogs.models import BlogPost, UserProfile
from blogs.views import account_settings, initial_setup


User = get_user_model()


class BlogFlowTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user(
            username="writer",
            password="test-password",
            first_name="遥想",
        )
        self.other_user = User.objects.create_user(
            username="reader",
            password="test-password",
        )
        self.old_post = BlogPost.objects.create(
            title="较早的文章",
            text="较早文章的完整正文。",
            owner=self.author,
        )
        self.new_post = BlogPost.objects.create(
            title="较新的文章",
            text="较新文章的完整正文。",
            owner=self.author,
        )
        BlogPost.objects.filter(pk=self.old_post.pk).update(
            date_added=timezone.make_aware(datetime(2026, 12, 17, 8, 0))
        )
        BlogPost.objects.filter(pk=self.new_post.pk).update(
            date_added=timezone.make_aware(datetime(2026, 12, 18, 9, 30))
        )

    def test_anonymous_home_lists_all_posts_newest_first(self):
        response = self.client.get(reverse("blogs:home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "晚风索引")
        self.assertContains(response, "编程学习、阅读笔记与日常观察")
        self.assertContains(response, self.new_post.title)
        self.assertContains(response, "2026年12月18日 09:30")
        self.assertContains(response, self.old_post.title)
        self.assertContains(response, "2026年12月17日 08:00")
        self.assertEqual(
            [post.pk for post in response.context["posts"]],
            [self.new_post.pk, self.old_post.pk],
        )
        self.assertLess(
            response.content.decode().index(self.new_post.title),
            response.content.decode().index(self.old_post.title),
        )

    def test_anonymous_can_open_full_post_from_home(self):
        home_response = self.client.get(reverse("blogs:home"))
        detail_url = reverse("blogs:post_detail", args=[self.new_post.pk])

        self.assertContains(home_response, f'href="{detail_url}"')
        self.assertContains(home_response, "阅读全文")

        detail_response = self.client.get(detail_url)
        self.assertEqual(detail_response.status_code, 200)
        self.assertContains(detail_response, self.new_post.title)
        self.assertContains(detail_response, self.new_post.text)
        self.assertContains(detail_response, "2026年12月18日 09:30")

    def test_guest_is_redirected_to_login_for_create_and_edit(self):
        create_url = reverse("blogs:post_create")
        edit_url = reverse("blogs:post_edit", args=[self.new_post.pk])

        for url in (create_url, edit_url):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            redirect = urlparse(response["Location"])
            self.assertEqual(redirect.path, reverse("login"))
            self.assertEqual(parse_qs(redirect.query)["next"], [url])

        response = self.client.post(
            create_url,
            {"title": "不应被创建", "text": "未登录请求"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(BlogPost.objects.filter(title="不应被创建").exists())

    def test_logged_in_user_creates_post_with_self_as_owner(self):
        self.client.force_login(self.author)
        create_url = reverse("blogs:post_create")
        initial_count = BlogPost.objects.count()

        form_response = self.client.get(create_url)
        self.assertEqual(form_response.status_code, 200)
        self.assertTemplateUsed(form_response, "blogs/post_create.html")

        response = self.client.post(
            create_url,
            {
                "title": "新发布的学习记录",
                "text": "这是新文章的完整正文。",
                "owner": self.other_user.pk,
            },
        )

        created = BlogPost.objects.get(title="新发布的学习记录")
        self.assertRedirects(
            response,
            reverse("blogs:post_detail", args=[created.pk]),
        )
        self.assertEqual(BlogPost.objects.count(), initial_count + 1)
        self.assertEqual(created.text, "这是新文章的完整正文。")
        self.assertEqual(created.owner, self.author)
        self.assertIsNotNone(created.date_added)

    def test_author_edit_prefills_and_updates_the_same_post(self):
        self.client.force_login(self.author)
        edit_url = reverse("blogs:post_edit", args=[self.new_post.pk])
        initial_count = BlogPost.objects.count()
        self.new_post.refresh_from_db()
        original_date_added = self.new_post.date_added

        form_response = self.client.get(edit_url)
        self.assertEqual(form_response.status_code, 200)
        self.assertTemplateUsed(form_response, "blogs/post_edit.html")
        self.assertTemplateNotUsed(form_response, "blogs/post_create.html")
        self.assertContains(form_response, self.new_post.title)
        self.assertContains(form_response, self.new_post.text)

        response = self.client.post(
            edit_url,
            {
                "title": "修改后的标题",
                "text": "修改后的完整正文。",
                "owner": self.other_user.pk,
            },
        )

        self.assertRedirects(
            response,
            reverse("blogs:post_detail", args=[self.new_post.pk]),
        )
        self.new_post.refresh_from_db()
        self.assertEqual(BlogPost.objects.count(), initial_count)
        self.assertEqual(self.new_post.title, "修改后的标题")
        self.assertEqual(self.new_post.text, "修改后的完整正文。")
        self.assertEqual(self.new_post.owner, self.author)
        self.assertEqual(self.new_post.date_added, original_date_added)

    def test_other_logged_in_user_is_forbidden_before_form_processing(self):
        self.client.force_login(self.other_user)
        edit_url = reverse("blogs:post_edit", args=[self.new_post.pk])

        get_response = self.client.get(edit_url)
        self.assertEqual(get_response.status_code, 403)

        invalid_post_response = self.client.post(edit_url, {})
        self.assertEqual(invalid_post_response.status_code, 403)
        self.new_post.refresh_from_db()
        self.assertEqual(self.new_post.title, "较新的文章")
        self.assertEqual(self.new_post.text, "较新文章的完整正文。")

    def test_saved_changes_remain_visible_to_a_new_visitor_session(self):
        self.client.force_login(self.author)
        self.client.post(
            reverse("blogs:post_edit", args=[self.new_post.pk]),
            {"title": "刷新后仍存在的标题", "text": "刷新后仍存在的正文。"},
        )
        self.client.logout()

        fresh_visitor = Client()
        home_response = fresh_visitor.get(reverse("blogs:home"))
        detail_response = fresh_visitor.get(
            reverse("blogs:post_detail", args=[self.new_post.pk])
        )

        self.assertContains(home_response, "刷新后仍存在的标题")
        self.assertContains(detail_response, "刷新后仍存在的正文。")
        self.assertEqual(
            BlogPost.objects.get(pk=self.new_post.pk).title,
            "刷新后仍存在的标题",
        )

    def test_empty_create_form_does_not_save_a_post(self):
        self.client.force_login(self.author)
        initial_count = BlogPost.objects.count()

        response = self.client.post(reverse("blogs:post_create"), {})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(BlogPost.objects.count(), initial_count)
        self.assertIn("title", response.context["form"].errors)
        self.assertIn("text", response.context["form"].errors)

    def test_login_enforces_csrf_and_returns_to_protected_page(self):
        csrf_client = Client(enforce_csrf_checks=True)
        create_url = reverse("blogs:post_create")

        protected_response = csrf_client.get(create_url)
        self.assertEqual(protected_response.status_code, 302)
        login_location = protected_response["Location"]

        login_page = csrf_client.get(login_location)
        self.assertEqual(login_page.status_code, 200)
        csrf_token = csrf_client.cookies["csrftoken"].value

        rejected = csrf_client.post(
            reverse("login"),
            {
                "username": self.author.username,
                "password": "test-password",
                "next": create_url,
            },
        )
        self.assertEqual(rejected.status_code, 403)

        accepted = csrf_client.post(
            reverse("login"),
            {
                "csrfmiddlewaretoken": csrf_token,
                "username": self.author.username,
                "password": "test-password",
                "next": create_url,
            },
            follow=True,
        )
        self.assertEqual(accepted.status_code, 200)
        self.assertEqual(accepted.redirect_chain, [(create_url, 302)])
        self.assertTemplateUsed(accepted, "blogs/post_create.html")
        self.assertIn("_auth_user_id", csrf_client.session)

    def test_create_and_edit_reject_requests_without_csrf_token(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.author)
        initial_count = BlogPost.objects.count()

        create_response = csrf_client.post(
            reverse("blogs:post_create"),
            {"title": "缺少令牌", "text": "不应保存"},
        )
        edit_response = csrf_client.post(
            reverse("blogs:post_edit", args=[self.new_post.pk]),
            {"title": "缺少令牌", "text": "不应保存"},
        )

        self.assertEqual(create_response.status_code, 403)
        self.assertEqual(edit_response.status_code, 403)
        self.assertEqual(BlogPost.objects.count(), initial_count)
        self.new_post.refresh_from_db()
        self.assertEqual(self.new_post.title, "较新的文章")

    def test_logout_requires_post_with_csrf_token(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.author)
        logout_url = reverse("logout")

        rejected = csrf_client.post(logout_url)
        self.assertEqual(rejected.status_code, 403)
        self.assertIn("_auth_user_id", csrf_client.session)

        home_response = csrf_client.get(reverse("blogs:home"))
        self.assertEqual(home_response.status_code, 200)
        csrf_token = csrf_client.cookies["csrftoken"].value
        accepted = csrf_client.post(
            logout_url,
            {"csrfmiddlewaretoken": csrf_token},
        )
        self.assertEqual(accepted.status_code, 302)
        self.assertNotIn("_auth_user_id", csrf_client.session)

    def test_post_content_is_html_escaped_on_public_pages(self):
        self.client.force_login(self.author)
        payload = '<script>alert("xss")</script>'
        response = self.client.post(
            reverse("blogs:post_create"),
            {"title": payload, "text": payload},
        )
        created = BlogPost.objects.get(title=payload)
        self.assertEqual(response.status_code, 302)

        for url in (
            reverse("blogs:home"),
            reverse("blogs:post_detail", args=[created.pk]),
        ):
            page = self.client.get(url)
            self.assertNotContains(page, payload)
            self.assertContains(page, "&lt;script&gt;")


class BlogAdminTests(TestCase):
    def test_superuser_can_create_two_posts_through_admin(self):
        superuser = User.objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="test-password",
        )
        self.client.force_login(superuser)
        add_url = reverse("admin:blogs_blogpost_add")

        for title, text in (
            ("后台第一篇", "第一篇完整正文。"),
            ("后台第二篇", "第二篇完整正文。"),
        ):
            response = self.client.post(
                add_url,
                {
                    "title": title,
                    "text": text,
                    "owner": superuser.pk,
                    "_save": "保存",
                },
            )
            self.assertRedirects(
                response,
                reverse("admin:blogs_blogpost_changelist"),
            )

        self.assertEqual(BlogPost.objects.count(), 2)
        self.client.logout()
        home_response = self.client.get(reverse("blogs:home"))
        self.assertContains(home_response, "后台第一篇")
        self.assertContains(home_response, "后台第二篇")


class InitialSetupTests(TestCase):
    setup_url = reverse("blogs:initial_setup")
    valid_data = {
        "username": "first_admin",
        "password1": "Tq9!vL2#sP7@xR4",
        "password2": "Tq9!vL2#sP7@xR4",
        "nickname": "时间之矢",
        "gender": "female",
        "birth_date": "2000-12-19",
    }

    def test_empty_site_redirects_home_and_login_to_initial_setup(self):
        for route_name in ("blogs:home", "login"):
            response = self.client.get(reverse(route_name))
            self.assertRedirects(
                response,
                self.setup_url,
                fetch_redirect_response=True,
            )

        page = self.client.get(self.setup_url)
        self.assertEqual(page.status_code, 200)
        self.assertTemplateUsed(page, "blogs/initial_setup.html")
        self.assertEqual(
            list(page.context["form"].fields),
            [
                "username",
                "password1",
                "password2",
                "nickname",
                "gender",
                "birth_date",
            ],
        )

    def test_initial_setup_creates_superuser_profile_and_signs_in(self):
        response = self.client.post(
            self.setup_url,
            self.valid_data,
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertRedirects(response, reverse("blogs:home"))
        user = User.objects.get(username="first_admin")
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.check_password(self.valid_data["password1"]))
        self.assertEqual(user.profile.nickname, "时间之矢")
        self.assertEqual(user.profile.gender, "female")
        self.assertEqual(user.profile.birth_date, date(2000, 12, 19))
        self.assertIn("_auth_user_id", self.client.session)
        self.assertContains(response, "时间之矢")

    def test_initial_setup_rejects_mismatched_password_and_future_birth(self):
        tomorrow = timezone.localdate() + timedelta(days=1)
        invalid_data = {
            **self.valid_data,
            "password2": "Different!Passw0rd#2026",
            "birth_date": tomorrow.isoformat(),
        }

        response = self.client.post(self.setup_url, invalid_data)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.count(), 0)
        self.assertIn("password2", response.context["form"].errors)
        self.assertIn("birth_date", response.context["form"].errors)

    def test_initial_setup_enforces_csrf(self):
        csrf_client = Client(enforce_csrf_checks=True)

        rejected = csrf_client.post(self.setup_url, self.valid_data)
        self.assertEqual(rejected.status_code, 403)
        self.assertEqual(User.objects.count(), 0)

        page = csrf_client.get(self.setup_url)
        self.assertEqual(page.status_code, 200)
        csrf_token = csrf_client.cookies["csrftoken"].value
        accepted = csrf_client.post(
            self.setup_url,
            {
                **self.valid_data,
                "csrfmiddlewaretoken": csrf_token,
            },
        )
        self.assertEqual(accepted.status_code, 302)
        self.assertEqual(User.objects.count(), 1)

    def test_initial_setup_normalizes_fullwidth_username(self):
        response = self.client.post(
            self.setup_url,
            {
                **self.valid_data,
                "username": "ａｄｍｉｎ",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.filter(username="admin").exists())
        self.assertFalse(User.objects.filter(username="ａｄｍｉｎ").exists())

    def test_initial_setup_is_disabled_after_first_user_exists(self):
        existing = User.objects.create_user(
            username="existing",
            password="test-password",
        )

        get_response = self.client.get(self.setup_url)
        post_response = self.client.post(
            self.setup_url,
            {**self.valid_data, "username": "second_admin"},
        )

        self.assertEqual(get_response.status_code, 404)
        self.assertEqual(post_response.status_code, 404)
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(User.objects.get().pk, existing.pk)

    def test_age_is_calculated_automatically_on_birthday(self):
        user = User.objects.create_user(
            username="age_user",
            password="test-password",
        )
        profile = UserProfile.objects.create(
            user=user,
            nickname="年龄测试",
            gender="private",
            birth_date=date(2000, 12, 19),
        )

        with patch(
            "blogs.models.timezone.localdate",
            return_value=date(2026, 12, 19),
        ):
            self.assertEqual(profile.age, 26)

        with patch(
            "blogs.models.timezone.localdate",
            return_value=date(2026, 12, 18),
        ):
            self.assertEqual(profile.age, 25)

    def test_profile_model_rejects_future_birth_date(self):
        user = User.objects.create_user(
            username="future_birth",
            password="test-password",
        )
        profile = UserProfile(
            user=user,
            nickname="未来日期",
            gender="private",
            birth_date=timezone.localdate() + timedelta(days=1),
        )

        with self.assertRaises(ValidationError) as caught:
            profile.full_clean()

        self.assertIn("birth_date", caught.exception.message_dict)

    def test_existing_user_without_profile_keeps_legacy_author_fallback(self):
        user = User.objects.create_user(
            username="legacy_writer",
            password="test-password",
            first_name="旧署名",
        )
        BlogPost.objects.create(
            title="旧账号文章",
            text="用于确认老账号仍然可读。",
            owner=user,
        )

        home_response = self.client.get(reverse("blogs:home"))

        self.assertContains(home_response, "旧署名")

    def test_password_views_mark_sensitive_post_parameters(self):
        setup_request = RequestFactory().post(self.setup_url, {})
        initial_setup(setup_request)
        self.assertEqual(
            set(setup_request.sensitive_post_parameters),
            {"password1", "password2"},
        )

        user = User.objects.create_user(
            username="sensitive_user",
            password="test-password",
        )
        account_request = RequestFactory().post(
            reverse("blogs:account_settings"),
            {},
        )
        account_request.user = user
        account_request._messages = []
        account_settings(account_request)
        self.assertEqual(
            set(account_request.sensitive_post_parameters),
            {"current_password", "new_password1", "new_password2"},
        )


class InitialSetupConcurrencyTests(TestCase):
    valid_data = {
        "username": "first_admin",
        "password1": "Tq9!vL2#sP7@xR4",
        "password2": "Tq9!vL2#sP7@xR4",
        "nickname": "时间之矢",
        "gender": "private",
        "birth_date": "2000-12-19",
    }

    def test_setup_rechecks_user_count_after_entering_write_transaction(self):
        setup_url = reverse("blogs:initial_setup")
        with patch.object(
            User.objects,
            "exists",
            side_effect=[False, True],
        ):
            response = self.client.post(setup_url, self.valid_data)

        self.assertEqual(response.status_code, 404)
        self.assertEqual(User.objects.count(), 0)

    def test_setup_rolls_back_user_if_profile_creation_fails(self):
        setup_url = reverse("blogs:initial_setup")
        with patch(
            "blogs.forms.UserProfile.objects.create",
            side_effect=IntegrityError("simulated profile failure"),
        ):
            response = self.client.post(setup_url, self.valid_data)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].non_field_errors())
        self.assertEqual(User.objects.count(), 0)

    def test_sqlite_uses_immediate_transactions_and_lock_timeout(self):
        options = connection.settings_dict["OPTIONS"]

        self.assertEqual(options["transaction_mode"], "IMMEDIATE")
        self.assertGreaterEqual(options["timeout"], 20)


class AccountSettingsTests(TestCase):
    account_url = reverse("blogs:account_settings")

    def setUp(self):
        self.user = User.objects.create_user(
            username="writer",
            password="Old!Passw0rd#2026",
            first_name="旧昵称",
        )
        self.other_user = User.objects.create_user(
            username="occupied",
            password="test-password",
        )
        self.profile = UserProfile.objects.create(
            user=self.user,
            nickname="旧昵称",
            gender="female",
            birth_date=date(2000, 12, 19),
        )

    def base_update_data(self):
        return {
            "username": self.user.username,
            "nickname": self.profile.nickname,
            "gender": self.profile.gender,
            "birth_date": self.profile.birth_date.isoformat(),
            "current_password": "",
            "new_password1": "",
            "new_password2": "",
        }

    def test_account_settings_requires_login(self):
        response = self.client.get(self.account_url)

        self.assertEqual(response.status_code, 302)
        redirect = urlparse(response["Location"])
        self.assertEqual(redirect.path, reverse("login"))
        self.assertEqual(
            parse_qs(redirect.query)["next"],
            [self.account_url],
        )

    def test_logged_in_user_can_prefill_and_update_profile(self):
        self.client.force_login(self.user)
        page = self.client.get(self.account_url)
        form = page.context["form"]

        self.assertEqual(page.status_code, 200)
        self.assertTemplateUsed(page, "blogs/account_settings.html")
        self.assertEqual(form["username"].value(), "writer")
        self.assertEqual(form["nickname"].value(), "旧昵称")
        self.assertEqual(form["gender"].value(), "female")
        self.assertEqual(form["birth_date"].value(), date(2000, 12, 19))
        self.assertIn('value="2000-12-19"', str(form["birth_date"]))
        self.assertContains(page, 'value="2000-12-19"')
        self.assertContains(page, 'id="id_new_password1_helptext"')

        response = self.client.post(
            self.account_url,
            {
                **self.base_update_data(),
                "username": "new_writer",
                "nickname": "时间之矢",
                "gender": "other",
                "birth_date": "2000-05-06",
            },
            follow=True,
        )

        self.assertRedirects(response, self.account_url)
        self.user.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertEqual(self.user.username, "new_writer")
        self.assertEqual(self.profile.nickname, "时间之矢")
        self.assertEqual(self.profile.gender, "other")
        self.assertEqual(self.profile.birth_date, date(2000, 5, 6))
        self.assertTrue(
            self.user.check_password("Old!Passw0rd#2026")
        )
        self.assertIn("_auth_user_id", self.client.session)
        self.assertContains(response, "时间之矢")

        fresh_client = Client()
        self.assertTrue(
            fresh_client.login(
                username="new_writer",
                password="Old!Passw0rd#2026",
            )
        )

        created = BlogPost.objects.create(
            title="昵称展示测试",
            text="正文",
            owner=self.user,
        )
        public_home = Client().get(reverse("blogs:home"))
        self.assertContains(public_home, "时间之矢")
        self.assertContains(
            Client().get(reverse("blogs:post_detail", args=[created.pk])),
            "时间之矢",
        )
        self.assertNotContains(public_home, "旧昵称")
        self.assertNotContains(public_home, "2000-05-06")
        self.assertNotContains(public_home, "2000年5月6日")
        self.assertNotContains(public_home, "当前年龄")
        self.assertNotContains(public_home, "26 岁")

    def test_account_settings_shows_automatically_calculated_age(self):
        self.client.force_login(self.user)
        with patch(
            "blogs.models.timezone.localdate",
            return_value=date(2026, 12, 19),
        ):
            response = self.client.get(self.account_url)

        self.assertContains(response, "当前年龄")
        self.assertContains(response, "26 岁")

    def test_password_change_requires_current_password_and_keeps_session(self):
        self.client.force_login(self.user)
        new_password = "Zp8!mN3#qR6@wK2"

        rejected = self.client.post(
            self.account_url,
            {
                **self.base_update_data(),
                "current_password": "wrong-current-password",
                "new_password1": new_password,
                "new_password2": new_password,
            },
        )
        self.assertEqual(rejected.status_code, 200)
        self.assertIn(
            "current_password",
            rejected.context["form"].errors,
        )
        self.assertContains(rejected, 'id="id_current_password_error"')
        self.user.refresh_from_db()
        self.assertTrue(
            self.user.check_password("Old!Passw0rd#2026")
        )

        accepted = self.client.post(
            self.account_url,
            {
                **self.base_update_data(),
                "current_password": "Old!Passw0rd#2026",
                "new_password1": new_password,
                "new_password2": new_password,
            },
        )
        self.assertRedirects(accepted, self.account_url)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password))
        self.assertIn("_auth_user_id", self.client.session)

        fresh_client = Client()
        self.assertTrue(
            fresh_client.login(
                username=self.user.username,
                password=new_password,
            )
        )

    def test_password_change_rejects_mismatched_or_weak_new_password(self):
        self.client.force_login(self.user)
        mismatched = self.client.post(
            self.account_url,
            {
                **self.base_update_data(),
                "current_password": "Old!Passw0rd#2026",
                "new_password1": "Zp8!mN3#qR6@wK2",
                "new_password2": "Different!Passw0rd#2026",
            },
        )
        weak = self.client.post(
            self.account_url,
            {
                **self.base_update_data(),
                "current_password": "Old!Passw0rd#2026",
                "new_password1": "12345678",
                "new_password2": "12345678",
            },
        )

        self.assertIn("new_password2", mismatched.context["form"].errors)
        self.assertIn("new_password2", weak.context["form"].errors)
        self.user.refresh_from_db()
        self.assertTrue(
            self.user.check_password("Old!Passw0rd#2026")
        )

    def test_account_settings_rejects_duplicate_username(self):
        self.client.force_login(self.user)
        response = self.client.post(
            self.account_url,
            {
                **self.base_update_data(),
                "username": self.other_user.username,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("username", response.context["form"].errors)
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "writer")

    def test_account_settings_normalizes_fullwidth_duplicate_username(self):
        self.client.force_login(self.user)
        response = self.client.post(
            self.account_url,
            {
                **self.base_update_data(),
                "username": "ｏｃｃｕｐｉｅｄ",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("username", response.context["form"].errors)
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "writer")

    def test_password_similarity_checks_existing_last_name(self):
        self.user.last_name = "Zephyr"
        self.user.save(update_fields=["last_name"])
        self.client.force_login(self.user)

        response = self.client.post(
            self.account_url,
            {
                **self.base_update_data(),
                "current_password": "Old!Passw0rd#2026",
                "new_password1": "Zephyrqux!9",
                "new_password2": "Zephyrqux!9",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("new_password2", response.context["form"].errors)
        self.user.refresh_from_db()
        self.assertTrue(
            self.user.check_password("Old!Passw0rd#2026")
        )

    def test_account_save_failure_rolls_back_all_fields_and_keeps_session(self):
        self.client.force_login(self.user)
        new_password = "Zp8!mN3#qR6@wK2"

        with patch(
            "blogs.forms.UserProfile.objects.update_or_create",
            side_effect=IntegrityError("simulated profile failure"),
        ):
            response = self.client.post(
                self.account_url,
                {
                    **self.base_update_data(),
                    "username": "changed_writer",
                    "nickname": "不应落库",
                    "current_password": "Old!Passw0rd#2026",
                    "new_password1": new_password,
                    "new_password2": new_password,
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].non_field_errors())
        self.user.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertEqual(self.user.username, "writer")
        self.assertTrue(
            self.user.check_password("Old!Passw0rd#2026")
        )
        self.assertEqual(self.profile.nickname, "旧昵称")
        self.assertIn("_auth_user_id", self.client.session)

    def test_account_settings_response_is_private_and_not_cached(self):
        self.client.force_login(self.user)

        response = self.client.get(self.account_url)

        cache_control = response["Cache-Control"]
        self.assertIn("private", cache_control)
        self.assertIn("no-store", cache_control)

    def test_account_settings_enforces_csrf(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)

        rejected = csrf_client.post(
            self.account_url,
            {
                **self.base_update_data(),
                "nickname": "不应保存",
            },
        )
        self.assertEqual(rejected.status_code, 403)

        page = csrf_client.get(self.account_url)
        self.assertEqual(page.status_code, 200)
        csrf_token = csrf_client.cookies["csrftoken"].value
        accepted = csrf_client.post(
            self.account_url,
            {
                **self.base_update_data(),
                "nickname": "时间之矢",
                "csrfmiddlewaretoken": csrf_token,
            },
        )
        self.assertEqual(accepted.status_code, 302)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.nickname, "时间之矢")
