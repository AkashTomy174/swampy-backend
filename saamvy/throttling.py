from rest_framework.throttling import ScopedRateThrottle


class IPScopedThrottle(ScopedRateThrottle):
    """Railway sends the visitor's address in X-Real-IP, which visitors cannot set themselves.
    Without this every visitor would share the proxy's address, and so one limit."""

    # ponytail: counts live in the process's memory, so run one worker (see railway.json);
    # move CACHES to Redis before adding workers or replicas.
    def get_ident(self, request):
        return request.headers.get('x-real-ip') or request.META.get('REMOTE_ADDR')
