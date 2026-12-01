"""إشارات محرك Git — تُستخدم من webhooks وCI وactivity."""
import django.dispatch

# إشارة دفعة: sender=Repository, pusher=User, updates=[{ref, old, new}], commits=[{sha, message}]
git_push = django.dispatch.Signal()

# إشارة إنشاء/حذف مستودع
repo_created = django.dispatch.Signal()  # sender=Repository, user
repo_deleted = django.dispatch.Signal()  # sender=Repository, user, name
