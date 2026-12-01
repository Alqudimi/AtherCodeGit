"""ترقيم صفحات متسق مع GitHub API (Link headers + قوائم)."""
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response


class GitForgePagination(PageNumberPagination):
    page_size = 30
    page_size_query_param = "per_page"
    max_page_size = 100

    def get_paginated_response(self, data):
        return Response({
            "count": self.page.paginator.count,
            "total_pages": self.page.paginator.num_pages,
            "page": self.page.number,
            "next": self.get_next_link(),
            "previous": self.get_previous_link(),
            "results": data,
        })
