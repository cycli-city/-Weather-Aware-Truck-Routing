from django.urls import path

from planner.api import views

urlpatterns = [
    path("plan", views.PlanView.as_view(), name="plan"),
    path("corridor-forecast", views.CorridorForecastView.as_view(), name="corridor-forecast"),
    path("geocode", views.GeocodeView.as_view(), name="geocode"),
    path("rules", views.RulesView.as_view(), name="rules"),
    path("health", views.HealthView.as_view(), name="health"),
]
