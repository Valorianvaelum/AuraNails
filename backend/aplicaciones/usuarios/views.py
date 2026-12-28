from rest_framework import status
from rest_framework.generics import RetrieveAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .serializers import (
    LoginSerializer,
    LogoutSerializer,
    SessionRefreshSerializer,
    PASSWORD_RESET_CONFIRM_MESSAGE,
    PASSWORD_RESET_REQUEST_MESSAGE,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    UsuarioSerializer,
)

from .security import DatabaseAuthThrottle, revoke_refresh


class LoginView(TokenObtainPairView):
    serializer_class = LoginSerializer
    throttle_classes = [DatabaseAuthThrottle]
    throttle_scope = "login"


class RefreshView(TokenRefreshView):
    """Rota el refresh y conserva el vencimiento absoluto de sesión."""
    serializer_class = SessionRefreshSerializer
    throttle_classes = [DatabaseAuthThrottle]
    throttle_scope = "refresh"


class LogoutView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        revoke_refresh(serializer.validated_data["refresh"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class UsuarioActualView(RetrieveAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = UsuarioSerializer

    def get_object(self):
        return self.request.user


class PasswordResetRequestView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [DatabaseAuthThrottle]
    throttle_scope = "password_reset_request"

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"detail": PASSWORD_RESET_REQUEST_MESSAGE}, status=status.HTTP_200_OK)


class PasswordResetConfirmView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [DatabaseAuthThrottle]
    throttle_scope = "password_reset_confirm"

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"detail": PASSWORD_RESET_CONFIRM_MESSAGE}, status=status.HTTP_200_OK)
