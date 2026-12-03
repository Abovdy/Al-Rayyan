from django.urls import path

from . import views

app_name = 'finance'

urlpatterns = [
    path('expenses/', views.expense_list, name='expense_list'),
    path('expenses/new/', views.expense_new, name='expense_new'),
    path('expenses/<int:pk>/', views.expense_detail, name='expense_detail'),
    path('expenses/<int:pk>/cancel/', views.expense_cancel, name='expense_cancel'),
]