import io
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import Blog, Category, Comment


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


class LoginTests(BlogTestCase):
    def test_visitors_can_open_a_post_and_find_the_login_page(self):
        self.assertContains(self.client.get(self.blog.get_absolute_url()), '/login/')
        self.assertContains(self.client.get('/login/'), 'Username')

    def test_login_and_logout(self):
        response = self.client.post('/login/', {'username': 'author', 'password': 'pass'}, follow=True)
        self.assertContains(response, 'logout (author)')
        response = self.client.post('/logout/', follow=True)
        self.assertNotContains(response, 'logout (author)')

    def test_wrong_password_shows_a_message(self):
        response = self.client.post('/login/', {'username': 'author', 'password': 'wrong'})
        self.assertContains(response, 'Please enter a correct username and password')

    def test_private_pages_send_visitors_to_login(self):
        self.assertRedirects(self.client.get('/profile/'), '/login/?next=/profile/')


class LinkTests(BlogTestCase):
    def test_lists_link_to_the_post(self):
        category = Category.objects.create(name='News')
        Blog.objects.update(category=category)
        for page in ['/', reverse('category_detail', args=[category.pk]), reverse('profile_detail', args=[self.author.pk])]:
            self.assertContains(self.client.get(page), 'href="/blog/first-post/"')


class LikeAndCommentTests(BlogTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.other)
        self.comment_url = reverse('add_comment', args=[self.blog.slug])

    def test_like_and_unlike(self):
        url = reverse('toggle_like', args=[self.blog.slug])
        self.assertRedirects(self.client.post(url), self.blog.get_absolute_url())
        self.assertEqual(self.blog.likes.count(), 1)
        self.client.post(url)
        self.assertEqual(self.blog.likes.count(), 0)

    def test_comment_and_reply(self):
        self.assertRedirects(self.client.post(self.comment_url, {'content': 'Nice'}), self.blog.get_absolute_url())
        comment = Comment.objects.get()
        self.client.post(self.comment_url, {'content': 'Thanks', 'parent_id': comment.pk})
        self.assertEqual(comment.replies.get().content, 'Thanks')

    def test_reply_must_belong_to_the_same_post(self):
        second = Blog.objects.create(title='Second', slug='second', content='Hi', author=self.author)
        comment = Comment.objects.create(blog=second, author=self.author, content='Elsewhere')
        response = self.client.post(self.comment_url, {'content': 'Wrong place', 'parent_id': comment.pk})
        self.assertEqual(response.status_code, 404)


class OwnPostTests(BlogTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.author)

    def test_create_a_post(self):
        url = reverse('blog_create')
        self.assertContains(self.client.get(url), 'Slug')
        response = self.client.post(url, {'title': 'New', 'slug': 'my-new-post', 'content': 'Text', 'is_published': 'on'})
        self.assertRedirects(response, '/blog/my-new-post/')
        self.assertEqual(Blog.objects.get(slug='my-new-post').author, self.author)

    def test_my_blogs_lists_only_my_posts(self):
        Blog.objects.create(title='Not mine', slug='not-mine', content='Hi', author=self.other)
        response = self.client.get(reverse('my_blogs'))
        self.assertContains(response, 'First post')
        self.assertNotContains(response, 'Not mine')


class ProfileTests(BlogTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.author)
        self.data = {'username': 'author', 'email': 'author@example.com', 'first_name': 'A', 'last_name': 'B', 'bio': 'Hi'}

    def test_profile_picture_is_saved(self):
        picture = io.BytesIO()
        Image.new('RGB', (2, 2)).save(picture, 'PNG')
        with tempfile.TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder):
            avatar = SimpleUploadedFile('me.png', picture.getvalue(), content_type='image/png')
            self.assertRedirects(self.client.post('/profile/', {**self.data, 'avatar': avatar}), '/profile/')
        self.author.profile.refresh_from_db()
        self.assertTrue(self.author.profile.avatar.name.startswith('profile_images/me'))

    def test_a_wrong_value_shows_an_error(self):
        response = self.client.post('/profile/', {**self.data, 'website': 'not a link'})
        self.assertContains(response, 'Enter a valid URL')


class DraftTests(BlogTestCase):
    def test_only_the_author_can_read_a_draft(self):
        Blog.objects.update(is_published=False)
        url = self.blog.get_absolute_url()
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.author)
        self.assertEqual(self.client.get(url).status_code, 200)


class SlugTests(BlogTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.other)
        self.data = {'title': 'Copy', 'content': 'Text', 'is_published': 'on'}

    def test_a_slug_can_be_used_only_once(self):
        for slug in ['first-post', 'new']:
            response = self.client.post(reverse('blog_create'), {**self.data, 'slug': slug})
            self.assertContains(response, 'This slug is already used')
        self.assertEqual(Blog.objects.count(), 1)

    def test_a_post_can_keep_its_own_slug(self):
        mine = Blog.objects.create(title='Mine', slug='mine', content='Hi', author=self.other)
        response = self.client.post(reverse('blog_update', args=['mine']), {**self.data, 'slug': 'mine'})
        self.assertRedirects(response, mine.get_absolute_url())
