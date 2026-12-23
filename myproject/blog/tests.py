from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Blog


class BlogTestCase(TestCase):
    def setUp(self):
        self.author = User.objects.create_user('author', password='pass')
        self.other = User.objects.create_user('other', password='pass')
        self.blog = Blog.objects.create(title='First post', slug='first-post', content='Hello', author=self.author)


class AuthorOnlyTests(BlogTestCase):
    def setUp(self):
        super().setUp()
        self.edit_url = reverse('blog_update', args=[self.blog.slug])
        self.delete_url = reverse('blog_delete', args=[self.blog.slug])
        self.changes = {'title': 'Changed', 'slug': 'first-post', 'content': 'Hello', 'is_published': 'on'}

    def test_other_users_cannot_edit_or_delete(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(self.edit_url, self.changes).status_code, 403)
        self.assertEqual(self.client.post(self.delete_url).status_code, 403)
        self.blog.refresh_from_db()
        self.assertEqual(self.blog.title, 'First post')

    def test_author_can_edit(self):
        self.client.force_login(self.author)
        self.assertEqual(self.client.post(self.edit_url, self.changes).status_code, 302)
        self.blog.refresh_from_db()
        self.assertEqual(self.blog.title, 'Changed')

    def test_author_can_delete(self):
        self.client.force_login(self.author)
        self.assertRedirects(self.client.post(self.delete_url), reverse('home'))
        self.assertFalse(Blog.objects.exists())
