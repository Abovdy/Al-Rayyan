from django.urls import path

from . import views

app_name = 'inventory'

urlpatterns = [
    path('stock/', views.stock_list, name='stock_list'),
    path('movements/', views.movement_list, name='movement_list'),

    path('transfers/', views.transfer_list, name='transfer_list'),
    path('transfers/new/', views.transfer_form, name='transfer_new'),
    path('transfers/<int:pk>/', views.transfer_detail, name='transfer_detail'),
    path('transfers/<int:pk>/edit/', views.transfer_form, name='transfer_edit'),
    path('transfers/<int:pk>/send/', views.transfer_send, name='transfer_send'),
    path('transfers/<int:pk>/receive/', views.transfer_receive, name='transfer_receive'),
    path('transfers/<int:pk>/cancel/', views.transfer_cancel, name='transfer_cancel'),
    path('transfers/<int:pk>/loan-returned/', views.transfer_loan_returned, name='transfer_loan_returned'),
]