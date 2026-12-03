from django.urls import path

from . import views

app_name = 'accounts'

urlpatterns = [
    path('', views.user_list, name='user_list'),
    path('new/', views.user_form, name='user_new'),
    path('<int:pk>/edit/', views.user_form, name='user_edit'),
    path('<int:pk>/toggle/', views.user_toggle, name='user_toggle'),
]