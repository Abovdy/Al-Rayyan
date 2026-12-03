from django.urls import path

from . import views

app_name = 'reports'

urlpatterns = [
    path('', views.index, name='index'),
    path('sales/', views.sales_profit, name='sales_profit'),
    path('stock/', views.stock_report, name='stock'),
    path('expenses/', views.expenses_report, name='expenses'),
    path('loans/', views.loans_report, name='loans'),
]