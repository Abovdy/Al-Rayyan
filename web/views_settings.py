from django.contrib import messages
from django.shortcuts import redirect, render

from accounts.decorators import manager_required
from core.models import Branch

from .forms import CompanyForm
from .models import CompanySettings


@manager_required
def company_settings(request):
    company = CompanySettings.load()

    if request.method == 'POST':
        form = CompanyForm(request.POST, instance=company)
        if form.is_valid():
            form.save()
            messages.success(request, 'تم حفظ بيانات المنشأة.')
            return redirect('web:company_settings')
    else:
        form = CompanyForm(instance=company)

    branches = Branch.objects.prefetch_related('warehouses').order_by('name')
    return render(request, 'web/company_settings.html', {
        'form': form,
        'company': company,
        'branches': branches,
    })