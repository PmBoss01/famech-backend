from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from service_requests.models import Job, JobMessage, JobStatus
from service_requests.serializers.message import JobMessageSerializer


class JobMessagesView(GenericAPIView):
    """Chat between the owner and the provider on one job - open to exactly
    those two people, and only once the job has been accepted."""

    permission_classes = [IsAuthenticated]
    serializer_class = JobMessageSerializer

    def get_job(self):
        try:
            job = Job.objects.select_related("request").get(pk=self.kwargs["job_id"])
        except Job.DoesNotExist:
            raise NotFound()
        user = self.request.user
        if user.id not in (job.mechanic_id, job.request.owner_id):
            raise NotFound()
        if job.status not in (JobStatus.ACCEPTED, JobStatus.COMPLETED):
            raise PermissionDenied("Chat opens once the provider has accepted the job.")
        return job

    def get(self, request, job_id):
        job = self.get_job()
        messages = JobMessage.objects.filter(job=job).select_related("sender")
        return Response(self.get_serializer(messages, many=True).data)

    def post(self, request, job_id):
        job = self.get_job()
        if job.status != JobStatus.ACCEPTED:
            raise PermissionDenied("This job is finished - chat is read-only.")
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        message = serializer.save(job=job, sender=request.user)
        return Response(self.get_serializer(message).data, status=201)


class ReceivedRatingsView(GenericAPIView):
    """Everything people have rated the signed-in user."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        ratings = user.ratings_received.select_related("rater", "job__request").order_by("-created_at")
        distribution = {str(n): 0 for n in range(1, 6)}
        for score in ratings.values_list("score", flat=True):
            distribution[str(score)] += 1
        return Response(
            {
                "average": str(user.rating_avg) if user.rating_avg is not None else None,
                "count": user.rating_count,
                # No real reviews yet - the average is just FOMEC's verification star.
                "is_baseline": user.rating_count == 0 and user.rating_avg is not None,
                "distribution": distribution,
                "results": [
                    {
                        "id": str(r.id),
                        "score": r.score,
                        "comment": r.comment,
                        "created_at": r.created_at,
                        "rater_name": r.rater.get_full_name() or r.rater.username,
                        "job_description": r.job.request.description,
                    }
                    for r in ratings[:100]
                ],
            }
        )
