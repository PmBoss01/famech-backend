from django.contrib import admin

from service_requests.models import Job, Rating, Request


@admin.register(Request)
class RequestAdmin(admin.ModelAdmin):
    list_display = ["id", "owner", "status", "created_at"]
    list_filter = ["status"]
    search_fields = ["description", "owner__username"]


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ["id", "request", "mechanic", "status", "created_at"]
    list_filter = ["status"]
    search_fields = ["mechanic__username"]


@admin.register(Rating)
class RatingAdmin(admin.ModelAdmin):
    list_display = ["id", "job", "rater", "ratee", "score", "created_at"]
    list_filter = ["score"]
    search_fields = ["rater__username", "ratee__username"]
