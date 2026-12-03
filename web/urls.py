from django.contrib.auth import views as auth_views
from django.urls import path

from . import views, views_account, views_settings

app_name = 'web'

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path(
        'login/',
        auth_views.LoginView.as_view(
            template_name='web/login.html',
            redirect_authenticated_user=True,
        ),
        name='login',
    ),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path(
        'account/password/', views_account.change_password,
        name='change_password',
    ),
    path(
        'settings/company/', views_settings.company_settings,
        name='company_settings',
    ),
]