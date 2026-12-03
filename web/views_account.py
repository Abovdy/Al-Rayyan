from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.shortcuts import redirect, render


@login_required
def change_password(request):
    if request.method == 'POST':
        form = PasswordChangeForm(request.user, request.POST)
    else:
        form = PasswordChangeForm(request.user)

    form.fields['old_password'].label = 'كلمة السر الحالية'
    form.fields['new_password1'].label = 'كلمة السر الجديدة'
    form.fields['new_password2'].label = 'تأكيد كلمة السر الجديدة'
    for field in form.fields.values():
        field.widget.attrs['class'] = 'input'
    form.fields['old_password'].widget.attrs['autofocus'] = True

    if request.method == 'POST' and form.is_valid():
        user = form.save()
        # يبقى المستخدم داخل النظام بعد التغيير
        update_session_auth_hash(request, user)
        messages.success(request, 'تم تغيير كلمة السر.')
        return redirect('web:dashboard')

    return render(request, 'web/change_password.html', {'form': form})