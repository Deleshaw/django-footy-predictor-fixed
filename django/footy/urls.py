from django.contrib import admin
from django.urls import path
from predictions import views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', views.index, name='index'),
    path('send-email/', views.send_email_view, name='send_email'),
    path('history/', views.history, name='history'),
]
