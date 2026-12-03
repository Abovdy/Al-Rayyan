from django.urls import path

from . import views

app_name = 'purchases'

urlpatterns = [
    path('', views.purchase_list, name='purchase_list'),
    path('new/', views.purchase_form, name='purchase_new'),
    path('<int:pk>/', views.purchase_detail, name='purchase_detail'),
    path('<int:pk>/edit/', views.purchase_form, name='purchase_edit'),
    path('<int:pk>/confirm/', views.purchase_confirm, name='purchase_confirm'),
    path('<int:pk>/cancel/', views.purchase_cancel, name='purchase_cancel'),

    path('suppliers/', views.supplier_list, name='supplier_list'),
    path('suppliers/new/', views.supplier_form, name='supplier_new'),
    path('suppliers/<int:pk>/edit/', views.supplier_form, name='supplier_edit'),
    path('suppliers/<int:pk>/toggle/', views.supplier_toggle, name='supplier_toggle'),
]