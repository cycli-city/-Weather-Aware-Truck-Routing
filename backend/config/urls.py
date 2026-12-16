"""Root URL configuration.

The JSON API lives under ``/api/v1/``; the compiled frontend is served from the
site root by WhiteNoise (see ``WHITENOISE_ROOT`` in settings).
"""

from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("api/v1/", include("planner.api.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="openapi-schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="openapi-schema"), name="api-docs"),
]
