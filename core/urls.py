from django.urls import path

from . import views, views_branches

app_name = 'core'

urlpatterns = [
    path('exchange-rate/', views.exchange_rate, name='exchange_rate'),

    path('branches/', views_branches.branch_list, name='branch_list'),
    path('branches/new/', views_branches.branch_form, name='branch_new'),
    path('branches/<int:pk>/edit/', views_branches.branch_form, name='branch_edit'),
    path('branches/<int:pk>/toggle/', views_branches.branch_toggle, name='branch_toggle'),
    path(
        'branches/<int:branch_pk>/warehouses/new/',
        views_branches.warehouse_form, name='warehouse_new',
    ),
    path('warehouses/<int:pk>/edit/', views_branches.warehouse_form, name='warehouse_edit'),
    path('warehouses/<int:pk>/toggle/', views_branches.warehouse_toggle, name='warehouse_toggle'),
]