from rest_framework.exceptions import APIException


class OwnerNotVerified(APIException):
    # Deliberately NOT a 403: the frontend's shared axios interceptor treats
    # every 401/403 as a stale/wrong session and force-logs the user out —
    # that would silently sign an unverified owner out instead of showing
    # them the verification prompt. A distinct status keeps this gate
    # separate from that session-recovery logic.
    status_code = 409
    default_detail = "Complete identity verification before submitting a request."
    default_code = "owner_not_verified"
