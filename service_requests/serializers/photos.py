MAX_PHOTOS = 6


def photo_urls(request_obj, http_request=None):
    """Every photo on a request, in order: the legacy single `photo` (older
    requests) first, then the multi-photo uploads."""
    paths = []
    if request_obj.photo:
        paths.append(request_obj.photo.url)
    paths += [p.image.url for p in request_obj.photos.all()]
    if http_request is not None:
        return [http_request.build_absolute_uri(p) for p in paths]
    return paths
