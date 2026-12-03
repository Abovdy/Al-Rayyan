from django.contrib import messages
from django.shortcuts import redirect, render

from accounts.decorators import manager_required

from .forms import ExchangeRateForm
from .models import ExchangeRate


@manager_required
def exchange_rate(request):
    current = ExchangeRate.current()

    if request.method == 'POST':
        form = ExchangeRateForm(request.POST)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.created_by = request.user
            obj.save()
            messages.success(
                request,
                f'تم تسجيل سعر الصرف الجديد {obj.rate:,.2f}. أسعار الجنيه '
                'للمنتجات اتحدثت تلقائياً، والفواتير المعتمدة ما اتأثرت.',
            )
            return redirect('core:exchange_rate')
    else:
        form = ExchangeRateForm()

    history = list(ExchangeRate.objects.select_related('created_by')[:100])
    rows = []
    for index, item in enumerate(history):
        previous = history[index + 1] if index + 1 < len(history) else None
        change = None
        if previous and previous.rate:
            change = (item.rate - previous.rate) / previous.rate * 100
        rows.append({
            'r': item,
            'rate': f'{item.rate:,.2f}',
            'change': f'{change:+,.1f}%' if change is not None else '-',
            'up': change is not None and change > 0,
            'down': change is not None and change < 0,
            'is_current': index == 0,
        })

    context = {
        'current': current,
        'form': form,
        'rows': rows,
        'data': {'current': str(current.rate) if current else '0'},
    }
    return render(request, 'core/exchange_rate.html', context)