from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .decorators import manager_required
from .forms import UserForm

User = get_user_model()


@manager_required
def user_list(request):
    qs = (
        User.objects
        .select_related('profile__branch')
        .prefetch_related('profile__warehouses')
    )

    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(
            Q(username__icontains=q) | Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
        )

    role = request.GET.get('role', '')
    if role == 'manager':
        qs = qs.filter(is_superuser=True)
    elif role == 'employee':
        qs = qs.filter(is_superuser=False)
    else:
        role = ''

    status = request.GET.get('status', '')
    if status == 'active':
        qs = qs.filter(is_active=True)
    elif status == 'inactive':
        qs = qs.filter(is_active=False)
    else:
        status = ''

    params = request.GET.copy()
    params.pop('page', None)
    page_obj = Paginator(
        qs.order_by('-is_superuser', 'username'), 30,
    ).get_page(request.GET.get('page'))

    rows = []
    for u in page_obj:
        profile = getattr(u, 'profile', None)
        if u.is_superuser:
            scope = 'كل الفروع والمخازن'
        elif profile and profile.branch:
            names = '، '.join(w.name for w in profile.warehouses.all())
            scope = f'{profile.branch.name}: {names}' if names else profile.branch.name
        else:
            scope = 'غير مربوط بفرع'
        rows.append({'u': u, 'scope': scope, 'is_me': u.pk == request.user.pk})

    return render(request, 'accounts/user_list.html', {
        'rows': rows,
        'page_obj': page_obj,
        'query': params.urlencode(),
        'f_q': q,
        'f_role': role,
        'f_status': status,
    })


@manager_required
def user_form(request, pk=None):
    user_obj = get_object_or_404(User, pk=pk) if pk else None

    if request.method == 'POST':
        form = UserForm(request.POST, instance=user_obj, actor=request.user)
        if form.is_valid():
            saved = form.save()
            if form.cleaned_data.get('password1') and saved.pk == request.user.pk:
                # يبقى المدير داخل بعد تغيير كلمة سره
                update_session_auth_hash(request, saved)
            if user_obj is None:
                messages.success(request, f'تم إضافة المستخدم «{saved.username}».')
            else:
                messages.success(request, f'تم حفظ بيانات المستخدم «{saved.username}».')
            return redirect('accounts:user_list')
    else:
        form = UserForm(instance=user_obj, actor=request.user)

    return render(request, 'accounts/user_form.html', {
        'form': form,
        'user_obj': user_obj,
        'is_me': user_obj is not None and user_obj.pk == request.user.pk,
    })


@manager_required
@require_POST
def user_toggle(request, pk):
    target = get_object_or_404(User, pk=pk)
    if target.pk == request.user.pk:
        messages.error(request, 'ما تقدر توقف حسابك.')
        return redirect('accounts:user_list')

    if target.is_active and target.is_superuser:
        others = (
            User.objects.filter(is_superuser=True, is_active=True)
            .exclude(pk=target.pk)
        )
        if not others.exists():
            messages.error(request, 'لازم يفضل مدير نشط واحد على الأقل.')
            return redirect('accounts:user_list')

    target.is_active = not target.is_active
    target.save(update_fields=['is_active'])
    state = 'تم تفعيل' if target.is_active else 'تم إيقاف'
    messages.success(request, f'{state} المستخدم «{target.username}».')
    return redirect(request.POST.get('next') or 'accounts:user_list')