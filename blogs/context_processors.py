from .models import UserProfile


def account_profile(request):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {"account_profile": None}
    try:
        return {"account_profile": user.profile}
    except UserProfile.DoesNotExist:
        return {"account_profile": None}
