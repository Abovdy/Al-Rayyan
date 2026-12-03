from django.urls import path

from . import views, views_customers, views_returns

app_name = 'sales'

urlpatterns = [
    # فواتير البيع
    path('invoices/', views.invoice_list, name='invoice_list'),
    path('invoices/new/', views.invoice_form, name='invoice_new'),
    path('invoices/<int:pk>/', views.invoice_detail, name='invoice_detail'),
    path('invoices/<int:pk>/edit/', views.invoice_form, name='invoice_edit'),
    path('invoices/<int:pk>/confirm/', views.invoice_confirm, name='invoice_confirm'),
    path('invoices/<int:pk>/cancel/', views.invoice_cancel, name='invoice_cancel'),
    path('invoices/<int:pk>/pdf/', views.invoice_pdf, name='invoice_pdf'),

    # عروض الأسعار
    path('quotations/', views.quotation_list, name='quotation_list'),
    path('quotations/new/', views.quotation_form, name='quotation_new'),
    path('quotations/<int:pk>/', views.quotation_detail, name='quotation_detail'),
    path('quotations/<int:pk>/edit/', views.quotation_form, name='quotation_edit'),
    path('quotations/<int:pk>/issue/', views.quotation_issue, name='quotation_issue'),
    path('quotations/<int:pk>/convert/', views.quotation_convert, name='quotation_convert'),
    path('quotations/<int:pk>/cancel/', views.quotation_cancel, name='quotation_cancel'),
    path('quotations/<int:pk>/pdf/', views.quotation_pdf, name='quotation_pdf'),

    # المرتجعات
    path('returns/', views_returns.return_list, name='return_list'),
    path('returns/new/', views_returns.return_pick, name='return_pick'),
    path('returns/new/<int:invoice_pk>/', views_returns.return_form, name='return_new'),
    path('returns/<int:pk>/', views_returns.return_detail, name='return_detail'),
    path('returns/<int:pk>/edit/', views_returns.return_form, name='return_edit'),
    path('returns/<int:pk>/confirm/', views_returns.return_confirm, name='return_confirm'),
    path('returns/<int:pk>/cancel/', views_returns.return_cancel, name='return_cancel'),

    # العملاء
    path('customers/', views_customers.customer_list, name='customer_list'),
    path('customers/new/', views_customers.customer_form, name='customer_new'),
    path('customers/<int:pk>/edit/', views_customers.customer_form, name='customer_edit'),
    path('customers/<int:pk>/toggle/', views_customers.customer_toggle, name='customer_toggle'),
]