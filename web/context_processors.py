from django.db import DatabaseError

from .models import CompanySettings


def company(request):
    """يتيح بيانات المنشأة (company) لكل القوالب"""
    try:
        return {'company': CompanySettings.load()}
    except DatabaseError:
        # قبل تنفيذ migrate لأول مرة
        return {'company': None}