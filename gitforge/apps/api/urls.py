"""مسارات REST API المركزية (v1).

جميع مسارات المستودعات المتداخلة صيغتها:
  /api/v1/repos/<owner>/<repo>/...
"""
from django.urls import path

from apps.accounts.api import (
    LoginView,
    MeView,
    OrgDetailView,
    OrgListCreateView,
    PasswordChangeView,
    RegisterView,
    SSHKeyDetailView,
    SSHKeyListCreateView,
    TOTPSetupView,
    TOTPVerifyView,
    TokenDetailView,
    TokenListCreateView,
    org_members,
    whoami_auth,
)
from apps.ci.api import job_log, pipeline_detail, pipeline_trigger, pipelines_list
from apps.core.api import activity_feed, org_repos, user_profile
from apps.notifications.api import (
    notifications_list,
    notifications_read,
    unread_count,
)
from apps.issues.api import (
    issue_comments,
    issue_detail,
    issues_list,
    label_detail,
    labels_list,
    milestone_detail,
    milestones_list,
)
from apps.pulls.api import (
    pr_comment_detail,
    pr_comments,
    pr_compare,
    pr_detail,
    pr_list,
    pr_merge,
    pr_review,
    pr_update,
)
from apps.repos.api import (
    RepoDetailView,
    RepoListCreateView,
    branch_ops,
    branch_protection_delete,
    branch_protections,
    branches,
    collaborators,
    commit_detail,
    commits_list,
    compare_view,
    content_view,
    fork_repo,
    global_search,
    languages_stats,
    releases_list,
    repo_archive,
    repo_code_search,
    repo_blame,
    repo_contributors,
    repo_forks,
    star_repo,
    tags,
    create_tag,
    tree_view,
    watch_repo,
)
from apps.storage.api import (
    backend_create,
    backend_delete,
    backend_detail,
    backend_probe,
    pool_report,
)
from apps.webhooks.api import (
    webhook_deliveries,
    webhook_deliveries_export,
    webhook_delivery_detail,
    webhook_detail,
    webhook_redeliver,
    webhook_test,
    webhooks_list,
)

repo_prefix = "repos/<str:owner>/<str:name>"

urlpatterns = [
    # الإشعارات الداخلية
    path("notifications", notifications_list, name="notifications"),
    path("notifications/unread-count", unread_count, name="notifications-unread"),
    path("notifications/read", notifications_read, name="notifications-read"),
    # المستخدمون والجلسات
    path("users/register", RegisterView.as_view(), name="register"),
    path("users/login", LoginView.as_view(), name="login"),
    path("user", MeView.as_view(), name="me"),
    path("user/password", PasswordChangeView.as_view(), name="password-change"),
    path("user/totp/setup", TOTPSetupView.as_view(), name="totp-setup"),
    path("user/totp/verify", TOTPVerifyView.as_view(), name="totp-verify"),
    path("auth/check", whoami_auth, name="auth-check"),
    # مفاتيح SSH وتوكنات الوصول
    path("user/ssh-keys", SSHKeyListCreateView.as_view(), name="ssh-keys"),
    path("user/ssh-keys/<int:pk>", SSHKeyDetailView.as_view(), name="ssh-key-detail"),
    path("user/tokens", TokenListCreateView.as_view(), name="tokens"),
    path("user/tokens/<int:pk>", TokenDetailView.as_view(), name="token-detail"),
    # المنظمات
    path("orgs", OrgListCreateView.as_view(), name="orgs"),
    path("orgs/<str:name>", OrgDetailView.as_view(), name="org-detail"),
    path("orgs/<str:name>/members", org_members, name="org-members"),
    path("orgs/<str:name>/repos", org_repos, name="org-repos"),
    # المستودعات
    path("repos", RepoListCreateView.as_view(), name="repos"),
    path(f"{repo_prefix}", RepoDetailView.as_view(), name="repo-detail"),
    path(f"{repo_prefix}/fork", fork_repo, name="repo-fork"),
    path(f"{repo_prefix}/star", star_repo, name="repo-star"),
    path(f"{repo_prefix}/watch", watch_repo, name="repo-watch"),
    path(f"{repo_prefix}/collaborators", collaborators, name="repo-collaborators"),
    path(f"{repo_prefix}/branch-protections", branch_protections,
         name="repo-branch-protections"),
    path(f"{repo_prefix}/branch-protections/<int:pk>", branch_protection_delete,
         name="repo-branch-protection-delete"),
    # Git API
    path(f"{repo_prefix}/branches", branches, name="repo-branches"),
    path(f"{repo_prefix}/branch", branch_ops, name="repo-branch-ops"),
    path(f"{repo_prefix}/tags", tags, name="repo-tags"),
    path(f"{repo_prefix}/tag", create_tag, name="repo-tag-create"),
    path(f"{repo_prefix}/commits", commits_list, name="repo-commits"),
    path(f"{repo_prefix}/commits/<str:sha>", commit_detail, name="repo-commit"),
    path(f"{repo_prefix}/tree", tree_view, name="repo-tree"),
    path(f"{repo_prefix}/content", content_view, name="repo-content"),
    path(f"{repo_prefix}/compare", compare_view, name="repo-compare"),
    path(f"{repo_prefix}/languages", languages_stats, name="repo-languages"),
    path(f"{repo_prefix}/contributors", repo_contributors, name="repo-contributors"),
    path(f"{repo_prefix}/search", repo_code_search, name="repo-search"),
    path(f"{repo_prefix}/blame", repo_blame, name="repo-blame"),
    path(f"{repo_prefix}/forks", repo_forks, name="repo-forks"),
    path(f"{repo_prefix}/releases", releases_list, name="repo-releases"),
    path(f"{repo_prefix}/archive", repo_archive, name="repo-archive"),
    # المشاكل
    path(f"{repo_prefix}/issues", issues_list, name="repo-issues"),
    path(f"{repo_prefix}/issues/<int:number>", issue_detail, name="repo-issue"),
    path(f"{repo_prefix}/issues/<int:number>/comments", issue_comments,
         name="repo-issue-comments"),
    path(f"{repo_prefix}/labels", labels_list, name="repo-labels"),
    path(f"{repo_prefix}/labels/<int:label_id>", label_detail, name="repo-label-detail"),
    path(f"{repo_prefix}/milestones", milestones_list, name="repo-milestones"),
    path(f"{repo_prefix}/milestones/<int:milestone_id>", milestone_detail,
         name="repo-milestone-detail"),
    # طلبات الدمج
    path(f"{repo_prefix}/pulls", pr_list, name="repo-pulls"),
    path(f"{repo_prefix}/pulls/<int:number>", pr_detail, name="repo-pull"),
    path(f"{repo_prefix}/pulls/<int:number>/update", pr_update, name="repo-pull-update"),
    path(f"{repo_prefix}/pulls/<int:number>/review", pr_review, name="repo-pull-review"),
    path(f"{repo_prefix}/pulls/<int:number>/merge", pr_merge, name="repo-pull-merge"),
    path(f"{repo_prefix}/pulls/<int:number>/compare", pr_compare, name="repo-pull-compare"),
    path(f"{repo_prefix}/pulls/<int:number>/comments", pr_comments,
         name="repo-pull-comments"),
    path(f"{repo_prefix}/pulls/<int:number>/comments/<int:comment_id>", pr_comment_detail,
         name="repo-pull-comment-detail"),
    # الويبهوك
    path(f"{repo_prefix}/webhooks", webhooks_list, name="repo-webhooks"),
    path(f"{repo_prefix}/webhooks/<int:hook_id>", webhook_detail, name="repo-webhook"),
    path(f"{repo_prefix}/webhooks/<int:hook_id>/test", webhook_test,
         name="repo-webhook-test"),
    path(f"{repo_prefix}/webhooks/<int:hook_id>/deliveries", webhook_deliveries,
         name="repo-webhook-deliveries"),
    path(f"{repo_prefix}/webhooks/<int:hook_id>/deliveries/<int:delivery_id>/redeliver",
         webhook_redeliver, name="repo-webhook-redeliver"),
    path(f"{repo_prefix}/webhooks/<int:hook_id>/deliveries/<int:delivery_id>",
         webhook_delivery_detail, name="repo-webhook-delivery-detail"),
    path(f"{repo_prefix}/webhooks/<int:hook_id>/deliveries/export",
         webhook_deliveries_export, name="repo-webhook-deliveries-export"),
    # CI
    path(f"{repo_prefix}/pipelines", pipelines_list, name="repo-pipelines"),
    path(f"{repo_prefix}/pipelines/trigger", pipeline_trigger, name="repo-pipeline-trigger"),
    path(f"{repo_prefix}/pipelines/<int:pipeline_id>", pipeline_detail,
         name="repo-pipeline"),
    path(f"{repo_prefix}/jobs/<int:job_id>/log", job_log, name="repo-job-log"),
    # تجمع التخزين
    path("storage/pool", pool_report, name="storage-pool"),
    path("storage/backends", backend_create, name="storage-backends"),
    path("storage/backends/<int:backend_id>", backend_detail, name="storage-backend"),
    path("storage/backends/<int:backend_id>/probe", backend_probe, name="storage-probe"),
    path("storage/backends/<int:backend_id>/delete", backend_delete,
         name="storage-backend-delete"),
    # البحث والأنشطة
    path("search", global_search, name="search"),
    path("activity", activity_feed, name="activity"),
    path("users/<str:username>", user_profile, name="user-profile"),
]
