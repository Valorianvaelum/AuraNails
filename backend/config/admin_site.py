from django.contrib.admin import AdminSite
from django.contrib.admin.forms import AdminAuthenticationForm
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect


class SuperuserLoginForm(AdminAuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_superuser:
            raise ValidationError("No se pudo iniciar sesión con los datos proporcionados.", code="invalid_login")


class AuraAdminSite(AdminSite):
    login_form = SuperuserLoginForm
    throttle_scope = "admin_login"

    def has_permission(self, request):
        return super().has_permission(request) and request.user.is_superuser

    @method_decorator(csrf_protect)
    def login(self, request, extra_context=None):
        from aplicaciones.usuarios.security import DatabaseAuthThrottle

        if request.method == "POST":
            throttle = DatabaseAuthThrottle()
            if not throttle.allow_request(request, self):
                return HttpResponse(
                    "Demasiados intentos. Volvé a intentar más tarde.",
                    status=429, headers={"Retry-After": str(throttle.wait())},
                )
        return super().login(request, extra_context)


class SoloConsulta:
    """Los registros operativos se modifican exclusivamente por la API."""
    actions = None

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
